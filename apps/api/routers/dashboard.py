from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.db.session import get_db
from apps.api.services.dashboard import fetch_action_items, fetch_home_metrics, fetch_meeting_detail, fetch_meetings

templates = Jinja2Templates(directory="apps/api/templates")
router = APIRouter(include_in_schema=False)


@router.get("/", response_class=HTMLResponse)
async def home_page(request: Request, db: AsyncSession = Depends(get_db)):
    metrics = await fetch_home_metrics(db)
    return templates.TemplateResponse(request=request, name="home.html", context={"metrics": metrics})


@router.get("/meetings", response_class=HTMLResponse)
async def meetings_page(
    request: Request,
    q: str | None = Query(default=None),
    from_date: datetime | None = Query(default=None),
    to_date: datetime | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    meetings = await fetch_meetings(db, query=q, from_date=from_date, to_date=to_date)
    return templates.TemplateResponse(
        request=request,
        name="meetings.html",
        context={"meetings": meetings, "filters": {"q": q or "", "from_date": from_date, "to_date": to_date}},
    )


@router.get("/meetings/{meeting_id}", response_class=HTMLResponse)
async def meeting_detail_page(request: Request, meeting_id: str, db: AsyncSession = Depends(get_db)):
    meeting = await fetch_meeting_detail(db, meeting_id)
    if meeting is None:
        raise HTTPException(status_code=404, detail="Meeting not found")
    return templates.TemplateResponse(request=request, name="meeting_detail.html", context={"meeting": meeting})


@router.get("/action-items", response_class=HTMLResponse)
async def action_items_page(
    request: Request,
    owner: str | None = Query(default=None),
    status: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    items = await fetch_action_items(db, owner=owner, status=status)
    return templates.TemplateResponse(
        request=request,
        name="action_items.html",
        context={"items": items, "filters": {"owner": owner or "", "status": status or ""}},
    )
