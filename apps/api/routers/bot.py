from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.core.config import settings
from apps.api.db.session import get_db
from apps.api.db.models.meeting import Meeting
from apps.api.db.models.processing_job import ProcessingJob
from apps.api.schemas.meeting import CreateMeetingFromTelegramPayload
from apps.worker.tasks.process_meeting import process_meeting_task

router = APIRouter(prefix="/bot", tags=["bot"])


@router.post("/meetings")
async def create_meeting_from_telegram(
    payload: CreateMeetingFromTelegramPayload,
    db: AsyncSession = Depends(get_db),
    x_internal_api_key: str | None = Header(default=None),
):
    if x_internal_api_key != settings.INTERNAL_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid internal api key")

    meeting = Meeting(
        source_type=payload.source_type,
        source_file_id=payload.telegram_file_id,
        source_file_unique_id=payload.telegram_file_unique_id,
        mime_type=payload.mime_type,
        original_filename=payload.original_filename,
        telegram_chat_id=payload.telegram_chat_id,
        telegram_message_id=payload.telegram_message_id,
        telegram_result_message_id=payload.telegram_message_id,
        full_transcript=payload.transcript_text,
        title="Processing meeting...",
        status="queued",
    )
    db.add(meeting)
    await db.flush()

    job = ProcessingJob(meeting_id=meeting.id, status="queued", progress=5, status_message="Queued for processing")
    db.add(job)
    await db.commit()
    await db.refresh(meeting)

    try:
        process_meeting_task.delay(str(meeting.id), payload.model_dump())
    except Exception as exc:
        meeting.status = "failed"
        job.status = "failed"
        job.status_message = "Could not enqueue processing"
        job.error_message = str(exc)
        await db.commit()
        raise HTTPException(status_code=503, detail=f"Could not enqueue meeting processing: {exc}") from exc

    return {"meeting_id": str(meeting.id), "status": "queued"}


@router.get("/meetings/by-message")
async def get_meeting_by_message(
    chat_id: int = Query(...),
    message_id: int = Query(...),
    db: AsyncSession = Depends(get_db),
    x_internal_api_key: str | None = Header(default=None),
):
    if x_internal_api_key != settings.INTERNAL_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid internal api key")

    stmt = select(Meeting).where(
        Meeting.telegram_chat_id == chat_id,
        Meeting.telegram_result_message_id == message_id,
    )
    meeting = (await db.execute(stmt)).scalar_one_or_none()
    if meeting is None:
        raise HTTPException(status_code=404, detail="Meeting not found")
    return {"meeting_id": str(meeting.id), "status": meeting.status, "title": meeting.title}
