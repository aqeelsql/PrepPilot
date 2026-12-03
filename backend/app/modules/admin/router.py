from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse

from . import service
from .dependencies import client_ip, require_admin
from .schemas import PatchQuestionBody, PatchUserBody

router = APIRouter(tags=["admin"])


# ---- me -----------------------------------------------------------------


@router.get("/me")
def get_me(admin: dict = Depends(require_admin)):
    return service.get_me(admin)


# ---- overview -------------------------------------------------------------


@router.get("/overview")
def get_overview(admin: dict = Depends(require_admin)):
    return service.get_overview()


# ---- users ----------------------------------------------------------------


@router.get("/users")
def list_users(
    admin: dict = Depends(require_admin),
    page: int = Query(default=1),
    limit: int = Query(default=20),
    search: str = Query(default=""),
    role: str = Query(default=""),
    status: str = Query(default=""),
    sort: str = Query(default="-createdAt"),
):
    return service.list_users(page, limit, search, role, status, sort)


@router.get("/users/{user_id}")
def get_user_detail(user_id: str, admin: dict = Depends(require_admin)):
    return service.get_user_detail(user_id)


@router.patch("/users/{user_id}")
def patch_user(user_id: str, body: PatchUserBody, request: Request, admin: dict = Depends(require_admin)):
    return service.patch_user(admin, user_id, body, client_ip(request))


@router.delete("/users/{user_id}")
def delete_user(user_id: str, request: Request, admin: dict = Depends(require_admin), hard: bool = Query(default=False)):
    return service.delete_user(admin, user_id, hard, client_ip(request))


# ---- sessions --------------------------------------------------------------


@router.get("/sessions")
def list_sessions(
    admin: dict = Depends(require_admin),
    page: int = Query(default=1),
    limit: int = Query(default=20),
    userId: str = Query(default=""),
    mode: str = Query(default=""),
    dateFrom: str = Query(default=""),
    dateTo: str = Query(default=""),
    minScore: float | None = Query(default=None),
    maxScore: float | None = Query(default=None),
    evaluatorStatus: str = Query(default=""),
):
    return service.list_sessions(page, limit, userId, mode, dateFrom, dateTo, minScore, maxScore, evaluatorStatus)


@router.get("/sessions/export.csv")
def export_sessions_csv(
    admin: dict = Depends(require_admin),
    userId: str = Query(default=""),
    mode: str = Query(default=""),
    dateFrom: str = Query(default=""),
    dateTo: str = Query(default=""),
):
    csv_text = service.export_sessions_csv(userId, mode, dateFrom, dateTo)
    return PlainTextResponse(csv_text, media_type="text/csv", headers={"Content-Disposition": "attachment; filename=sessions.csv"})


@router.get("/sessions/{session_id}")
def get_session_detail(session_id: str, admin: dict = Depends(require_admin)):
    return service.get_session_detail(session_id)


# ---- questions --------------------------------------------------------------


@router.get("/questions")
def list_questions(
    admin: dict = Depends(require_admin),
    page: int = Query(default=1),
    limit: int = Query(default=20),
    search: str = Query(default=""),
):
    return service.list_questions(page, limit, search)


@router.get("/questions/{question_id}")
def get_question_detail(question_id: str, admin: dict = Depends(require_admin)):
    return service.get_question_detail(question_id)


@router.patch("/questions/{question_id}")
def patch_question(question_id: str, body: PatchQuestionBody, request: Request, admin: dict = Depends(require_admin)):
    return service.patch_question(admin, question_id, body, client_ip(request))


# ---- AI usage --------------------------------------------------------------


@router.get("/ai-usage")
def get_ai_usage(admin: dict = Depends(require_admin), days: int = Query(default=30)):
    return service.get_ai_usage(days)


@router.get("/ai-usage/failures")
def get_ai_usage_failures(admin: dict = Depends(require_admin), limit: int = Query(default=50)):
    return service.get_ai_usage_failures(limit)


# ---- scoring config (read-only) --------------------------------------------


@router.get("/scoring-config")
def get_scoring_config(admin: dict = Depends(require_admin)):
    return service.get_scoring_config()


# ---- system -----------------------------------------------------------------


@router.get("/system")
def get_system_status(admin: dict = Depends(require_admin)):
    return service.get_system_status()


# ---- audit log ----------------------------------------------------------------


@router.get("/audit-logs")
def list_audit_logs(
    admin: dict = Depends(require_admin),
    page: int = Query(default=1),
    limit: int = Query(default=20),
    adminId: str = Query(default=""),
    action: str = Query(default=""),
):
    return service.list_audit_logs(page, limit, adminId, action)
