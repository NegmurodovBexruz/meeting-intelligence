import httpx
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

from apps.api.core.config import settings

router = Router()


def _api_url(path: str) -> str:
    return f"{settings.BOT_API_BASE_URL.rstrip('/')}{path}"


async def _post_meeting(payload: dict) -> dict:
    async with httpx.AsyncClient(timeout=45) as client:
        response = await client.post(
            _api_url("/api/v1/bot/meetings"),
            json=payload,
            headers={"x-internal-api-key": settings.INTERNAL_API_KEY},
        )
        response.raise_for_status()
        return response.json()


@router.message(Command("start"))
async def start_command(message: Message):
    await message.answer(
        "Send a voice note, meeting audio file, or paste a transcript.\n"
        "Reply to a processed meeting with instructions like 'make it shorter' or 'focus on action items only'."
    )


@router.message(Command("help"))
async def help_command(message: Message):
    await message.answer(
        "Supported flows:\n"
        "- Voice or audio uploads\n"
        "- Long text transcripts\n"
        "- Reply-based refinements\n"
        "- Dashboard sync for every processed meeting"
    )


@router.message(F.voice | F.audio | F.document)
async def handle_audio(message: Message):
    tg_file_id = None
    tg_file_unique_id = None
    mime_type = None
    original_filename = None
    source_type = None

    if message.voice:
        tg_file_id = message.voice.file_id
        tg_file_unique_id = message.voice.file_unique_id
        mime_type = "audio/ogg"
        source_type = "telegram_voice"
    elif message.audio:
        tg_file_id = message.audio.file_id
        tg_file_unique_id = message.audio.file_unique_id
        mime_type = message.audio.mime_type
        original_filename = message.audio.file_name
        source_type = "telegram_audio"
    elif message.document and message.document.mime_type and message.document.mime_type.startswith("audio/"):
        tg_file_id = message.document.file_id
        tg_file_unique_id = message.document.file_unique_id
        mime_type = message.document.mime_type
        original_filename = message.document.file_name
        source_type = "telegram_audio"
    else:
        await message.answer("Please send a voice note, an audio file, or a text transcript.")
        return

    status_msg = await message.answer(
        "Recording received.\n"
        "Queueing the meeting now and preparing transcription."
    )

    payload = {
        "telegram_chat_id": message.chat.id,
        "telegram_message_id": status_msg.message_id,
        "telegram_file_id": tg_file_id,
        "telegram_file_unique_id": tg_file_unique_id,
        "mime_type": mime_type,
        "original_filename": original_filename,
        "source_type": source_type,
    }

    try:
        await _post_meeting(payload)
    except httpx.HTTPError:
        await status_msg.edit_text(
            "The backend could not accept this meeting right now.\n"
            "Please try again in a moment."
        )
