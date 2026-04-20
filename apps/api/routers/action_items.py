from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.db.models.action_item import ActionItem
from apps.api.db.models.meeting import Meeting
from apps.api.db.session import get_db
from apps.api.schemas.action_item import UpdateActionItemRequest
from apps.api.services.dashboard import fetch_action_items

router = APIRouter(prefix="/action-items", tags=["action-items"])


@router.get("")
async def list_action_items(
    owner: str | None = Query(default=None),
    status: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    return await fetch_action_items(db, owner=owner, status=status)


@router.patch("/{action_item_id}")
async def update_action_item(action_item_id: str, payload: UpdateActionItemRequest, db: AsyncSession = Depends(get_db)):
    stmt = (
        select(ActionItem, Meeting.title, Meeting.meeting_date)
        .join(Meeting, Meeting.id == ActionItem.meeting_id)
        .where(ActionItem.id == UUID(action_item_id))
    )
    row = (await db.execute(stmt)).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Action item not found")

    action_item = row[0]
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(action_item, key, value)
    await db.commit()

    return {
        "id": action_item.id,
        "meeting_id": action_item.meeting_id,
        "meeting_title": row[1],
        "meeting_date": row[2],
        "description": action_item.description,
        "owner_name": action_item.owner_name,
        "status": action_item.status,
        "priority": action_item.priority,
        "due_date": action_item.due_date,
        "notes": action_item.notes,
    }
