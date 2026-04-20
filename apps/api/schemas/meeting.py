from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field


class CreateMeetingFromTelegramPayload(BaseModel):
    telegram_chat_id: int
    telegram_message_id: int
    telegram_file_id: Optional[str] = None
    telegram_file_unique_id: Optional[str] = None
    mime_type: Optional[str] = None
    original_filename: Optional[str] = None
    transcript_text: Optional[str] = None
    source_type: str = Field(pattern="^(telegram_audio|telegram_voice|transcript_text)$")


class TopicOut(BaseModel):
    id: UUID
    text: str
    position: int

    class Config:
        from_attributes = True


class DecisionOut(BaseModel):
    id: UUID
    text: str

    class Config:
        from_attributes = True


class MeetingListItem(BaseModel):
    id: UUID
    title: str
    summary: Optional[str] = None
    status: str
    meeting_date: Optional[datetime] = None
    team_name: Optional[str] = None
    project_name: Optional[str] = None
    client_name: Optional[str] = None
    open_action_items_count: int = 0
    action_items_count: int = 0
    decisions_count: int = 0


class MeetingDetailOut(BaseModel):
    id: UUID
    title: str
    summary: Optional[str] = None
    status: str
    meeting_date: Optional[datetime] = None
    language: Optional[str] = None
    duration_seconds: Optional[int] = None
    team_name: Optional[str] = None
    project_name: Optional[str] = None
    client_name: Optional[str] = None
    participants: list[str] = []
    transcript: Optional[str] = None
    decisions: list[DecisionOut] = []
    topics: list[TopicOut] = []


class UpdateMeetingRequest(BaseModel):
    title: Optional[str] = None
    summary: Optional[str] = None
    full_transcript: Optional[str] = None
    team_name: Optional[str] = None
    project_name: Optional[str] = None
    client_name: Optional[str] = None
    participants: Optional[list[str]] = None
    decisions: Optional[list[str]] = None
    topics: Optional[list[str]] = None


class RefineMeetingRequest(BaseModel):
    instruction: str = Field(min_length=3, max_length=300)
