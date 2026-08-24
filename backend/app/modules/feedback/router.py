from fastapi import APIRouter, Depends

from ..user.dependencies import get_current_user
from . import service

# Mounted at /api/dashboard in main.py.
dashboard_router = APIRouter(tags=["feedback"])

# Mounted at /api/interviews in main.py.
history_router = APIRouter(tags=["feedback"])

# Mounted at /api/insights in main.py.
insights_router = APIRouter(tags=["feedback"])

# Mounted at /api/interview in main.py (shares the prefix with the
# `interview` module's own router — summary/report are feedback-owned
# endpoints that happened to live under /api/interview/<id>/* in Flask).
interview_router = APIRouter(tags=["feedback"])


@dashboard_router.get("/stats")
def get_stats(current_user: dict = Depends(get_current_user)):
    return service.get_dashboard_stats(current_user)


@history_router.get("")
@history_router.get("/")
def list_interviews(
    page: int = 1,
    limit: int = 10,
    role: str = "",
    mode: str = "",
    search: str = "",
    current_user: dict = Depends(get_current_user),
):
    return service.list_history(current_user, page, limit, role, mode, search)


@insights_router.get("")
@insights_router.get("/")
def get_insights(current_user: dict = Depends(get_current_user)):
    return service.get_insights(current_user)


@interview_router.get("/{session_id}/summary")
def get_summary(session_id: str, current_user: dict = Depends(get_current_user)):
    return service.get_summary(current_user, session_id)


@interview_router.get("/{session_id}/report")
def get_report(session_id: str, current_user: dict = Depends(get_current_user)):
    return service.get_report(current_user, session_id)
