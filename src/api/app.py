import json
import os
import uuid
from datetime import datetime, timezone

import boto3
from aws_lambda_powertools import Logger, Metrics, Tracer
from aws_lambda_powertools.event_handler import APIGatewayHttpResolver
from aws_lambda_powertools.event_handler.exceptions import NotFoundError
from aws_lambda_powertools.logging import correlation_paths
from aws_lambda_powertools.metrics import MetricUnit
from aws_lambda_powertools.utilities.typing import LambdaContext

tracer = Tracer()
logger = Logger()
metrics = Metrics()
app = APIGatewayHttpResolver()

TABLE_NAME = os.environ["SNIPPETS_TABLE"]
BUCKET_NAME = os.environ["SNIPPETS_BUCKET"]
SNS_TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)
s3_client = boto3.client("s3")
sns_client = boto3.client("sns")


def _get_user_sub(event: dict) -> str:
    """Extract the Cognito user sub from the JWT claims."""
    return event["requestContext"]["authorizer"]["jwt"]["claims"]["sub"]


@app.post("/snippets")
@tracer.capture_method
def create_snippet():
    body = app.current_event.json_body
    user_sub = _get_user_sub(app.current_event.raw_event)

    snippet_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    title = body.get("title", "Untitled")
    language = body.get("language", "text")
    content = body.get("content", "")
    size = len(content.encode("utf-8"))

    s3_key = f"{user_sub}/{snippet_id}.txt"

    s3_client.put_object(
        Bucket=BUCKET_NAME,
        Key=s3_key,
        Body=content.encode("utf-8"),
        ContentType="text/plain",
    )

    table.put_item(
        Item={
            "PK": f"USER#{user_sub}",
            "SK": f"SNIP#{now}#{snippet_id}",
            "snippetId": snippet_id,
            "title": title,
            "language": language,
            "s3Key": s3_key,
            "size": size,
            "createdAt": now,
        }
    )

    sns_client.publish(
        TopicArn=SNS_TOPIC_ARN,
        Message=json.dumps(
            {
                "snippetId": snippet_id,
                "userId": user_sub,
                "title": title,
                "language": language,
                "createdAt": now,
            }
        ),
        Subject="new-snippet",
    )

    metrics.add_metric(name="SnippetCreated", unit=MetricUnit.Count, value=1)
    logger.info("Snippet created", extra={"snippet_id": snippet_id, "user": user_sub})

    return {"statusCode": 201, "snippetId": snippet_id}


@app.get("/snippets")
@tracer.capture_method
def list_snippets():
    user_sub = _get_user_sub(app.current_event.raw_event)

    response = table.query(
        KeyConditionExpression="PK = :pk AND begins_with(SK, :sk_prefix)",
        ExpressionAttributeValues={
            ":pk": f"USER#{user_sub}",
            ":sk_prefix": "SNIP#",
        },
        ScanIndexForward=False,
    )

    snippets = [
        {
            "snippetId": item["snippetId"],
            "title": item["title"],
            "language": item["language"],
            "size": int(item["size"]),
            "createdAt": item["createdAt"],
        }
        for item in response["Items"]
    ]

    return {"snippets": snippets}


@app.get("/snippets/<id>")
@tracer.capture_method
def get_snippet(id: str):
    user_sub = _get_user_sub(app.current_event.raw_event)

    response = table.query(
        KeyConditionExpression="PK = :pk AND begins_with(SK, :sk_prefix)",
        ExpressionAttributeValues={
            ":pk": f"USER#{user_sub}",
            ":sk_prefix": "SNIP#",
        },
    )

    item = next(
        (i for i in response["Items"] if i["snippetId"] == id),
        None,
    )

    if not item:
        raise NotFoundError(f"Snippet {id} not found")

    presigned_url = s3_client.generate_presigned_url(
        ClientMethod="get_object",
        Params={"Bucket": BUCKET_NAME, "Key": item["s3Key"]},
        ExpiresIn=300,
    )

    return {
        "snippetId": item["snippetId"],
        "title": item["title"],
        "language": item["language"],
        "size": int(item["size"]),
        "createdAt": item["createdAt"],
        "downloadUrl": presigned_url,
    }


@app.delete("/snippets/<id>")
@tracer.capture_method
def delete_snippet(id: str):
    user_sub = _get_user_sub(app.current_event.raw_event)

    response = table.query(
        KeyConditionExpression="PK = :pk AND begins_with(SK, :sk_prefix)",
        ExpressionAttributeValues={
            ":pk": f"USER#{user_sub}",
            ":sk_prefix": "SNIP#",
        },
    )

    item = next(
        (i for i in response["Items"] if i["snippetId"] == id),
        None,
    )

    if not item:
        raise NotFoundError(f"Snippet {id} not found")

    s3_client.delete_object(Bucket=BUCKET_NAME, Key=item["s3Key"])

    table.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})

    metrics.add_metric(name="SnippetDeleted", unit=MetricUnit.Count, value=1)
    logger.info("Snippet deleted", extra={"snippet_id": id, "user": user_sub})

    return {"message": f"Snippet {id} deleted"}


@logger.inject_lambda_context(correlation_id_path=correlation_paths.API_GATEWAY_HTTP)
@tracer.capture_lambda_handler
@metrics.log_metrics(capture_cold_start_metric=True)
def lambda_handler(event: dict, context: LambdaContext) -> dict:
    return app.resolve(event, context)
