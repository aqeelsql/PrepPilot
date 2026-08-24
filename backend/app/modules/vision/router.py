from fastapi import APIRouter, Body, Depends

from ..interview import service as interview_service
from ..user.dependencies import get_current_user
from . import service

# Mounted at /api/interview in main.py (shares the prefix with the
# `interview` module's own router, same as feedback/router.py's
# interview_router).
router = APIRouter(tags=["vision"])


@router.post("/{session_id}/vision-summary")
def submit_vision_summary(session_id: str, payload: dict = Body(default={}), current_user: dict = Depends(get_current_user)):
    # Ownership check only — mirrors every other per-session endpoint in
    # interview/router.py. Raises NotFoundError (-> 404) if this user
    # doesn't own the session.
    interview_service.get_owned_session(session_id, current_user["_id"])
    return service.record_summary(session_id, payload)
