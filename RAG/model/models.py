from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

class ChatRequest(BaseModel):
    query:str
    thread_id: str = Field(min_length=1, max_length=128)
    user_id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(min_length=1, max_length=128)

class ConversationSummary(BaseModel):
    thread_id: str
    title: str
    created_at: datetime
    updated_at: datetime

class ConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str

class ConversationDetail(ConversationSummary):
    messages: list[ConversationMessage]

class DocumentSummary(BaseModel):
    document_id: str
    filename: str
    status: str
    file_size: int
    total_pages: int
    gcs_object_name: str | None
    uploaded_at: datetime

