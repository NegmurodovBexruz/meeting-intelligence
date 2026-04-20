from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from apps.api.core.config import settings
from apps.api.db.base import Base
from apps.api.db.models import action_item, decision, meeting, processing_job, topic  # noqa: F401
from apps.api.db.session import engine

from apps.api.routers.dashboard import router as dashboard_router
from apps.api.routers.health import router as health_router
from apps.api.routers.bot import router as bot_router
from apps.api.routers.meetings import router as meetings_router
from apps.api.routers.action_items import router as action_items_router

app = FastAPI(title=settings.APP_NAME, debug=settings.APP_DEBUG)


@app.on_event("startup")
async def on_startup():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


app.mount("/static", StaticFiles(directory="apps/api/static"), name="static")
app.include_router(dashboard_router)
app.include_router(health_router, prefix=settings.API_V1_PREFIX)
app.include_router(bot_router, prefix=settings.API_V1_PREFIX)
app.include_router(meetings_router, prefix=settings.API_V1_PREFIX)
app.include_router(action_items_router, prefix=settings.API_V1_PREFIX)
