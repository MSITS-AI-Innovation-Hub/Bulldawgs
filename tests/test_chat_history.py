"""Exercise saved chat ownership, snapshots and concurrent deletion."""

import json
from uuid import uuid4

import boto3
import pytest

from chat_service import handler
from chat_service.history import History
from chat_service.service import ChatError

mock_aws = pytest.importorskip("moto").mock_aws


@pytest.fixture
def storage():
    with mock_aws():
        resource = boto3.resource("dynamodb", region_name="us-east-1")
        client = boto3.client("dynamodb", region_name="us-east-1")
        table = resource.create_table(
            TableName="history", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": key, "AttributeType": "S"} for key in ("pk", "sk", "recent")],
            GlobalSecondaryIndexes=[{"IndexName": "recent", "Projection": {"ProjectionType": "ALL"},
                                     "KeySchema": [{"AttributeName": "pk", "KeyType": "HASH"},
                                                   {"AttributeName": "recent", "KeyType": "RANGE"}]}],
        )
        yield table, client


def test_snapshot_and_duplicate_send_through_handler(storage, monkeypatch):
    owner = str(uuid4())
    chat_id = str(uuid4())
    turn_id = f"1800000000000-{uuid4()}"
    request = {"question": "What are the fictional steps?", "division": "PE", "mode": "evidence"}
    source = {"id": "S1", "excerpt": "Original excerpt", "metadata": {"edition": "1"}, "review_notes": "Draft"}
    calls = []

    def answer(payload, _backend, _earlier=None):
        calls.append(payload)
        return {"answer": "Evidence [S1]", "citations": [source], "draft": True, "status": "retrieval_only", "generated": False}

    monkeypatch.setenv("COGNITO_CLIENT_ID", "test")
    monkeypatch.setattr(handler, "history_storage", lambda: storage)
    monkeypatch.setattr(handler, "backend", lambda: None)
    monkeypatch.setattr(handler, "chat", answer)

    def post(route, body, sub=owner):
        result = handler.handler({"routeKey": f"POST /chat/history/{route}", "body": json.dumps(body),
                                  "requestContext": {"authorizer": {"jwt": {"claims": {
                                      "sub": sub, "client_id": "test", "token_use": "access"}}}}}, None)
        return result["statusCode"], json.loads(result["body"])

    assert post("create", {"chatId": chat_id, "title": "Fictional steps"})[0] == 200
    body = {"chatId": chat_id, "turnId": turn_id, "request": request}
    status, completed = post("turn", body)
    assert status == 200
    source["excerpt"] = "Changed excerpt"
    assert post("turn", body) == (200, completed)
    assert len(calls) == 1
    assert post("get", {"chatId": chat_id})[1]["turns"] == [completed["turn"]]
    assert completed["turn"]["response"]["citations"][0]["excerpt"] == "Original excerpt"
    other = str(uuid4())
    assert post("list", {}, other)[1]["chats"] == []
    assert post("get", {"chatId": chat_id}, other)[0] == 404
    assert post("turn", body, other)[0] == 404
    assert post("delete", {"chatId": chat_id}, other)[0] == 200
    assert post("get", {"chatId": chat_id})[0] == 200


def test_delete_while_reply_is_in_flight(storage):
    store = History(*storage, str(uuid4()))
    chat_id = str(uuid4())
    request = {"question": "Fictional review"}
    store.create(chat_id, "Fictional review")

    def answer(_request):
        assert store.delete(chat_id)["done"]
        return {"answer": "A late reply"}

    with pytest.raises(ChatError, match="unavailable"):
        store.send(chat_id, f"1800000000000-{uuid4()}", request, answer)
    with pytest.raises(ChatError, match="unavailable"):
        store.create(chat_id, "Fictional review")
    assert store.listing(None)["chats"] == []
    assert storage[0].scan()["Items"] == [{**store.meta(chat_id), "state": "deleted"}]


def test_refusals_and_resumable_deletion(storage):
    store = History(*storage, str(uuid4()))
    chat_id = str(uuid4())
    store.create(chat_id, "Fictional review")

    def blocked(_request, _earlier=None):
        raise ChatError(422, "OUTPUT_GROUNDING_BLOCKED", "A supported answer could not be verified.")

    for index in range(26):
        turn = store.send(chat_id, f"{1800000000000 + index}-{uuid4()}", {"question": "Fictional review"}, blocked)
        assert turn["error"]["code"] == "OUTPUT_GROUNDING_BLOCKED"
    page = store.get(chat_id)
    assert len(page["turns"]) == 20
    assert len(store.get(chat_id, cursor=page["cursor"])["turns"]) == 6
    assert store.delete(chat_id) == {"done": False}
    with pytest.raises(ChatError, match="unavailable"):
        store.get(chat_id)
    assert store.listing(None)["chats"][0]["deleting"]
    assert store.delete(chat_id) == {"done": True}
    assert store.listing(None)["chats"] == []


def test_a_turn_is_answered_with_the_earlier_turns_of_the_same_chat(storage):
    history = History(storage[0], storage[1], str(uuid4()))
    chat_id = str(uuid4())
    history.create(chat_id, "Review Summary")
    seen = []

    def answer(request, earlier=None):
        seen.append(earlier)
        return {"answer": f"Answer to {request['question']}", "citations": [], "draft": True,
                "status": "answered", "generated": True}

    for n, question in enumerate(["Who receives the Review Summary?", "And how long do they have?"]):
        history.send(chat_id, f"180000000000{n}-{uuid4()}", {"question": question, "division": "PE"}, answer)
    assert seen[0] is None
    assert seen[1] == [{"question": "Who receives the Review Summary?",
                        "answer": "Answer to Who receives the Review Summary?"}]
    other = str(uuid4())
    history.create(other, "Other")
    history.send(other, f"1800000000009-{uuid4()}", {"question": "Unrelated", "division": "PE"}, answer)
    assert seen[2] is None
