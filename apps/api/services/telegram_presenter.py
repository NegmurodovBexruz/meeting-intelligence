from apps.api.services.meeting_ai import StructuredMeetingResult


def _looks_uzbek(text: str) -> bool:
    lowered = text.lower()
    markers = (
        "uchrashuv",
        "yig'ilish",
        "yigilish",
        "muhokama",
        "vazifa",
        "qaror",
        "bugun",
        "kerak",
        "bo'yicha",
        "bo'yicha",
        "haqida",
    )
    return any(marker in lowered for marker in markers)


def _labels_for(result: StructuredMeetingResult) -> dict[str, str]:
    language = (result.language or "").lower()
    text_sample = " ".join([result.title or "", result.summary or "", result.transcript or ""])
    if language.startswith("uz") or _looks_uzbek(text_sample):
        return {
            "ready": "Uchrashuv qaydlari tayyor",
            "summary": "Qisqa mazmun",
            "decisions": "Asosiy qarorlar",
            "actions": "Vazifalar",
            "topics": "Mavzular",
            "unassigned": "Biriktirilmagan",
            "dashboard": "Dashboardda ochish",
        }
    return {
        "ready": "Meeting Notes Ready",
        "summary": "Summary",
        "decisions": "Key Decisions",
        "actions": "Action Items",
        "topics": "Topics",
        "unassigned": "Unassigned",
        "dashboard": "Open in dashboard",
    }


def format_meeting_result(result: StructuredMeetingResult, meeting_url: str | None = None) -> str:
    labels = _labels_for(result)
    lines = [
        f"<b>{labels['ready']}</b>",
        "",
        f"<b>{labels['summary']}</b>\n{result.summary}",
        "",
        f"<b>{labels['decisions']}</b>",
    ]
    for item in result.decisions[:5]:
        lines.append(f"- {item}")

    lines.extend(["", f"<b>{labels['actions']}</b>"])
    for item in result.action_items[:8]:
        owner = item.get("assignee") or item.get("owner_name") or labels["unassigned"]
        task = item.get("task") or item.get("description") or ""
        deadline = item.get("deadline")
        if deadline and str(deadline).strip().lower() not in {"noma'lum", "nomalum", "unknown", "none", "null"}:
            task = f"{task} (muddat: {deadline})"
        lines.append(f"- {task} <i>({owner})</i>")

    lines.extend(["", f"<b>{labels['topics']}</b>"])
    for topic in result.topics[:6]:
        lines.append(f"- {topic}")

    if meeting_url:
        lines.extend(["", f'<a href="{meeting_url}">{labels["dashboard"]}</a>'])

    return "\n".join(lines[:80])[:3500]
