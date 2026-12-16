"""Small in-memory stand-ins for DynamoDB and SQS, plus a loader for the Lambda modules."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]
# Tests must never reach a real AWS account, whatever the developer is logged in to.
os.environ["AWS_ACCESS_KEY_ID"] = "testing"
os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
os.environ.pop("AWS_PROFILE", None)
os.environ["AWS_CONFIG_FILE"] = os.devnull
os.environ["AWS_SHARED_CREDENTIALS_FILE"] = os.devnull
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")
os.environ.setdefault("AWS_REGION", "ap-south-1")
os.environ.setdefault("DDB_TABLE_NAME", "test-core")
os.environ.setdefault("SQS_QUEUE_URL", "https://sqs.ap-south-1.amazonaws.com/000000000000/test")


def load(name: str, relpath: str):
    """Import a Lambda handler file under a unique module name (both are called app.py)."""
    folder = str((ROOT / relpath).parent)
    if folder not in sys.path:
        sys.path.insert(0, folder)
    spec = importlib.util.spec_from_file_location(name, ROOT / relpath)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeTable:
    def __init__(self):
        self.items: dict[tuple[str, str], dict] = {}

    def get_item(self, Key, **_):
        item = self.items.get((Key["PK"], Key["SK"]))
        return {"Item": dict(item)} if item else {}

    def put_item(self, Item, ConditionExpression=None, ExpressionAttributeValues=None, **_):
        key = (Item["PK"], Item["SK"])
        if ConditionExpression and "ver" in ConditionExpression:  # optimistic locking (shared.write)
            current = self.items.get(key, {}).get("ver")
            ok = current is None if "attribute_not_exists" in ConditionExpression else current == ExpressionAttributeValues[":v"]
            if not ok:
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        elif ConditionExpression and key in self.items:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        self.items[key] = dict(Item)

    def update_item(self, Key, ExpressionAttributeValues, UpdateExpression="", ExpressionAttributeNames=None, **_):
        key = (Key["PK"], Key["SK"])
        item = self.items.setdefault(key, {"PK": Key["PK"], "SK": Key["SK"]})
        if UpdateExpression.startswith("ADD #k0"):  # impact counters: "ADD #k0 :v0, ... [SET #ttl = :ttl]"
            names, values = ExpressionAttributeNames or {}, ExpressionAttributeValues
            add, _, set_part = UpdateExpression[4:].partition(" SET ")
            for pair in add.split(", "):
                k, v = pair.split()
                item[names[k]] = item.get(names[k], 0) + values[v]
            if set_part:
                k, v = set_part.split(" = ")
                item[names[k]] = values[v]
            return {"Attributes": item}
        item["query_count"] = item.get("query_count", 0) + ExpressionAttributeValues[":inc"]
        item.setdefault("expires_at", ExpressionAttributeValues[":ttl"])
        return {"Attributes": {"query_count": item["query_count"]}}


class FakeSqs:
    def __init__(self):
        self.messages: list[str] = []

    def send_message(self, QueueUrl, MessageBody):
        self.messages.append(MessageBody)
        return {"MessageId": f"m{len(self.messages)}"}
