from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.core.schemas import LoginPayload
from app.core.security import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    SESSION_LIFETIME_SECONDS,
    is_https_request,
    is_valid_session,
    issue_csrf_token,
    issue_session,
    require_auth,
    verify_csrf,
    verify_origin,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["auth"])


@router.get("/session")
async def session(request: Request) -> dict:
    settings = request.app.state.settings
    authenticated = is_valid_session(request.cookies.get(SESSION_COOKIE), settings.session_secret)
    return {
        "authenticated": authenticated,
        "csrf_token": request.cookies.get(CSRF_COOKIE, "") if authenticated else "",
        "version": settings.app_version,
    }


@router.post("/login")
async def login(payload: LoginPayload, request: Request, response: Response) -> dict:
    verify_origin(request)
    settings = request.app.state.settings
    if not verify_password(payload.password, settings.admin_password):
        raise HTTPException(status_code=401, detail="Sai mật khẩu quản trị.")
    secure = settings.cookie_secure or is_https_request(request, settings.trust_proxy)
    response.set_cookie(
        key=SESSION_COOKIE,
        value=issue_session(settings.session_secret),
        httponly=True,
        secure=secure,
        samesite="strict",
        max_age=SESSION_LIFETIME_SECONDS,
        path="/",
    )
    csrf_token = issue_csrf_token()
    response.set_cookie(
        key=CSRF_COOKIE,
        value=csrf_token,
        httponly=False,
        secure=secure,
        samesite="strict",
        max_age=SESSION_LIFETIME_SECONDS,
        path="/",
    )
    return {"ok": True, "csrf_token": csrf_token}


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    _: None = Depends(require_auth),
    __: None = Depends(verify_csrf),
) -> dict:
    verify_origin(request)
    settings = request.app.state.settings
    secure = settings.cookie_secure or is_https_request(request, settings.trust_proxy)
    response.delete_cookie(SESSION_COOKIE, path="/", secure=secure, httponly=True, samesite="strict")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=secure, httponly=False, samesite="strict")
    return {"ok": True}
