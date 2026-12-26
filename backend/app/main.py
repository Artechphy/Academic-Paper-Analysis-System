from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import logging
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v2.router import router
from app.config import settings
from app.db.mongo_store import MongoDocumentStore
from app.db.seed import seed_s0_demo_users
from app.db.session import SessionLocal, engine, get_db
from app.modules.format_check import jobs as format_check_jobs
from app.modules.format_check.service import recover as recover_format_checks
from app.modules.workspaces.analysis import recover_analyses
from app.modules.workspaces.events import WorkspaceEventBroker, set_fallback_broker

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    store = MongoDocumentStore(settings.mongo_url, settings.mongo_db) if settings.mongo_enabled else None
    app.state.document_store = store
    if store is not None:
        try:
            store.ensure_indexes()
        except PyMongoError:
            logger.warning("MongoDB unavailable during startup. Workspace document writes will retry index initialization.")
    if settings.demo_accounts_enabled:
        try:
            with SessionLocal.begin() as db:
                if inspect(db.connection()).has_table("users"):
                    seed_s0_demo_users(db)
        except SQLAlchemyError:
            logger.warning("S0 demo account initialization could not connect to the database")
    bind = SessionLocal.kw.get("bind")
    pg_dsn = (
        bind.url.set(drivername="postgresql").render_as_string(hide_password=False)
        if bind is not None and bind.dialect.name == "postgresql"
        else None
    )
    event_broker = WorkspaceEventBroker(
        pg_dsn,
        buffer_size=settings.sse_buffer_size,
        subscriber_queue_size=settings.sse_subscriber_queue_size,
        heartbeat_seconds=settings.sse_heartbeat_seconds,
    )
    app.state.workspace_events = event_broker
    set_fallback_broker(event_broker if pg_dsn is None else None)
    event_broker.start()
    if pg_dsn is not None:
        event_broker.wait_ready(timeout=2.0)
    try:
        with (ThreadPoolExecutor(max_workers=2, thread_name_prefix="paper-analysis") as executor,
              ThreadPoolExecutor(max_workers=3, thread_name_prefix="format-check") as format_checks):
            app.state.analysis_executor = executor
            app.state.format_check_executor = format_checks
            format_check_jobs.prune()
            try:
                recover_format_checks(SessionLocal)
            except SQLAlchemyError:
                logger.warning("Format check recovery could not access the database", exc_info=True)
            try:
                recover_analyses(SessionLocal, executor, store)
            except SQLAlchemyError:
                logger.warning("S0 analysis recovery could not access the database", exc_info=True)
            yield
    finally:
        try:
            set_fallback_broker(None)
            event_broker.close()
        finally:
            try:
                if store is not None:
                    store.close()
            finally:
                engine.dispose()


app = FastAPI(title="校园论文分析与协作平台", lifespan=lifespan)


app.include_router(router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Accept-Ranges", "Content-Range", "Content-Length", "Content-Disposition"],
)


@app.get("/api/v1/health")
def health(request: Request, db: Annotated[Session, Depends(get_db)]):
    store = getattr(request.app.state, "document_store", None)
    mongodb = "disabled" if not settings.mongo_enabled else "unavailable"
    if store is not None:
        try:
            store.ping()
            mongodb = "connected"
        except PyMongoError:
            mongodb = "unavailable"
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable", "database": "unreachable", "mongodb": mongodb},
        )
    return {"status": "ok", "database": "connected", "mongodb": mongodb}
