import httpx
from aiogram import F, Router
from aiogram.types import Message

from apps.api.core.config import settings

router = Router()


def _api_url(path: str) -> str:
    return f"{settings.BOT_API_BASE_URL.rstrip('/')}{path}"


async def _lookup_meeting(chat_id: int, message_id: int) -> str | None:
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            _api_url("/api/v1/bot/meetings/by-message"),
            params={"chat_id": chat_id, "message_id": message_id},
            headers={"x-internal-api-key": settings.INTERNAL_API_KEY},
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()["meeting_id"]


async def _refine_meeting(meeting_id: str, instruction: str) -> None:
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            _api_url(f"/api/v1/meetings/{meeting_id}/refine"),
            json={"instruction": instruction},
        )
        response.raise_for_status()


async def _create_transcript_meeting(payload: dict) -> None:
    async with httpx.AsyncClient(timeout=45) as client:
        response = await client.post(
            _api_url("/api/v1/bot/meetings"),
            json=payload,
            headers={"x-internal-api-key": settings.INTERNAL_API_KEY},
        )
        response.raise_for_status()


@router.message(F.text)
async def handle_transcript_or_refine(message: Message):
    text = (message.text or "").strip()
    if not text:
        return

    if message.reply_to_message:
        meeting_id = await _lookup_meeting(message.chat.id, message.reply_to_message.message_id)
        if meeting_id:
            status_msg = await message.answer("Updating the meeting notes with your instruction.")
            try:
                await _refine_meeting(meeting_id, text)
                await status_msg.edit_text(
                    "The meeting notes were updated.\n"
                    f"Open the dashboard: {settings.DASHBOARD_BASE_URL.rstrip('/')}/meetings/{meeting_id}"
                )
            except httpx.HTTPError:
                await status_msg.edit_text("I could not refine that meeting right now.")
            return

    if len(text) < 50:
        return

    status_msg = await message.answer(
        "Transcript received.\n"
        "Extracting the summary, decisions, topics, and action items."
    )

    payload = {
        "telegram_chat_id": message.chat.id,
        "telegram_message_id": status_msg.message_id,
        "transcript_text": text,
        "source_type": "transcript_text",
    }

    try:
        await _create_transcript_meeting(payload)
    except httpx.HTTPError:
        await status_msg.edit_text("The backend could not process this transcript right now.")
