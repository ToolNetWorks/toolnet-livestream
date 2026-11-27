from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.exceptions import BusyError, ToolNetError
from app.core.schemas import StartPayload
from app.core.security import require_auth, verify_csrf, verify_origin

router = APIRouter(prefix="/api", tags=["sessions"])


@router.get("/status")
async def status(request: Request, _: None = Depends(require_auth)) -> dict:
    return request.app.state.stream_manager.status()


@router.get("/sessions/current")
async def current_session(request: Request, _: None = Depends(require_auth)) -> dict:
    return request.app.state.stream_manager.status()


@router.get("/sessions")
async def list_sessions(request: Request, _: None = Depends(require_auth)) -> dict:
    repository = request.app.state.session_repository
    try:
        sessions = repository.list_recent(20)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Không đọc được lịch sử phiên.") from exc
    return {"sessions": sessions}


@router.post("/start")
@router.post("/sessions/start")
async def start(
    payload: StartPayload,
    request: Request,
    _: None = Depends(require_auth),
    __: None = Depends(verify_csrf),
) -> dict:
    verify_origin(request)
    if payload.authorized is not True:
        raise HTTPException(status_code=400, detail="Bạn phải xác nhận có quyền phát lại nội dung.")
    try:
        return await request.app.state.stream_manager.start(payload)
    except BusyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ToolNetError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/stop")
@router.post("/sessions/stop")
async def stop(
    request: Request,
    _: None = Depends(require_auth),
    __: None = Depends(verify_csrf),
) -> dict:
    verify_origin(request)
    stopped = await request.app.state.stream_manager.stop()
    return {"ok": stopped}
