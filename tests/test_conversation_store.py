import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pymongo.errors import DuplicateKeyError

from RAG import conversation_store


class MemoryCursor:
    def __init__(self, records):
        self.records = records

    def sort(self, field, direction):
        self.records.sort(
            key=lambda record: record[field],
            reverse=direction < 0,
        )
        return self

    def __iter__(self):
        return iter(self.records)


class MemoryCollection:
    def __init__(self):
        self.records = {}

    def find_one(self, query, projection=None):
        record = self.records.get(query["_id"])
        if record is None:
            return None
        if "user_id" in query and record.get("user_id") != query["user_id"]:
            return None
        return record

    def insert_one(self, record):
        if record["_id"] in self.records:
            raise DuplicateKeyError("duplicate thread id")
        self.records[record["_id"]] = record

    def update_one(self, query, update):
        self.records[query["_id"]].update(update["$set"])

    def find(self, query, projection=None):
        return MemoryCursor([
            record
            for record in self.records.values()
            if record["user_id"] == query["user_id"]
        ])


class MemorySaver:
    def __init__(self):
        self.checkpoints = {}

    def get_tuple(self, config):
        thread_id = config["configurable"]["thread_id"]
        return self.checkpoints.get(thread_id)


class ConversationStoreTests(unittest.TestCase):
    def setUp(self):
        self.collection = MemoryCollection()
        self.saver = MemorySaver()
        self.collection_patch = patch.object(
            conversation_store,
            "conversation_collection",
            self.collection,
        )
        self.saver_patch = patch.object(
            conversation_store,
            "mongo_memory_saver",
            self.saver,
        )
        self.collection_patch.start()
        self.saver_patch.start()
        self.addCleanup(self.collection_patch.stop)
        self.addCleanup(self.saver_patch.stop)

    def test_registers_new_conversation_to_authenticated_owner(self):
        conversation_store.register_conversation("thread-1", "user-1", "A question")

        record = self.collection.records["thread-1"]
        self.assertEqual(record["user_id"], "user-1")
        self.assertEqual(record["title"], "A question")
        self.assertIsInstance(record["created_at"], datetime)
        self.assertIsInstance(record["updated_at"], datetime)

    def test_denies_other_users_and_unowned_existing_checkpoints(self):
        now = datetime.now(timezone.utc)
        self.collection.records["private"] = {
            "_id": "private",
            "user_id": "user-1",
            "title": "Private",
            "created_at": now,
            "updated_at": now,
        }

        with self.assertRaises(HTTPException) as denied:
            conversation_store.get_conversation("private", "user-2")
        self.assertEqual(denied.exception.status_code, 404)

        with self.assertRaises(HTTPException) as rejected_chat:
            conversation_store.register_conversation("private", "user-2", "Takeover")
        self.assertEqual(rejected_chat.exception.status_code, 404)

        self.saver.checkpoints["legacy"] = object()
        with self.assertRaises(HTTPException) as unowned:
            conversation_store.register_conversation("legacy", "user-1", "Legacy")
        self.assertEqual(unowned.exception.status_code, 404)

    def test_reads_checkpoint_messages_and_lists_only_the_owner(self):
        now = datetime.now(timezone.utc)
        self.collection.records["thread-1"] = {
            "_id": "thread-1",
            "user_id": "user-1",
            "title": "Question",
            "created_at": now,
            "updated_at": now,
        }
        self.collection.records["thread-2"] = {
            "_id": "thread-2",
            "user_id": "user-2",
            "title": "Other user's question",
            "created_at": now,
            "updated_at": now,
        }
        self.saver.checkpoints["thread-1"] = SimpleNamespace(
            checkpoint={
                "channel_values": {
                    "messages": [
                        HumanMessage(
                            content=[
                                {
                                    "type": "text",
                                    "text": "Question about John Smith",
                                }
                            ]
                        ),
                        ToolMessage(content="Internal tool result", tool_call_id="call-1"),
                        AIMessage(content="Answer for test@example.com"),
                    ]
                }
            }
        )

        history = conversation_store.get_conversation("thread-1", "user-1")
        listed = conversation_store.list_conversations("user-1")

        self.assertEqual(
            [(message.role, message.content) for message in history.messages],
            [
                ("user", "Question about [REDACTED_PERSON]"),
                ("assistant", "Answer for [REDACTED_EMAIL_ADDRESS]"),
            ],
        )
        self.assertEqual([item.thread_id for item in listed], ["thread-1"])


if __name__ == "__main__":
    unittest.main()
