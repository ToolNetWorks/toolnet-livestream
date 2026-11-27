from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.exceptions import BusyError, DestinationError, ToolNetError, ValidationError
from app.core.schemas import ValidateDestinationPayload
from app.core.security import require_auth, verify_csrf, verify_origin

router = APIRouter(prefix="/api/destinations", tags=["destinations"])


@router.get("")
async def list_destinations(request: Request, _: None = Depends(require_auth)) -> dict:
    adapters = request.app.state.destination_adapters
    return {
        "destinations": [
            {
                "platform": adapter.platform,
                "label": adapter.label,
                "requires_server_url": adapter.platform == "tiktok",
            }
            for adapter in adapters.values()
        ]
    }


@router.post("/validate")
async def validate(
    payload: ValidateDestinationPayload,
    request: Request,
    _: None = Depends(require_auth),
    __: None = Depends(verify_csrf),
) -> dict:
    verify_origin(request)
    adapter = request.app.state.destination_adapters.get(payload.platform)
    if adapter is None:
        raise HTTPException(status_code=404, detail="Nền tảng đầu ra không được hỗ trợ.")
    try:
        config = adapter.validate(payload.stream_key, payload.server_url)
    except DestinationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    result = await adapter.dry_run(config, request.app.state.settings.dry_run_timeout)
    result["ok"] = bool(result.get("reachable"))
    return result


@router.post("/{platform}/start")
async def start_destination(
    platform: str,
    request: Request,
    _: None = Depends(require_auth),
    __: None = Depends(verify_csrf),
) -> dict:
    verify_origin(request)
    if platform not in {"youtube", "tiktok"}:
        raise HTTPException(status_code=404, detail="Nền tảng đầu ra không được hỗ trợ.")
    try:
        return await request.app.state.stream_manager.start_destination(platform)
    except (BusyError, ValidationError, ToolNetError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{platform}/stop")
async def stop_destination(
    platform: str,
    request: Request,
    _: None = Depends(require_auth),
    __: None = Depends(verify_csrf),
) -> dict:
    verify_origin(request)
    if platform not in {"youtube", "tiktok"}:
        raise HTTPException(status_code=404, detail="Nền tảng đầu ra không được hỗ trợ.")
    stopped = await request.app.state.stream_manager.stop(platform)
    return {"ok": stopped}
