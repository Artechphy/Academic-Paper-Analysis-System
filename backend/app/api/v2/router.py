"""S0 platform routes."""

from fastapi import APIRouter

from app.modules.auth.accounts import router as accounts_router
from app.modules.auth.router import router as auth_router
from app.modules.issues.router import router as issues_router
from app.modules.tasks.materials import router as materials_router
from app.modules.tasks.router import router as tasks_router
from app.modules.workspaces.router import router as workspaces_router

router = APIRouter(prefix="/api/v2")
router.include_router(auth_router)
router.include_router(accounts_router)
router.include_router(tasks_router)
router.include_router(workspaces_router)
router.include_router(materials_router)
router.include_router(issues_router)
