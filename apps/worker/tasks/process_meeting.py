import asyncio
from datetime import datetime, timezone
from uuid import UUID

import httpx
from sqlalchemy import select

from apps.api.core.config import settings
from apps.api.db.models.action_item import ActionItem
from apps.api.db.models.decision import Decision
from apps.api.db.models.meeting import Meeting
from apps.api.db.models.processing_job import ProcessingJob
from apps.api.db.models.topic import Topic
from apps.api.db.session import AsyncSessionLocal
from apps.api.services.meeting_ai import StructuredMeetingResult, analyze_transcript, transcribe_and_analyze_audio
from apps.api.services.telegram_presenter import format_meeting_result
from apps.worker.celery_app import celery_app


def _telegram_api(method: str) -> str:
    return f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/{method}"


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


async def _edit_message(chat_id: int, message_id: int, text: str) -> None:
    async with httpx.AsyncClient(timeout=30) as client:
        await client.post(
            _telegram_api("editMessageText"),
            json={
                "chat_id": chat_id,
                "message_id": message_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
        )


async def _download_telegram_file(file_id: str) -> tuple[bytes, str | None]:
    async with httpx.AsyncClient(timeout=60) as client:
        metadata_response = await client.get(_telegram_api("getFile"), params={"file_id": file_id})
        metadata_response.raise_for_status()
        result = metadata_response.json()["result"]
        file_path = result["file_path"]
        download_response = await client.get(
            f"https://api.telegram.org/file/bot{settings.TELEGRAM_BOT_TOKEN}/{file_path}",
            timeout=120,
        )
        download_response.raise_for_status()
        return download_response.content, file_path


async def _load_context(meeting_id: str) -> tuple[Meeting, ProcessingJob]:
    async with AsyncSessionLocal() as db:
        meeting = (
            await db.execute(select(Meeting).where(Meeting.id == UUID(meeting_id)))
        ).scalar_one()
        job = (
            await db.execute(
                select(ProcessingJob)
                .where(ProcessingJob.meeting_id == meeting.id)
                .order_by(ProcessingJob.created_at.desc())
            )
        ).scalars().first()
        if job is None:
            job = ProcessingJob(meeting_id=meeting.id, status="queued", progress=0)
            db.add(job)
            await db.commit()
            await db.refresh(job)
        return meeting, job


async def _update_job(meeting_id: str, status: str, progress: int, status_message: str) -> None:
    async with AsyncSessionLocal() as db:
        meeting = (await db.execute(select(Meeting).where(Meeting.id == UUID(meeting_id)))).scalar_one()
        job = (
            await db.execute(
                select(ProcessingJob)
                .where(ProcessingJob.meeting_id == meeting.id)
                .order_by(ProcessingJob.created_at.desc())
            )
        ).scalars().first()
        if job is None:
            job = ProcessingJob(meeting_id=meeting.id)
            db.add(job)
        meeting.status = status
        job.status = status
        job.progress = progress
        job.status_message = status_message
        await db.commit()

        if meeting.telegram_chat_id and meeting.telegram_result_message_id:
            await _edit_message(
                meeting.telegram_chat_id,
                meeting.telegram_result_message_id,
                f"{status_message}\nJarayon: {progress}%",
            )


async def _persist_result(meeting_id: str, result: StructuredMeetingResult) -> Meeting:
    async with AsyncSessionLocal() as db:
        meeting = (await db.execute(select(Meeting).where(Meeting.id == UUID(meeting_id)))).scalar_one()
        meeting.title = result.title or "Meeting Notes"
        meeting.summary = result.summary
        meeting.full_transcript = result.transcript
        meeting.meeting_date = result.meeting_date or datetime.now(timezone.utc)
        meeting.language = result.language or meeting.language
        meeting.team_name = result.team_name or meeting.team_name
        meeting.project_name = result.project_name or meeting.project_name
        meeting.client_name = result.client_name or meeting.client_name
        meeting.participants_json = result.participants
        meeting.structured_json = {
            "decisions": result.decisions,
            "topics": result.topics,
            "action_items": result.action_items,
        }
        meeting.status = "completed"

        await db.execute(ActionItem.__table__.delete().where(ActionItem.meeting_id == meeting.id))
        await db.execute(Decision.__table__.delete().where(Decision.meeting_id == meeting.id))
        await db.execute(Topic.__table__.delete().where(Topic.meeting_id == meeting.id))

        for decision in result.decisions:
            db.add(Decision(meeting_id=meeting.id, text=decision))
        for index, topic in enumerate(result.topics):
            db.add(Topic(meeting_id=meeting.id, text=topic, position=index))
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

        job = (
            await db.execute(
                select(ProcessingJob)
                .where(ProcessingJob.meeting_id == meeting.id)
                .order_by(ProcessingJob.created_at.desc())
            )
        ).scalars().first()
        if job is None:
            job = ProcessingJob(meeting_id=meeting.id)
            db.add(job)
        job.status = "completed"
        job.progress = 100
        job.status_message = "Majlis qaydlari tayyor"

        await db.commit()
        await db.refresh(meeting)
        return meeting


async def _mark_failed(meeting_id: str, error_message: str) -> None:
    async with AsyncSessionLocal() as db:
        meeting = (await db.execute(select(Meeting).where(Meeting.id == UUID(meeting_id)))).scalar_one()
        job = (
            await db.execute(
                select(ProcessingJob)
                .where(ProcessingJob.meeting_id == meeting.id)
                .order_by(ProcessingJob.created_at.desc())
            )
        ).scalars().first()
        if job is None:
            job = ProcessingJob(meeting_id=meeting.id)
            db.add(job)
        meeting.status = "failed"
        job.status = "failed"
        job.error_message = error_message
        job.status_message = "Qayta ishlashda xato bo'ldi"
        await db.commit()
        if meeting.telegram_chat_id and meeting.telegram_result_message_id:
            await _edit_message(
                meeting.telegram_chat_id,
                meeting.telegram_result_message_id,
                "Qayta ishlashda xato bo'ldi.\nAI servisi band bo'lishi mumkin. Iltimos, birozdan keyin qayta yuboring.",
            )


async def _send_final_message(meeting: Meeting, result: StructuredMeetingResult) -> None:
    if not meeting.telegram_chat_id or not meeting.telegram_result_message_id:
        return
    dashboard_url = f"{settings.DASHBOARD_BASE_URL.rstrip('/')}/meetings/{meeting.id}"
    await _edit_message(
        meeting.telegram_chat_id,
        meeting.telegram_result_message_id,
        format_meeting_result(result, meeting_url=dashboard_url),
    )


async def _process_meeting_async(meeting_id: str, payload: dict) -> dict:
    try:
        await _load_context(meeting_id)
        await _update_job(meeting_id, "processing", 20, "Majlis qabul qilindi. Manba tayyorlanmoqda.")
        if payload.get("transcript_text"):
            result = analyze_transcript(payload["transcript_text"])
        else:
            file_id = payload.get("telegram_file_id")
            if not file_id:
                raise RuntimeError("Missing Telegram file id.")
            audio_bytes, file_path = await _download_telegram_file(file_id)
            await _update_job(meeting_id, "processing", 55, "Audio yuklandi. Transkript va tahlil qilinmoqda.")
            mime_type = payload.get("mime_type") or "audio/mpeg"
            result = transcribe_and_analyze_audio(audio_bytes, mime_type)
            if file_path:
                result.meeting_date = datetime.now(timezone.utc)

        await _update_job(meeting_id, "processing", 85, "Qaydlar va vazifalar tartiblanmoqda.")
        persisted_meeting = await _persist_result(meeting_id, result)
        await _send_final_message(persisted_meeting, result)
        return {"meeting_id": meeting_id, "status": "completed"}
    except Exception as exc:
        await _mark_failed(meeting_id, str(exc))
        raise


@celery_app.task(name="apps.worker.tasks.process_meeting.process_meeting_task")
def process_meeting_task(meeting_id: str, payload: dict):
    return asyncio.run(_process_meeting_async(meeting_id, payload))
