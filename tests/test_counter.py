import json
import os
from dataclasses import dataclass

import boto3
import pytest
from moto import mock_aws


@dataclass
class FakeLambdaContext:
    function_name: str = "test-counter"
    memory_limit_in_mb: int = 128
    invoked_function_arn: str = "arn:aws:lambda:us-east-1:123456789012:function:test-counter"
    aws_request_id: str = "test-request-id"


@pytest.fixture(autouse=True)
def env_vars(monkeypatch):
    monkeypatch.setenv("SNIPPETS_TABLE", "test-snippets")
    monkeypatch.setenv("POWERTOOLS_SERVICE_NAME", "test")
    monkeypatch.setenv("POWERTOOLS_METRICS_NAMESPACE", "Test")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")


@pytest.fixture
def dynamodb_table():
    with mock_aws():
        dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
        dynamodb.create_table(
            TableName="test-snippets",
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        yield dynamodb


def _make_sns_event(snippet_id="abc-123", user_id="user-456"):
    message = json.dumps(
        {
            "snippetId": snippet_id,
            "userId": user_id,
            "title": "Test Snippet",
            "language": "python",
            "createdAt": "2025-01-01T00:00:00+00:00",
        }
    )
    return {
        "Records": [
            {
                "Sns": {
                    "Message": message,
                    "Subject": "new-snippet",
                    "TopicArn": "arn:aws:sns:us-east-1:123456789012:test-topic",
                }
            }
        ]
    }


class TestCounterLambda:
    def test_increments_counter(self, dynamodb_table):
        from src.counter.app import lambda_handler

        event = _make_sns_event()
        lambda_handler(event, FakeLambdaContext())

        table = dynamodb_table.Table("test-snippets")
        response = table.get_item(
            Key={"PK": "COUNTER#global", "SK": "COUNTER#snippets"}
        )

        assert "Item" in response
        assert response["Item"]["count"] == 1

    def test_increments_counter_multiple(self, dynamodb_table):
        from src.counter.app import lambda_handler

        for i in range(3):
            event = _make_sns_event(snippet_id=f"snip-{i}")
            lambda_handler(event, FakeLambdaContext())

        table = dynamodb_table.Table("test-snippets")
        response = table.get_item(
            Key={"PK": "COUNTER#global", "SK": "COUNTER#snippets"}
        )

        assert response["Item"]["count"] == 3
