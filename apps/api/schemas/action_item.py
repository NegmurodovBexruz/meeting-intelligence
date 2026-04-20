from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


class ActionItemOut(BaseModel):
    id: UUID
    meeting_id: UUID
    meeting_title: Optional[str] = None
    meeting_date: Optional[datetime] = None
    description: str
    owner_name: Optional[str] = None
    status: str
    priority: str
    due_date: Optional[datetime] = None
    notes: Optional[str] = None


class UpdateActionItemRequest(BaseModel):
    description: Optional[str] = None
    owner_name: Optional[str] = None
    status: Optional[str] = None
    priority: Optional[str] = None
    notes: Optional[str] = None
