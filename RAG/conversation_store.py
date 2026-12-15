from datetime import datetime, timezone
from typing import Any
from fastapi import HTTPException
from langchain_core.messages import AIMessage, HumanMessage
from pymongo.errors import DuplicateKeyError
from mongoDb.mongo_connect import mongo_client, mongo_memory_saver
from rag.model.models import ConversationDetail, ConversationMessage, ConversationSummary
from rag_security.output_guardrails import validate_llm_output
from rag_security.pii_vault import redact_pii_for_history

conversation_collection = mongo_client["openrag"]["conversations"]

def register_conversation(thread_id: str, user_id: str, title: str) -> None:
    now = datetime.now(timezone.utc)
    conversation = conversation_collection.find_one({"_id": thread_id})

    if conversation is not None:
        if conversation.get("user_id") != user_id:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        conversation_collection.update_one(
            {"_id": thread_id},
            {"$set": {"updated_at": now}},
        )
        return

    checkpoint = mongo_memory_saver.get_tuple(
        {"configurable": {"thread_id": thread_id}}
    )
    if checkpoint is not None:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    try:
        conversation_collection.insert_one({
            "_id": thread_id,
            "user_id": user_id,
            "title": title[:80],
            "created_at": now,
            "updated_at": now,
        })
    except DuplicateKeyError:
        conversation = conversation_collection.find_one({"_id": thread_id})
        if conversation is None or conversation.get("user_id") != user_id:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        conversation_collection.update_one(
            {"_id": thread_id},
            {"$set": {"updated_at": now}},
        )


def list_conversations(user_id: str) -> list[ConversationSummary]:
    records = conversation_collection.find(
        {"user_id": user_id},
        {"title": 1, "created_at": 1, "updated_at": 1},
    ).sort("updated_at", -1)
    return [
        ConversationSummary(
            thread_id=record["_id"],
            title=redact_pii_for_history(record["title"]),
            created_at=record["created_at"],
            updated_at=record["updated_at"],
        )
        for record in records
    ]


def _message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif (
                isinstance(part, dict)
                and part.get("type") == "text"
                and isinstance(part.get("text"), str)
            ):
                parts.append(part["text"])
        return "\n".join(parts)
    return ""


def get_conversation(thread_id: str, user_id: str) -> ConversationDetail:
    record = conversation_collection.find_one(
        {"_id": thread_id, "user_id": user_id}
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    checkpoint_tuple = mongo_memory_saver.get_tuple(
        {"configurable": {"thread_id": thread_id}}
    )
    stored_messages = []
    if checkpoint_tuple is not None:
        channel_values = checkpoint_tuple.checkpoint.get("channel_values", {})
        stored_messages = channel_values.get("messages", [])

    messages = []
    for message in stored_messages:
        if isinstance(message, HumanMessage):
            role = "user"
        elif isinstance(message, AIMessage) and not message.tool_calls:
            role = "assistant"
        else:
            continue

        content = _message_text(message.content)
        if not content.strip():
            continue
        content = redact_pii_for_history(content)
        if role == "assistant":
            content = validate_llm_output(content)
        messages.append(ConversationMessage(role=role, content=content))

    return ConversationDetail(
        thread_id=record["_id"],
        title=redact_pii_for_history(record["title"]),
        created_at=record["created_at"],
        updated_at=record["updated_at"],
        messages=messages,
    )
