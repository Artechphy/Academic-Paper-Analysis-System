"""S0 platform routes."""

from fastapi import APIRouter

from app.modules.auth.accounts import router as accounts_router
from app.modules.auth.router import router as auth_router
from app.modules.format_check.router import router as format_check_router
from app.modules.issues.imports import router as comment_imports_router
from app.modules.issues.router import router as issues_router
from app.modules.packages.router import router as packages_router
from app.modules.reviews.blind_router import router as blind_reviews_router
from app.modules.reviews.dashboard import router as dashboard_router
from app.modules.reviews.queue import router as review_queue_router
from app.modules.reviews.router import router as reviews_router
from app.modules.reviews.todos import router as todos_router
from app.modules.tasks.lifecycle import router as lifecycle_router
from app.modules.tasks.materials import router as materials_router
from app.modules.tasks.router import router as tasks_router
from app.modules.tasks.upgrades import router as upgrades_router
from app.modules.workspaces.router import router as workspaces_router

router = APIRouter(prefix="/api/v2")
router.include_router(auth_router)
router.include_router(accounts_router)
router.include_router(tasks_router)
router.include_router(upgrades_router)
router.include_router(lifecycle_router)
router.include_router(workspaces_router)
router.include_router(materials_router)
router.include_router(issues_router)
router.include_router(comment_imports_router)
router.include_router(reviews_router)
router.include_router(review_queue_router)
router.include_router(blind_reviews_router)
router.include_router(dashboard_router)
router.include_router(todos_router)
router.include_router(packages_router)
router.include_router(format_check_router)
