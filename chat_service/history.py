"""Owner-scoped chat history. Records contain user-visible content only."""

import json
import re
import time

from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import BotoCoreError, ClientError

from .service import ChatError, validate_request


UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
TURN = r"[0-9]{13}-" + UUID
INTERRUPTED = {"code": "TURN_INTERRUPTED", "message": "The reply was interrupted. Send the question again to start a new attempt."}


def identifier(value, pattern):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ChatError(400, "INVALID_HISTORY_ID", "Invalid conversation or turn identifier.")
    return value


def wire(item):
    serializer = TypeSerializer()
    return {key: serializer.serialize(value) for key, value in item.items()}


def missing():
    return ChatError(404, "CHAT_NOT_FOUND", "This conversation is unavailable.")


class History:
    def __init__(self, table, client, owner):
        self.table = table
        self.client = client
        self.owner = f"USER#{owner}"

    def meta(self, chat_id):
        return {"pk": self.owner, "sk": f"CHAT#{chat_id}"}

    def turns(self, chat_id):
        return f"{self.owner}#CHAT#{chat_id}"

    def read(self, key):
        return self.table.get_item(Key=key, ConsistentRead=True).get("Item")

    def require(self, chat_id):
        item = self.read(self.meta(chat_id))
        if not item or item["state"] != "active":
            raise missing()
        return item

    @staticmethod
    def summary(item):
        return {"id": item["sk"][5:], "title": item.get("title", "Deleted conversation"),
                "updated": item.get("recent", "")[:13], "deleting": item["state"] != "active"}

    def listing(self, cursor):
        args = {"IndexName": "recent", "KeyConditionExpression": "pk = :owner",
                "ExpressionAttributeValues": {":owner": self.owner}, "ScanIndexForward": False, "Limit": 25}
        if cursor is not None:
            if not isinstance(cursor, str) or not re.fullmatch(TURN, cursor):
                raise ChatError(400, "INVALID_CURSOR", "Invalid history cursor.")
            args["ExclusiveStartKey"] = {**self.meta(cursor[14:]), "recent": cursor}
        page = self.table.query(**args)
        # The index can lag deletion; check the owner record.
        current = [self.read({"pk": self.owner, "sk": item["sk"]}) for item in page["Items"]]
        return {"chats": [self.summary(item) for item in current if item and item["state"] != "deleted"],
                "cursor": page.get("LastEvaluatedKey", {}).get("recent")}

    def create(self, chat_id, title):
        if not isinstance(title, str) or not title.strip() or len(title) > 100:
            raise ChatError(400, "INVALID_TITLE", "A conversation title is required.")
        key = self.meta(chat_id)
        item = {**key, "state": "active", "title": title, "recent": f"{int(time.time() * 1000):013d}-{chat_id}"}
        try:
            self.table.put_item(Item=item, ConditionExpression="attribute_not_exists(pk)")
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            item = self.require(chat_id)
        return self.summary(item)

    @staticmethod
    def visible(item, chat_id):
        turn = json.loads(item["request"])
        result = {"id": item["sk"], "chatId": chat_id, "request": turn, "created": int(item["created"])}
        if "outcome" in item:
            result.update(json.loads(item["outcome"]))
        elif time.time() - int(item["created"]) > 60:
            result.update(error=INTERRUPTED)
        else:
            result.update(pending=True)
        return result

    def get(self, chat_id, turn_id=None, cursor=None):
        self.require(chat_id)
        pk = self.turns(chat_id)
        if turn_id is not None:
            item = self.read({"pk": pk, "sk": identifier(turn_id, TURN)})
            result = {"turn": self.visible(item, chat_id) if item else None}
        else:
            args = {"KeyConditionExpression": "pk = :pk", "ExpressionAttributeValues": {":pk": pk},
                    "ScanIndexForward": False, "ConsistentRead": True, "Limit": 20}
            if cursor is not None:
                args["ExclusiveStartKey"] = {"pk": pk, "sk": identifier(cursor, TURN)}
            page = self.table.query(**args)
            result = {"turns": [self.visible(item, chat_id) for item in reversed(page["Items"])],
                      "cursor": page.get("LastEvaluatedKey", {}).get("sk")}
        self.require(chat_id)
        return result

    def transaction(self, *items):
        try:
            self.client.transact_write_items(TransactItems=list(items))
            return True
        except self.client.exceptions.TransactionCanceledException as error:
            if any(reason.get("Code") == "ConditionalCheckFailed"
                   for reason in error.response.get("CancellationReasons", [])):
                return False
            raise

    def earlier(self, chat_id, turn_id, limit=3):
        """The last few completed turns before this one, oldest first, as {"question", "answer"}."""
        try:
            page = self.table.query(KeyConditionExpression="pk = :pk AND sk < :sk",
                                    ExpressionAttributeValues={":pk": self.turns(chat_id), ":sk": turn_id},
                                    ScanIndexForward=False, ConsistentRead=True, Limit=limit)
        except (ClientError, BotoCoreError):
            return []
        out = []
        for item in reversed(page.get("Items", [])):
            try:
                question = json.loads(item["request"]).get("question", "")
                answer = (json.loads(item.get("outcome", "{}")).get("response") or {}).get("answer", "")
            except (ValueError, TypeError, AttributeError):
                continue
            if isinstance(question, str) and question:
                out.append({"question": question, "answer": answer if isinstance(answer, str) else ""})
        return out

    def send(self, chat_id, turn_id, request, answer):
        validate_request(request)
        key = {"pk": self.turns(chat_id), "sk": turn_id}
        meta = self.meta(chat_id)
        item = {**key, "request": json.dumps(request, ensure_ascii=False, sort_keys=True), "created": int(time.time())}
        table = self.table.name
        active = {"TableName": table, "Key": wire(meta), "ConditionExpression": "#state = :active",
                  "ExpressionAttributeNames": {"#state": "state"},
                  "ExpressionAttributeValues": wire({":active": "active"})}
        touch = {**active, "UpdateExpression": "SET recent = :recent",
                 "ExpressionAttributeValues": wire({":active": "active", ":recent": f"{int(time.time() * 1000):013d}-{chat_id}"})}
        if not self.transaction({"Update": touch}, {"Put": {"TableName": table, "Item": wire(item),
                                                           "ConditionExpression": "attribute_not_exists(pk)"}}):
            previous = self.read(key)
            self.require(chat_id)
            if previous and previous["request"] == item["request"]:
                return self.visible(previous, chat_id)
            raise ChatError(409, "TURN_CONFLICT", "This turn identifier is already in use.")
        try:
            earlier = self.earlier(chat_id, turn_id)
            outcome = {"response": answer(request, earlier) if earlier else answer(request)}
        except ChatError as error:
            outcome = {"error": {"code": error.code, "message": error.message}}
        except (ClientError, BotoCoreError):
            outcome = {"error": {"code": "AWS_UNAVAILABLE", "message": "The service is temporarily unavailable. Try again later."}}
        item["outcome"] = json.dumps(outcome, ensure_ascii=False)
        if not self.transaction({"ConditionCheck": active}, {"Update": {
            "TableName": table, "Key": wire(key), "ConditionExpression": "attribute_exists(pk) AND attribute_not_exists(outcome)",
            "UpdateExpression": "SET outcome = :outcome", "ExpressionAttributeValues": wire({":outcome": item["outcome"]}),
        }}):
            raise missing()
        return self.visible(item, chat_id)

    def delete(self, chat_id):
        key = self.meta(chat_id)
        item = self.read(key)
        if not item:
            try:
                self.table.put_item(Item={**key, "state": "deleted"}, ConditionExpression="attribute_not_exists(pk)")
                return {"done": True}
            except self.table.meta.client.exceptions.ConditionalCheckFailedException:
                pass
        elif item["state"] == "deleted":
            return {"done": True}
        try:
            self.table.update_item(Key=key, UpdateExpression="SET #state = :deleting REMOVE title",
                                   ConditionExpression="#state IN (:active, :deleting)",
                                   ExpressionAttributeNames={"#state": "state"},
                                   ExpressionAttributeValues={":active": "active", ":deleting": "deleting"})
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            return {"done": True}
        page = self.table.query(KeyConditionExpression="pk = :pk",
                                ExpressionAttributeValues={":pk": self.turns(chat_id)},
                                ConsistentRead=True, ProjectionExpression="pk, sk", Limit=25)
        with self.table.batch_writer() as batch:
            for turn in page["Items"]:
                batch.delete_item(Key=turn)
        if page.get("LastEvaluatedKey"):
            return {"done": False}
        # Keep a tombstone so a replayed create cannot revive the chat.
        self.table.put_item(Item={**key, "state": "deleted"})
        return {"done": True}


def dispatch(route, payload, store, answer):
    if not isinstance(payload, dict):
        raise ChatError(400, "INVALID_REQUEST", "Expected a history request object.")
    if route == "list":
        return store.listing(payload.get("cursor"))
    chat_id = identifier(payload.get("chatId"), UUID)
    if route == "create":
        return store.create(chat_id, payload.get("title"))
    if route == "get":
        return store.get(chat_id, payload.get("turnId"), payload.get("cursor"))
    if route == "turn":
        return {"turn": store.send(chat_id, identifier(payload.get("turnId"), TURN), payload.get("request"), answer)}
    if route == "delete":
        return store.delete(chat_id)
    raise ChatError(404, "UNKNOWN_HISTORY_ROUTE", "Unknown history operation.")
