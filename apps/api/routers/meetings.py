from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.api.db.models.action_item import ActionItem
from apps.api.db.models.decision import Decision
from apps.api.db.models.meeting import Meeting
from apps.api.db.models.processing_job import ProcessingJob
from apps.api.db.models.topic import Topic
from apps.api.db.session import get_db
from apps.api.schemas.meeting import MeetingDetailOut, RefineMeetingRequest, UpdateMeetingRequest
from apps.api.services.dashboard import fetch_meeting_detail, fetch_meetings
from apps.api.services.meeting_ai import MeetingAIError, analyze_transcript

router = APIRouter(prefix="/meetings", tags=["meetings"])


def _normalize_priority(value: str | None) -> str:
    priority = (value or "medium").strip().lower()
    if priority in {"low", "past"}:
        return "low"
    if priority in {"high", "yuqori"}:
        return "high"
    return "medium"


def _action_description(item: dict) -> str:
    task = item.get("task") or item.get("description") or "Topshiriqni aniqlashtirish kerak"
    deadline = item.get("deadline") or item.get("due_date")
    if deadline and str(deadline).strip().lower() not in {"noma'lum", "nomalum", "unknown", "none", "null"}:
        return f"{task} (muddat: {deadline})"
    return str(task)


def _action_owner(item: dict) -> str | None:
    owner = item.get("assignee") or item.get("owner_name")
    if not owner or str(owner).strip().lower() in {"unassigned", "biriktirilmagan", "noma'lum", "nomalum"}:
        return None
    return str(owner).strip()


def _meeting_to_detail(meeting: Meeting) -> MeetingDetailOut:
    return MeetingDetailOut(
        id=meeting.id,
        title=meeting.title or "Untitled meeting",
        summary=meeting.summary,
        status=meeting.status,
        meeting_date=meeting.meeting_date or meeting.created_at,
        language=meeting.language,
        duration_seconds=meeting.duration_seconds,
        team_name=meeting.team_name,
        project_name=meeting.project_name,
        client_name=meeting.client_name,
        participants=meeting.participants_json or [],
        transcript=meeting.full_transcript,
        decisions=meeting.decisions,
        topics=meeting.topics,
    )


@router.get("")
async def list_meetings(
    q: str | None = Query(default=None),
    from_date: datetime | None = Query(default=None),
    to_date: datetime | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    return await fetch_meetings(db, query=q, from_date=from_date, to_date=to_date)


@router.get("/{meeting_id}")
async def get_meeting(meeting_id: str, db: AsyncSession = Depends(get_db)):
    meeting = await fetch_meeting_detail(db, meeting_id)
    if meeting is None:
        raise HTTPException(status_code=404, detail="Meeting not found")
    return _meeting_to_detail(meeting)


@router.patch("/{meeting_id}")
async def update_meeting(meeting_id: str, payload: UpdateMeetingRequest, db: AsyncSession = Depends(get_db)):
    meeting = await fetch_meeting_detail(db, meeting_id)
    if meeting is None:
        raise HTTPException(status_code=404, detail="Meeting not found")

    updates = payload.model_dump(exclude_unset=True)
    decisions = updates.pop("decisions", None)
    topics = updates.pop("topics", None)
    participants = updates.pop("participants", None)

    for key, value in updates.items():
        if key == "full_transcript":
            setattr(meeting, "full_transcript", value)
        else:
            setattr(meeting, key, value)

    if participants is not None:
        meeting.participants_json = participants

    if decisions is not None:
        await db.execute(delete(Decision).where(Decision.meeting_id == meeting.id))
        for text in decisions:
            if text.strip():
                db.add(Decision(meeting_id=meeting.id, text=text.strip()))

    if topics is not None:
        await db.execute(delete(Topic).where(Topic.meeting_id == meeting.id))
        for index, text in enumerate(topics):
            if text.strip():
                db.add(Topic(meeting_id=meeting.id, text=text.strip(), position=index))

    await db.commit()
    db.expire_all()
    refreshed = await fetch_meeting_detail(db, meeting_id)
    return _meeting_to_detail(refreshed)


@router.post("/{meeting_id}/refine")
async def refine_meeting(meeting_id: str, payload: RefineMeetingRequest, db: AsyncSession = Depends(get_db)):
    stmt = (
        select(Meeting)
        .where(Meeting.id == UUID(meeting_id))
        .options(selectinload(Meeting.decisions), selectinload(Meeting.topics), selectinload(Meeting.action_items))
    )
    meeting = (await db.execute(stmt)).scalar_one_or_none()
    if meeting is None:
        raise HTTPException(status_code=404, detail="Meeting not found")
    if not meeting.full_transcript:
        raise HTTPException(status_code=400, detail="Meeting has no transcript to refine")

    try:
        result = analyze_transcript(meeting.full_transcript, payload.instruction)
    except MeetingAIError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    meeting.summary = result.summary
    meeting.title = result.title
    meeting.language = result.language or meeting.language
    meeting.team_name = result.team_name or meeting.team_name
    meeting.project_name = result.project_name or meeting.project_name
    meeting.client_name = result.client_name or meeting.client_name
    meeting.participants_json = result.participants
    meeting.last_refinement_prompt = payload.instruction

    await db.execute(delete(Decision).where(Decision.meeting_id == meeting.id))
    await db.execute(delete(Topic).where(Topic.meeting_id == meeting.id))
    await db.execute(delete(ActionItem).where(ActionItem.meeting_id == meeting.id))

    for text in result.decisions:
        db.add(Decision(meeting_id=meeting.id, text=text))
    for index, text in enumerate(result.topics):
        db.add(Topic(meeting_id=meeting.id, text=text, position=index))
    for item in result.action_items:
        db.add(
            ActionItem(
                meeting_id=meeting.id,
                description=_action_description(item),
                owner_name=_action_owner(item),
                status=item.get("status") or "open",
                priority=_normalize_priority(item.get("priority")),
                notes=item.get("notes") or item.get("deadline"),
            )
        )

    processing_job = ProcessingJob(meeting_id=meeting.id, status="completed", progress=100, status_message="Refined")
    db.add(processing_job)
    await db.commit()
    db.expire_all()
    refreshed = await fetch_meeting_detail(db, meeting_id)
    return _meeting_to_detail(refreshed)
