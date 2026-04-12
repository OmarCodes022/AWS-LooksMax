import json
import os
from decimal import Decimal
import boto3

table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def decimal_to_float(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: decimal_to_float(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [decimal_to_float(v) for v in obj]
    return obj


def handler(event, context):
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")

    if method == "DELETE":
        entry_id = (event.get("pathParameters") or {}).get("id")
        if not entry_id:
            return {"statusCode": 400, "body": json.dumps({"error": "missing id"})}
        table.delete_item(Key={"id": entry_id})
        return {"statusCode": 200, "body": json.dumps({"deleted": entry_id})}

    items = []
    response = table.scan()
    items.extend(response.get("Items", []))

    while "LastEvaluatedKey" in response:
        response = table.scan(ExclusiveStartKey=response["LastEvaluatedKey"])
        items.extend(response.get("Items", []))

    items.sort(key=lambda x: x.get("timestamp", ""), reverse=True)

    return {
        "statusCode": 200,
        "body": json.dumps(decimal_to_float(items)),
    }
