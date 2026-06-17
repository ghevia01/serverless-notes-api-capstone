import json
import os

import boto3
from aws_lambda_powertools import Logger, Metrics, Tracer
from aws_lambda_powertools.metrics import MetricUnit
from aws_lambda_powertools.utilities.typing import LambdaContext

tracer = Tracer()
logger = Logger()
metrics = Metrics()

TABLE_NAME = os.environ["SNIPPETS_TABLE"]

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)


@tracer.capture_lambda_handler
@logger.inject_lambda_context
@metrics.log_metrics(capture_cold_start_metric=True)
def lambda_handler(event: dict, context: LambdaContext) -> None:
    for record in event["Records"]:
        message = json.loads(record["Sns"]["Message"])
        snippet_id = message["snippetId"]
        user_id = message["userId"]

        logger.info(
            "Incrementing snippet counter",
            extra={"snippet_id": snippet_id, "user_id": user_id},
        )

        table.update_item(
            Key={"PK": "COUNTER#global", "SK": "COUNTER#snippets"},
            UpdateExpression="ADD #count :inc",
            ExpressionAttributeNames={"#count": "count"},
            ExpressionAttributeValues={":inc": 1},
        )

        metrics.add_metric(name="CounterIncremented", unit=MetricUnit.Count, value=1)
