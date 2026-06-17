import json
import os
import uuid
from dataclasses import dataclass

import boto3
import pytest
from moto import mock_aws


@dataclass
class FakeLambdaContext:
    function_name: str = "test-function"
    memory_limit_in_mb: int = 128
    invoked_function_arn: str = "arn:aws:lambda:us-east-1:123456789012:function:test"
    aws_request_id: str = "test-request-id"


@pytest.fixture(autouse=True)
def env_vars(monkeypatch):
    monkeypatch.setenv("SNIPPETS_TABLE", "test-snippets")
    monkeypatch.setenv("SNIPPETS_BUCKET", "test-snippets-bucket")
    monkeypatch.setenv("SNS_TOPIC_ARN", "arn:aws:sns:us-east-1:123456789012:test-topic")
    monkeypatch.setenv("POWERTOOLS_SERVICE_NAME", "test")
    monkeypatch.setenv("POWERTOOLS_METRICS_NAMESPACE", "Test")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")


@pytest.fixture
def aws_resources():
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

        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="test-snippets-bucket")

        sns = boto3.client("sns", region_name="us-east-1")
        sns.create_topic(Name="test-topic")

        yield


def _make_event(method, path, body=None, user_sub="test-user-123", path_params=None):
    event = {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "requestContext": {
            "http": {"method": method, "path": path},
            "routeKey": f"{method} {path}",
            "accountId": "123456789012",
            "requestId": str(uuid.uuid4()),
            "authorizer": {
                "jwt": {"claims": {"sub": user_sub}},
            },
            "stage": "$default",
        },
        "headers": {"content-type": "application/json"},
        "isBase64Encoded": False,
    }
    if body:
        event["body"] = json.dumps(body)
    if path_params:
        event["pathParameters"] = path_params
    return event


class TestCreateSnippet:
    def test_create_snippet_success(self, aws_resources):
        from src.api.app import lambda_handler

        event = _make_event(
            "POST",
            "/snippets",
            body={
                "title": "Hello World",
                "language": "python",
                "content": "print('hello')",
            },
        )

        response = lambda_handler(event, FakeLambdaContext())
        body = json.loads(response["body"])

        assert response["statusCode"] == 201
        assert "snippetId" in body

    def test_create_snippet_defaults(self, aws_resources):
        from src.api.app import lambda_handler

        event = _make_event("POST", "/snippets", body={"content": "some code"})

        response = lambda_handler(event, FakeLambdaContext())
        body = json.loads(response["body"])

        assert response["statusCode"] == 201
        assert "snippetId" in body


class TestListSnippets:
    def test_list_empty(self, aws_resources):
        from src.api.app import lambda_handler

        event = _make_event("GET", "/snippets")
        response = lambda_handler(event, FakeLambdaContext())
        body = json.loads(response["body"])

        assert response["statusCode"] == 200
        assert body["snippets"] == []

    def test_list_after_create(self, aws_resources):
        from src.api.app import lambda_handler

        create_event = _make_event(
            "POST",
            "/snippets",
            body={"title": "Test", "language": "go", "content": "package main"},
        )
        lambda_handler(create_event, FakeLambdaContext())

        list_event = _make_event("GET", "/snippets")
        response = lambda_handler(list_event, FakeLambdaContext())
        body = json.loads(response["body"])

        assert response["statusCode"] == 200
        assert len(body["snippets"]) == 1
        assert body["snippets"][0]["title"] == "Test"


class TestGetSnippet:
    def test_get_not_found(self, aws_resources):
        from src.api.app import lambda_handler

        event = _make_event(
            "GET",
            "/snippets/nonexistent",
            path_params={"id": "nonexistent"},
        )
        response = lambda_handler(event, FakeLambdaContext())

        assert response["statusCode"] == 404

    def test_get_snippet_returns_presigned_url(self, aws_resources):
        from src.api.app import lambda_handler

        create_event = _make_event(
            "POST",
            "/snippets",
            body={"title": "URL Test", "language": "rust", "content": "fn main() {}"},
        )
        create_response = lambda_handler(create_event, FakeLambdaContext())
        snippet_id = json.loads(create_response["body"])["snippetId"]

        get_event = _make_event(
            "GET",
            f"/snippets/{snippet_id}",
            path_params={"id": snippet_id},
        )
        response = lambda_handler(get_event, FakeLambdaContext())
        body = json.loads(response["body"])

        assert response["statusCode"] == 200
        assert "downloadUrl" in body
        assert snippet_id in body["downloadUrl"]


class TestDeleteSnippet:
    def test_delete_not_found(self, aws_resources):
        from src.api.app import lambda_handler

        event = _make_event(
            "DELETE",
            "/snippets/nonexistent",
            path_params={"id": "nonexistent"},
        )
        response = lambda_handler(event, FakeLambdaContext())

        assert response["statusCode"] == 404

    def test_delete_success(self, aws_resources):
        from src.api.app import lambda_handler

        create_event = _make_event(
            "POST",
            "/snippets",
            body={"title": "To Delete", "language": "js", "content": "console.log()"},
        )
        create_response = lambda_handler(create_event, FakeLambdaContext())
        snippet_id = json.loads(create_response["body"])["snippetId"]

        delete_event = _make_event(
            "DELETE",
            f"/snippets/{snippet_id}",
            path_params={"id": snippet_id},
        )
        response = lambda_handler(delete_event, FakeLambdaContext())

        assert response["statusCode"] == 200

        list_event = _make_event("GET", "/snippets")
        list_response = lambda_handler(list_event, FakeLambdaContext())
        body = json.loads(list_response["body"])
        assert len(body["snippets"]) == 0
