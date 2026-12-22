"""End-to-end handler tests on fake AWS (moto): DynamoDB + SNS, no real account."""

import json
from datetime import UTC, datetime, timedelta

import boto3
import pytest
from moto import mock_aws

from cloudpulse import config, handler_check, handler_status
from cloudpulse.core import CheckResult, iso

REGION = "us-east-1"


@pytest.fixture
def aws(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name=REGION)
        table = ddb.create_table(
            TableName="cloudpulse",
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"},
                                  {"AttributeName": "sk", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        sns = boto3.client("sns", region_name=REGION)
        topic = sns.create_topic(Name="alerts")["TopicArn"]
        sqs = boto3.client("sqs", region_name=REGION)  # capture published alerts
        queue = sqs.create_queue(QueueName="inbox")["QueueUrl"]
        qarn = sqs.get_queue_attributes(QueueUrl=queue, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        sns.subscribe(TopicArn=topic, Protocol="sqs", Endpoint=qarn)
        yield table, sns, topic, sqs, queue


def settings(topic, targets):
    return config.Settings(table_name="cloudpulse", topic_arn=topic, targets=targets,
                           status_url="https://status.example")


def inbox(sqs, queue):
    msgs = sqs.receive_message(QueueUrl=queue, MaxNumberOfMessages=10).get("Messages", [])
    return [json.loads(m["Body"]) for m in msgs]


def fake_probe(monkeypatch, outcomes):
    """outcomes: list of dicts name->ok, one dict per run."""
    runs = iter(outcomes)
    clock = iter(range(0, 10_000, 5))

    def _check_all(targets, timeout):
        current, minute = next(runs), next(clock)
        at = iso(datetime(2026, 12, 22, 12, 0, tzinfo=UTC) + timedelta(minutes=minute))
        return [CheckResult(t["name"], t["url"], current[t["name"]], at,
                            latency_ms=120 if current[t["name"]] else None,
                            http_status=200 if current[t["name"]] else 503,
                            error=None if current[t["name"]] else "HTTP 503") for t in targets]

    monkeypatch.setattr(handler_check, "check_all", _check_all)


TARGETS = [{"name": "api", "url": "https://api.test"}, {"name": "web", "url": "https://web.test"}]


def test_outage_and_recovery_send_exactly_two_emails(aws, monkeypatch):
    table, sns, topic, sqs, queue = aws
    fake_probe(monkeypatch, [
        {"api": True, "web": True},
        {"api": False, "web": True},
        {"api": False, "web": True},   # 2nd failure in a row -> DOWN alert
        {"api": False, "web": True},   # still down -> no new alert
        {"api": True, "web": True},    # back -> RECOVERED alert
    ])
    s = settings(topic, TARGETS)
    outputs = [handler_check.run(s, table, sns) for _ in range(5)]

    assert outputs[2]["alerts"] == [{"kind": "DOWN", "name": "api"}]
    assert outputs[3]["alerts"] == []
    assert outputs[4]["alerts"] == [{"kind": "RECOVERED", "name": "api"}]

    mails = inbox(sqs, queue)
    assert sorted(m["Subject"] for m in mails) == ["[CloudPulse] DOWN: api", "[CloudPulse] RECOVERED: api"]
    recovered = next(m for m in mails if "RECOVERED" in m["Subject"])
    assert "Downtime:     15m 0s" in recovered["Message"]  # first failure 12:05 -> back 12:20
    assert "https://status.example" in recovered["Message"]

    incidents = table.query(KeyConditionExpression="pk = :p AND begins_with(sk, :s)",
                            ExpressionAttributeValues={":p": "T#api", ":s": "INCIDENT#"})["Items"]
    assert len(incidents) == 1 and incidents[0]["open"] is False and int(incidents[0]["downtime_seconds"]) == 900


def test_checks_are_stored_with_ttl(aws, monkeypatch):
    table, sns, topic, *_ = aws
    fake_probe(monkeypatch, [{"api": True, "web": False}])
    handler_check.run(settings(topic, TARGETS), table, sns)
    items = table.scan()["Items"]
    checks = [i for i in items if i["sk"].startswith("CHECK#")]
    assert len(checks) == 2 and all("expires_at" in c for c in checks)
    web_state = table.get_item(Key={"pk": "T#web", "sk": "STATE"})["Item"]
    assert web_state["last_error"] == "HTTP 503" and web_state["consecutive_failures"] == 1


def test_status_page_and_api(aws, monkeypatch):
    table, sns, topic, *_ = aws
    fake_probe(monkeypatch, [{"api": True, "web": True}, {"api": False, "web": True}, {"api": False, "web": True}])
    s = settings(topic, TARGETS)
    for _ in range(3):
        handler_check.run(s, table, sns)

    # The fake checks are dated 2026-12-22 12:00; pretend "now" is just after.
    monkeypatch.setattr(handler_status, "utcnow", lambda: datetime(2026, 12, 22, 12, 30, tzinfo=UTC))

    html = handler_status.route({"rawPath": "/"}, s, table)
    assert html["statusCode"] == 200 and html["headers"]["content-type"].startswith("text/html")
    assert "1 of 2 down: api" in html["body"]
    assert "Ongoing" in html["body"]

    api = handler_status.route({"rawPath": "/api/status"}, s, table)
    data = json.loads(api["body"])
    by_name = {t["name"]: t for t in data["targets"]}
    assert by_name["api"]["status"] == "DOWN" and by_name["web"]["status"] == "UP"
    assert by_name["web"]["uptime_24h_pct"] == 100.0 and by_name["api"]["checks_24h"] == 3
    assert by_name["api"]["uptime_24h_pct"] == pytest.approx(33.33)


def test_status_routes(aws):
    table, _, topic, *_ = aws
    s = settings(topic, TARGETS)
    assert handler_status.route({"rawPath": "/healthz"}, s, table)["body"] == "ok"
    assert handler_status.route({"rawPath": "/admin"}, s, table)["statusCode"] == 404
    post = {"rawPath": "/", "requestContext": {"http": {"method": "POST"}}}
    assert handler_status.route(post, s, table)["statusCode"] == 405


def test_page_escapes_html(aws):
    table, _, topic, *_ = aws
    s = settings(topic, [{"name": "<script>alert(1)</script>", "url": "https://x.test/?a=1&b=2"}])
    body = handler_status.route({"rawPath": "/"}, s, table)["body"]
    assert "<script>alert(1)</script>" not in body and "&lt;script&gt;" in body


def test_config_validation():
    env = {"TABLE_NAME": "t", "TARGETS": json.dumps([{"name": "a", "url": "https://a"}])}
    assert config.load(env).failure_threshold == 2
    with pytest.raises(ValueError):
        config.load({"TABLE_NAME": "t", "TARGETS": json.dumps([{"name": "a"}])})
    with pytest.raises(ValueError):
        config.load({"TABLE_NAME": "t", "TARGETS": json.dumps([{"name": "a", "url": "x"}, {"name": "a", "url": "y"}])})


def test_lambda_entry_points_read_env(aws, monkeypatch):
    """The real `handler()` functions build their own boto3 clients from env vars."""
    _, _, topic, *_ = aws
    monkeypatch.setenv("TABLE_NAME", "cloudpulse")
    monkeypatch.setenv("TOPIC_ARN", topic)
    monkeypatch.setenv("TARGETS", json.dumps(TARGETS))
    assert handler_status.handler({"rawPath": "/healthz"}, None)["body"] == "ok"
    fake_probe(monkeypatch, [{"api": True, "web": True}])
    assert handler_check.handler({}, None) == {"checked": 2, "up": 2, "down": [], "alerts": []}
