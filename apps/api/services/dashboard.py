from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import String, case, cast, distinct, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from apps.api.db.models.action_item import ActionItem
from apps.api.db.models.decision import Decision
from apps.api.db.models.meeting import Meeting
from apps.api.db.models.topic import Topic


def _search_clause(query: str):
    wildcard = f"%{query.strip().lower()}%"
    decision_search = aliased(Decision)
    topic_search = aliased(Topic)
    action_search = aliased(ActionItem)
    return or_(
        func.lower(func.coalesce(Meeting.title, "")).like(wildcard),
        func.lower(func.coalesce(Meeting.summary, "")).like(wildcard),
        func.lower(func.coalesce(Meeting.full_transcript, "")).like(wildcard),
        func.lower(func.coalesce(Meeting.original_filename, "")).like(wildcard),
        func.lower(func.coalesce(Meeting.language, "")).like(wildcard),
        func.lower(func.coalesce(Meeting.status, "")).like(wildcard),
        func.lower(func.coalesce(Meeting.team_name, "")).like(wildcard),
        func.lower(func.coalesce(Meeting.project_name, "")).like(wildcard),
        func.lower(func.coalesce(Meeting.client_name, "")).like(wildcard),
        func.lower(func.coalesce(cast(Meeting.participants_json, String), "")).like(wildcard),
        func.lower(func.coalesce(cast(Meeting.structured_json, String), "")).like(wildcard),
        exists(
            select(1).where(
                decision_search.meeting_id == Meeting.id,
                func.lower(func.coalesce(decision_search.text, "")).like(wildcard),
            )
        ),
        exists(
            select(1).where(
                topic_search.meeting_id == Meeting.id,
                func.lower(func.coalesce(topic_search.text, "")).like(wildcard),
            )
        ),
        exists(
            select(1).where(
                action_search.meeting_id == Meeting.id,
                or_(
                    func.lower(func.coalesce(action_search.description, "")).like(wildcard),
                    func.lower(func.coalesce(action_search.owner_name, "")).like(wildcard),
                    func.lower(func.coalesce(action_search.notes, "")).like(wildcard),
                    func.lower(func.coalesce(action_search.status, "")).like(wildcard),
                    func.lower(func.coalesce(action_search.priority, "")).like(wildcard),
                ),
            )
        ),
    )


async def fetch_meetings(
    db: AsyncSession,
    query: str | None = None,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
) -> list[dict]:
    stmt = (
        select(
            Meeting,
            func.count(distinct(ActionItem.id)).label("action_items_count"),
            func.count(
                distinct(case((ActionItem.status.in_(["open", "in_progress", "blocked"]), ActionItem.id), else_=None))
            ).label(
                "open_action_items_count"
            ),
            func.count(distinct(Decision.id)).label("decisions_count"),
        )
        .outerjoin(ActionItem, ActionItem.meeting_id == Meeting.id)
        .outerjoin(Decision, Decision.meeting_id == Meeting.id)
        .group_by(Meeting.id)
        .order_by(Meeting.created_at.desc())
    )
    if query and query.strip():
        stmt = stmt.where(_search_clause(query))
    meeting_time = func.coalesce(Meeting.meeting_date, Meeting.created_at)
    if from_date:
        stmt = stmt.where(meeting_time >= from_date)
    if to_date:
        stmt = stmt.where(meeting_time <= to_date)

    rows = (await db.execute(stmt)).all()
    items = []
    for row in rows:
        meeting = row[0]
        items.append(
            {
                "id": meeting.id,
                "title": meeting.title or "Untitled meeting",
                "summary": meeting.summary,
                "status": meeting.status,
                "meeting_date": meeting.meeting_date or meeting.created_at,
                "team_name": meeting.team_name,
                "project_name": meeting.project_name,
                "client_name": meeting.client_name,
                "action_items_count": int(row.action_items_count or 0),
                "open_action_items_count": int(row.open_action_items_count or 0),
                "decisions_count": int(row.decisions_count or 0),
            }
        )
    return items


async def fetch_meeting_detail(db: AsyncSession, meeting_id: str) -> Meeting | None:
    stmt = (
        select(Meeting)
        .where(Meeting.id == UUID(meeting_id))
        .options(
            selectinload(Meeting.decisions),
            selectinload(Meeting.topics),
            selectinload(Meeting.action_items),
            selectinload(Meeting.processing_jobs),
        )
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def fetch_action_items(db: AsyncSession, owner: str | None = None, status: str | None = None) -> list[dict]:
    stmt = select(ActionItem, Meeting.title, Meeting.meeting_date).join(Meeting, Meeting.id == ActionItem.meeting_id)
    if owner:
        stmt = stmt.where(func.lower(func.coalesce(ActionItem.owner_name, "")) == owner.lower())
    if status:
        stmt = stmt.where(ActionItem.status == status)
    stmt = stmt.order_by(ActionItem.created_at.desc())
    rows = (await db.execute(stmt)).all()
    return [
        {
            "id": action_item.id,
            "meeting_id": action_item.meeting_id,
            "meeting_title": meeting_title or "Untitled meeting",
            "meeting_date": meeting_date,
            "description": action_item.description,
            "owner_name": action_item.owner_name,
            "status": action_item.status,
            "priority": action_item.priority,
            "due_date": action_item.due_date,
            "notes": action_item.notes,
        }
        for action_item, meeting_title, meeting_date in rows
    ]


async def fetch_home_metrics(db: AsyncSession) -> dict:
    total_meetings = await db.scalar(select(func.count(Meeting.id)))
    open_items = await db.scalar(
        select(func.count(ActionItem.id)).where(ActionItem.status.in_(["open", "in_progress", "blocked"]))
    )
    recent_meetings = await fetch_meetings(db)
    recent_actions = await fetch_action_items(db)
    owner_focus_rows = (
        await db.execute(
            select(ActionItem.owner_name, func.count(ActionItem.id))
            .where(ActionItem.status.in_(["open", "in_progress", "blocked"]))
            .group_by(ActionItem.owner_name)
            .order_by(func.count(ActionItem.id).desc())
        )
    ).all()
    stale_cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    stale_items = await db.scalar(
        select(func.count(ActionItem.id)).where(
            ActionItem.status.in_(["open", "in_progress", "blocked"]),
            ActionItem.created_at <= stale_cutoff,
        )
    )
    return {
        "total_meetings": int(total_meetings or 0),
        "open_items": int(open_items or 0),
        "stale_items": int(stale_items or 0),
        "recent_meetings": recent_meetings[:5],
        "recent_actions": recent_actions[:8],
        "owner_focus": [
            {"owner_name": owner or "Unassigned", "count": count}
            for owner, count in owner_focus_rows[:6]
        ],
    }
