from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import logging
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.router import router
from app.api.v2.router import router as platform_router
from app.config import settings
from app.db.seed import seed_s0_demo_users
from app.db.session import SessionLocal, engine, get_db
from app.modules.workspaces.analysis import recover_analyses

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.demo_accounts_enabled:
        try:
            with SessionLocal.begin() as db:
                if inspect(db.connection()).has_table("users"):
                    seed_s0_demo_users(db)
        except SQLAlchemyError:
            logger.warning("S0 demo account initialization could not connect to the database")
    try:
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="paper-analysis") as executor:
            app.state.analysis_executor = executor
            try:
                recover_analyses(SessionLocal, executor)
            except SQLAlchemyError:
                logger.warning("S0 analysis recovery could not access the database", exc_info=True)
            yield
    finally:
        engine.dispose()


app = FastAPI(title="论文格式合规性分析系统", lifespan=lifespan)
app.include_router(router)
app.include_router(platform_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/health")
def health(db: Annotated[Session, Depends(get_db)]):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable", "database": "unreachable"},
        )
    return {"status": "ok", "database": "connected"}
