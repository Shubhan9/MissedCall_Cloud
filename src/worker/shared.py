"""Safe read-modify-write for the few DynamoDB items that hold a whole list as JSON.

The worker handles up to 5 messages at once, so two people can update the same list (scam
campaigns, check-ins, watched applications, alert subscribers) at the same moment. Each such
item carries a version number; a write only succeeds if nobody wrote since we read, otherwise
the whole update is re-run on fresh data. Nothing is sent before the write succeeds.
"""

from __future__ import annotations

import random
import time
from typing import Any, Callable, TypeVar

from botocore.exceptions import ClientError

T = TypeVar("T")


class Conflict(Exception):
    """Someone else wrote the item between our read and our write."""


def read(table: Any, key: dict[str, str]) -> tuple[dict[str, Any], int]:
    item = table.get_item(Key=key, ConsistentRead=True).get("Item") or {}
    return item, int(item.get("ver", 0))


def write(table: Any, key: dict[str, str], fields: dict[str, Any], ver: int) -> None:
    condition = "attribute_not_exists(ver)" if ver == 0 else "ver = :v"
    extra = {} if ver == 0 else {"ExpressionAttributeValues": {":v": ver}}
    try:
        table.put_item(Item={**key, **fields, "ver": ver + 1}, ConditionExpression=condition, **extra)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            raise Conflict() from exc
        raise


def retry(fn: Callable[[], T], attempts: int = 6) -> T:
    for i in range(attempts):
        try:
            return fn()
        except Conflict:
            if i == attempts - 1:
                raise
            time.sleep(0.02 * (i + 1) + random.random() * 0.03)
    raise Conflict()
