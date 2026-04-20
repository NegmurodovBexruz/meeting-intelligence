import json
import re
import time
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from typing_extensions import TypedDict

from google import genai
from google.genai import types

from apps.api.core.config import settings


@dataclass
class StructuredMeetingResult:
    title: str
    summary: str
    transcript: str
    decisions: list[str]
    action_items: list[dict[str, Any]]
    topics: list[str]
    participants: list[str]
    meeting_date: datetime | None = None
    language: str | None = None
    team_name: str | None = None
    project_name: str | None = None
    client_name: str | None = None


class MeetingAnalysisSchema(TypedDict):
    title: str
    summary: str
    transcript: str
    decisions: list[str]
    action_items: list[dict[str, str | None]]
    topics: list[str]
    participants: list[str]
    language: str | None
    team_name: str | None
    project_name: str | None
    client_name: str | None


class MeetingAIError(RuntimeError):
    pass


def _build_client() -> genai.Client | None:
    if not settings.GEMINI_API_KEY or settings.GEMINI_API_KEY.startswith("your_"):
        return None
    return genai.Client(api_key=settings.GEMINI_API_KEY)


def _clean_lines(text: str) -> list[str]:
    return [line.strip(" -\t") for line in text.splitlines() if line.strip()]


def _guess_title(transcript: str) -> str:
    first_line = _clean_lines(transcript)[0] if _clean_lines(transcript) else "Majlis qaydlari"
    return first_line.strip(" \"'")[:72]


def _extract_decisions(lines: list[str]) -> list[str]:
    keywords = ("decide", "decision", "agreed", "approved", "will use", "choose", "selected")
    results = [line for line in lines if any(word in line.lower() for word in keywords)]
    return results[:6]


def _extract_topics(lines: list[str]) -> list[str]:
    topics: list[str] = []
    for line in lines:
        lowered = line.lower()
        if ":" in line and len(line) < 90:
            topics.append(line)
        elif any(word in lowered for word in ("topic", "agenda", "discuss", "review", "timeline", "budget", "risk")):
            topics.append(line[:90])
    return list(dict.fromkeys(topics))[:8]


def _extract_action_items(lines: list[str]) -> list[dict[str, Any]]:
    patterns = [
        re.compile(r"(?P<owner>[A-Z][a-z]+)\s+(?:will|needs to|should)\s+(?P<task>.+)", re.IGNORECASE),
        re.compile(r"action item[:\-]?\s*(?P<task>.+)", re.IGNORECASE),
        re.compile(r"follow up[:\-]?\s*(?P<task>.+)", re.IGNORECASE),
    ]
    items: list[dict[str, Any]] = []
    for line in lines:
        for pattern in patterns:
            match = pattern.search(line)
            if not match:
                continue
            task = (match.groupdict().get("task") or line).strip()
            owner = match.groupdict().get("owner")
            items.append(
                {
                    "description": task[:240],
                    "owner_name": owner.title() if owner else None,
                    "status": "open",
                    "priority": "medium",
                    "notes": None,
                }
            )
            break
    return items[:10]


def _extract_participants(transcript: str) -> list[str]:
    candidates = re.findall(r"\b[A-Z][a-z]{2,}\b", transcript)
    common = {"Meeting", "Today", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"}
    names: list[str] = []
    for candidate in candidates:
        if candidate in common:
            continue
        if candidate not in names:
            names.append(candidate)
    return names[:8]


def heuristic_analysis(transcript: str, instruction: str | None = None) -> StructuredMeetingResult:
    lines = _clean_lines(transcript)
    title = _guess_title(transcript)
    summary_sentences = lines[:4]
    if instruction and "short" in instruction.lower():
        summary_sentences = summary_sentences[:2]
    summary = " ".join(summary_sentences).strip(" \"'")[:700] or "Transkript qayta ishlash uchun tayyor."
    decisions = _extract_decisions(lines)
    topics = _extract_topics(lines)
    action_items = _extract_action_items(lines)
    participants = _extract_participants(transcript)
    if not action_items and lines:
        action_items = [
            {
                "description": "Transkriptni ko'rib chiqib, keyingi vazifalarni aniqlash kerak.",
                "owner_name": participants[0] if participants else None,
                "status": "open",
                "priority": "medium",
                "notes": "AI ishlamagani uchun vaqtinchalik vazifa yaratildi.",
            }
        ]
    return StructuredMeetingResult(
        title=title,
        summary=summary,
        transcript=transcript,
        decisions=decisions,
        action_items=action_items,
        topics=topics,
        participants=participants,
    )


def _parse_json_response(text: str | None) -> dict[str, Any]:
    if not text or not text.strip():
        raise MeetingAIError("AI bo'sh javob qaytardi.")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise MeetingAIError(f"AI JSON formatida javob qaytarmadi: {exc}") from exc
    if not isinstance(payload, dict):
        raise MeetingAIError("AI JSON obyekti qaytarmadi.")
    return payload


def _candidate_models(primary_model: str) -> list[str]:
    models = [
        primary_model,
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash",
        "gemini-2.0-flash-lite",
    ]
    unique: list[str] = []
    for model in models:
        normalized = model.removeprefix("models/")
        if normalized and normalized not in unique:
            unique.append(normalized)
    return unique


def _generate_with_retry(client: genai.Client, *, model: str, contents: Any, config: types.GenerateContentConfig):
    last_error: Exception | None = None
    for candidate in _candidate_models(model):
        for attempt in range(3):
            try:
                return client.models.generate_content(model=candidate, contents=contents, config=config)
            except Exception as exc:
                last_error = exc
                message = str(exc).lower()
                is_transient = any(
                    token in message
                    for token in ("503", "unavailable", "overloaded", "high demand", "deadline", "timeout")
                )
                if not is_transient:
                    raise MeetingAIError(f"AI servisi javob qaytara olmadi: {exc}") from exc
                if attempt < 2:
                    time.sleep(2 * (attempt + 1))
        time.sleep(1)
    raise MeetingAIError(f"AI servisi vaqtincha ishlamadi: {last_error}") from last_error


def _result_from_payload(payload: dict[str, Any], fallback_transcript: str, fallback_title: str) -> StructuredMeetingResult:
    summary = payload.get("summary") or ""
    title = payload.get("title") or fallback_title
    transcript = payload.get("transcript") or payload.get("transcription") or payload.get("transcript_text") or fallback_transcript
    return StructuredMeetingResult(
        title=str(title).strip(" \"'")[:120],
        summary=str(summary).strip(" \"'"),
        transcript=str(transcript).strip(" \"'"),
        decisions=payload.get("decisions") or [],
        action_items=payload.get("action_items") or [],
        topics=payload.get("topics") or [],
        participants=payload.get("participants") or [],
        language=payload.get("language"),
        team_name=payload.get("team_name"),
        project_name=payload.get("project_name"),
        client_name=payload.get("client_name"),
    )


def _ai_prompt(instruction: str | None = None) -> str:
    base = (
        "Siz professional biznes assistentisiz. Sizga majlis audiosi yoki majlis transkripti beriladi. "
        "Audio berilsa, avval uni transkriptsiya qiling va to'liq matnni transcript maydoniga yozing. "
        "Manba tili qaysi bo'lsa, title, summary, decisions, topics va action_items ham o'sha tilda bo'lsin. "
        "O'zbekcha majlis bo'lsa, javobni tabiiy lotin yozuvidagi o'zbek tilida qaytaring. Inglizchaga tarjima qilmang. "
        "Faqat foydalanuvchi aniq so'rasa boshqa tilga o'ting. "
        "Majlisni quyidagi JSON formatida tahlil qiling: "
        "{"
        "\"title\":\"Majlisning mazmunini ochib beruvchi qisqa nom\","
        "\"summary\":\"Majlisda gaplashilgan asosiy nuqtalar haqida 3-5 ta gapdan iborat xulosa\","
        "\"participants\":[\"Ism\"],"
        "\"decisions\":[\"Qaror\"],"
        "\"topics\":[\"Mavzu tegi\"],"
        "\"action_items\":[{\"task\":\"Vazifa nomi va deadline; vaqt topilmasa Noma'lum deb yozing\","
        "\"assignee\":\"Mas'ul shaxs yoki Unassigned\","
        "\"priority\":\"Low, Medium yoki High\","
        "\"deadline\":\"Deadline yoki Noma'lum\"}],"
        "\"transcript\":\"To'liq transkript\","
        "\"language\":\"uz/en/ru kabi til kodi\""
        "}. "
        "Qoidalar: faqat berilgan transkriptdagi ma'lumotdan foydalaning. "
        "Agar ma'lumot bo'lmasa, bo'sh qoldiring yoki Noma'lum deb yozing. "
        "Javobni faqat JSON formatida qaytaring."
    )
    if instruction:
        base += f" Apply this user adjustment request: {instruction!r}."
    return base


def analyze_transcript(transcript: str, instruction: str | None = None) -> StructuredMeetingResult:
    client = _build_client()
    if client is None:
        return heuristic_analysis(transcript, instruction)

    response = _generate_with_retry(
        client,
        model=settings.GEMINI_MODEL,
        contents=transcript,
        config=types.GenerateContentConfig(
            temperature=0.2,
            response_mime_type="application/json",
            system_instruction=_ai_prompt(instruction),
        ),
    )
    payload = _parse_json_response(response.text)
    return _result_from_payload(payload, transcript, _guess_title(transcript))


def transcribe_and_analyze_audio(audio_bytes: bytes, mime_type: str, instruction: str | None = None) -> StructuredMeetingResult:
    client = _build_client()
    if client is None:
        raise MeetingAIError("Audio transkriptsiya uchun GEMINI_API_KEY kerak.")

    contents: list[Any] = []
    if len(audio_bytes) <= 18 * 1024 * 1024:
        contents.append(types.Part.from_bytes(data=audio_bytes, mime_type=mime_type))
    else:
        with tempfile.NamedTemporaryFile(suffix=".audio", delete=True) as temp_file:
            temp_file.write(audio_bytes)
            temp_file.flush()
            uploaded = client.files.upload(file=temp_file.name)
            contents.append(uploaded)

    response = _generate_with_retry(
        client,
        model=settings.GEMINI_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            temperature=0.2,
            response_mime_type="application/json",
            system_instruction=_ai_prompt(instruction),
        ),
    )
    payload = _parse_json_response(response.text)
    result = _result_from_payload(payload, "", "Majlis audiosi")
    result.meeting_date = datetime.now(timezone.utc)
    if not result.transcript:
        raise MeetingAIError("AI audio transkriptini qaytarmadi.")
    return result
