from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.exceptions import ToolNetError
from app.core.schemas import InspectPayload
from app.core.security import require_auth, verify_csrf, verify_origin

router = APIRouter(prefix="/api/sources", tags=["sources"])


@router.get("/adapters")
async def adapters(request: Request, _: None = Depends(require_auth)) -> dict:
    resolver = request.app.state.source_resolver
    return {
        "adapters": [
            {"platform": adapter.platform, "label": adapter.platform_label}
            for adapter in resolver.adapters
        ]
    }


@router.post("/inspect")
async def inspect(
    payload: InspectPayload,
    request: Request,
    _: None = Depends(require_auth),
    __: None = Depends(verify_csrf),
) -> dict:
    verify_origin(request)
    resolver = request.app.state.source_resolver
    try:
        info = await resolver.inspect(payload.url.strip())
    except ToolNetError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True, "source": info.public()}
