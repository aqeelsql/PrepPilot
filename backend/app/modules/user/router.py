from fastapi import APIRouter, Body, Depends, File, UploadFile

from . import service
from .dependencies import get_current_user

auth_router = APIRouter(tags=["auth"])
user_router = APIRouter(tags=["user"])


# ---- /api/auth ----------------------------------------------------------

@auth_router.post("/register", status_code=201)
def register(payload: dict = Body(default={})):
    return service.register(payload)


@auth_router.post("/login")
def login(payload: dict = Body(default={})):
    return service.login(payload)


@auth_router.post("/google")
def google_login(payload: dict = Body(default={})):
    return service.google_login(payload)


@auth_router.post("/verify-email")
def verify_email(payload: dict = Body(default={})):
    return service.verify_email(payload)


@auth_router.post("/resend-verification")
def resend_verification(payload: dict = Body(default={})):
    return service.resend_verification(payload)


@auth_router.get("/me")
def get_me(current_user: dict = Depends(get_current_user)):
    return service.get_me(current_user)


@auth_router.post("/logout")
def logout(current_user: dict = Depends(get_current_user)):
    return service.logout()


# ---- /api/user (and /api/users alias, mounted in main.py) --------------

@user_router.get("/profile")
def get_profile(current_user: dict = Depends(get_current_user)):
    return service.get_profile(current_user)


@user_router.put("/profile")
def update_profile(payload: dict = Body(default={}), current_user: dict = Depends(get_current_user)):
    return service.update_profile(current_user, payload)


@user_router.post("/avatar")
async def upload_avatar(current_user: dict = Depends(get_current_user), avatar: UploadFile = File(...)):
    file_bytes = await avatar.read()
    return service.upload_avatar(current_user, file_bytes, avatar.content_type or "")


@user_router.delete("/avatar")
def delete_avatar(current_user: dict = Depends(get_current_user)):
    return service.delete_avatar(current_user)


@user_router.get("/resume")
def get_resume(current_user: dict = Depends(get_current_user)):
    return service.get_resume(current_user)


@user_router.post("/resume")
async def upload_resume(current_user: dict = Depends(get_current_user), resume: UploadFile = File(...)):
    file_bytes = await resume.read()
    return service.upload_resume(current_user, file_bytes, resume.filename or "resume", len(file_bytes))


@user_router.delete("/resume")
def delete_resume(current_user: dict = Depends(get_current_user)):
    return service.delete_resume(current_user)


@user_router.put("/password")
def update_password(payload: dict = Body(default={}), current_user: dict = Depends(get_current_user)):
    return service.update_password(current_user, payload)


@user_router.put("/change-password")
def change_password(payload: dict = Body(default={}), current_user: dict = Depends(get_current_user)):
    return service.update_password(current_user, payload)


@user_router.delete("/sessions")
def delete_sessions(current_user: dict = Depends(get_current_user)):
    return service.delete_sessions(current_user)


@user_router.delete("/account")
def delete_account(current_user: dict = Depends(get_current_user)):
    return service.delete_account(current_user)
