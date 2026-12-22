# CloudPulse

**Serverless uptime monitoring on AWS.** Every 5 minutes a Lambda function checks a list of websites, saves the results in DynamoDB, and emails you when a site goes **DOWN** and again when it **RECOVERS**. A public status page shows each site's uptime, latency and recent incidents. Everything is built by Terraform, and GitHub Actions deploys new code through **OIDC, with no AWS keys stored anywhere**. It is designed to run inside the AWS always-free tier.

![CloudPulse status page: all systems operational](docs/images/status-page.png)

## Live demo: a real outage, end to end

Run on the deployed system on 22 Dec 2026. The "Demo site" target pointed at a GitHub repo that did not exist yet, so it answered **HTTP 404**.

| 1. Site goes down | 2. Alert after 2 failed checks | 3. Site fixed, recovery email with exact downtime |
|---|---|---|
| ![Status page with Demo site down](docs/images/status-page-down.png) | ![DOWN email](docs/images/email-down.png) | ![RECOVERED email](docs/images/email-recovered.png) |

The repo was then created (and made public), the next check returned 200, and CloudPulse sent the **RECOVERED** email: down from 17:27:12 to 17:41:53 UTC, **14m 41s**. One outage, exactly two emails.

## Architecture

```mermaid
flowchart LR
    EB["EventBridge<br/>rate(5 minutes)"] --> C["Lambda<br/>cloudpulse-checker"]
    C -- "HTTP GET (parallel)" --> T["Your websites"]
    C -- "results + state" --> D[("DynamoDB<br/>cloudpulse")]
    C -- "DOWN / RECOVERED" --> S["SNS topic"] --> E["Email"]
    U["Browser"] -- "Function URL" --> P["Lambda<br/>cloudpulse-status"]
    P -- "read" --> D
    G["GitHub Actions"] -- "OIDC: 1-hour credentials" --> R["IAM role<br/>update code only"] --> C & P
```

| Piece | Job |
|---|---|
| **EventBridge rule** | Alarm clock: starts the checker every 5 minutes |
| **Lambda `cloudpulse-checker`** | Checks all sites in parallel (status code, timeout, optional keyword), stores results, decides when to alert |
| **DynamoDB** | One table: current state, one row per check (auto-deleted after 30 days by TTL), one row per incident |
| **SNS** | Sends the DOWN and RECOVERED emails |
| **Lambda `cloudpulse-status`** + Function URL | The public status page (`/`) and a JSON API (`/api/status`) |
| **Terraform** | Creates all of the above with one command, and deletes it with one |
| **GitHub OIDC role** | Lets CI update the Lambda code. It can do nothing else |

## How alerting works

A single failed check is not an outage: networks blip. A site is marked **DOWN** only after **2 failed checks in a row** (`failure_threshold`), and you get **one** email per outage, not one every 5 minutes. When the site answers again you get a **RECOVERED** email with the downtime, measured from the first failed check.

```
check:   UP   FAIL   FAIL   FAIL   UP
state:   UP   UP     DOWN   DOWN   UP
email:               DOWN          RECOVERED (downtime 15m)
```

This logic is a pure function (`core.evaluate`) with its own unit tests, including flapping (up/down/up/down sends nothing).

## Cost: designed for $0

| Service | Always-free allowance (per month) | CloudPulse use (4 sites) |
|---|---|---|
| Lambda | 1M requests, 400,000 GB-seconds | ~8,600 checker runs, a few thousand GB-seconds |
| DynamoDB | 25 read + 25 write capacity units, 25 GB | provisioned at 10 read + 5 write, well under 1 MB of data |
| SNS | 1,000 emails | only on outages |
| CloudWatch Logs | 5 GB | small; logs kept 7 days |
| EventBridge scheduled rule | free | 1 rule |

Choices made for cost:

- **DynamoDB is PROVISIONED, not on-demand.** The free tier covers provisioned capacity; on-demand requests are billed.
- **No API Gateway, no S3, no CloudFront, no NAT gateway.** The status page is served by a Lambda Function URL.
- **No S3 bucket for Terraform state.** State stays on the laptop that runs Terraform; CI never needs it (see below).
- A **$5 AWS Budget alarm** on the account emails before anything could cost real money.

## Security

- **No long-term AWS keys.** Locally: `aws login` (short-lived credentials). In CI: GitHub OIDC.
- **The CI role is tiny:** it can update the code of these two functions and invoke the checker once as a smoke test. It cannot read data, change IAM or create resources. It trusts **only the `main` branch of this repo**, so pull requests and forks cannot assume it.
- **Least-privilege Lambda roles:** the status page can only read the table; only the checker can write and publish alerts.
- The status page HTML-escapes every value (tested), sends `nosniff`, and accepts only GET.

## Deploy it

You need an AWS account, the AWS CLI v2.32+ and Terraform 1.9+.

```bash
aws login --region us-east-1                 # sign in as an IAM user (not root)
cp infra/terraform.tfvars.example infra/terraform.tfvars   # put your email + sites in it
bash scripts/tf.sh init
bash scripts/tf.sh apply
```

Then **confirm the email subscription** (AWS sends a "Subscription Confirmation" email), open `status_page_url` from the output, and run a check right away instead of waiting 5 minutes:

```bash
bash scripts/run-check.sh
```

Delete everything with `bash scripts/tf.sh destroy`.

### Turn on deploy-from-GitHub

In the repo: **Settings → Secrets and variables → Actions → Variables**, add:

| Variable | Value |
|---|---|
| `AWS_DEPLOY_ROLE_ARN` | `terraform output github_deploy_role_arn` |
| `STATUS_URL` | `terraform output status_page_url` |

From then on every push to `main` runs the tests, checks the Terraform, updates both Lambda functions, runs one real check and pings the status page.

## Run the tests

```bash
pip install -r requirements-dev.txt
pytest -q          # 33 tests: alert logic, uptime math, real HTTP probes, fake AWS (moto)
python scripts/preview.py   # renders the status page with sample data -> preview.html
```

The probe tests run against a local HTTP server (200, redirect, 404, 500, slow response, refused connection). The handler tests run the full check → store → alert → status page flow against moto's fake DynamoDB and SNS, and assert that one outage sends exactly two emails.

## Design decisions

- **One DynamoDB table, sort key by time.** `pk = T#<site>`, `sk = CHECK#<ISO time>`. ISO timestamps sort as text, so "the last 24 hours" is a single range query, and TTL removes old rows for free.
- **Only the standard library in the Lambda.** `urllib` + `ThreadPoolExecutor` instead of `requests`, so the zip is under 30 KB with no layers, and the deploy is just "zip the folder".
- **Terraform owns the infrastructure; CI owns the code.** CI only calls `UpdateFunctionCode`, so it needs no Terraform state and no broad permissions. Changing infrastructure is a deliberate local `terraform apply`.
- **The checker records truth, the page computes views.** Uptime, p50/p95 latency and the 48-bar history are calculated from raw checks at read time (`core.summarize`), so changing how they are shown never needs a data migration.

## Limitations

- Checks run from **one region** (us-east-1). A regional network problem could look like an outage; a real product would probe from 2–3 regions and alert on agreement.
- The status page reads DynamoDB on every request. Fine for a personal page; heavy traffic would need caching (CloudFront) or a pre-built page.
- The public Function URL needs a resource policy allowing `lambda:InvokeFunction` from anyone. It is not narrowed to Function-URL calls only (`lambda:InvokedViaFunctionUrl`); the function is read-only, so the impact is limited to extra invocations.
- Terraform state is local, so only one person can manage the infrastructure. A team would move it to S3 with locking.
- Email is the only alert channel.

## Project layout

```
src/cloudpulse/
  core.py            alert state machine, uptime + latency math (pure, no AWS)
  probe.py           HTTP checks (stdlib only)
  store.py           DynamoDB reads/writes
  alerts.py          email subject + body, SNS publish
  page.py            status page HTML
  handler_check.py   Lambda: scheduled checker
  handler_status.py  Lambda: status page + JSON API
infra/               Terraform: DynamoDB, Lambdas, EventBridge, SNS, IAM, GitHub OIDC
scripts/             tf.sh (Terraform with aws-login credentials), run-check.sh, preview.py
tests/               33 tests
```

## Lessons learned

- **GitHub changed its OIDC subject format, and the first deploy failed.** Repositories created after July 2026 sign tokens as `repo:<owner>@<owner_id>/<repo>@<repo_id>:ref:...`. The role trusted only the old name-based form, so AWS refused with `Not authorized to perform sts:AssumeRoleWithWebIdentity`. The fix trusts only the ID-based form for this repo, which is stronger: a repo deleted and recreated with the same name gets new IDs and cannot assume the role.
- **On-demand DynamoDB is not in the free tier**, provisioned capacity is, so the table uses 10 read and 5 write units.
- **One failed check is not an outage.** Alerts wait for 2 failures in a row; a unit test makes sure a flapping site sends no email.
