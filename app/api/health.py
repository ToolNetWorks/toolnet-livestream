from __future__ import annotations

import os
import shutil
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["health"])


def _binary_available(binary: str) -> bool:
    if not binary:
        return False
    if os.sep in binary:
        return os.access(binary, os.X_OK)
    return shutil.which(binary) is not None


def _directory_writable(path: Path) -> bool:
    probe = path / ".write-test"
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


@router.get("/health")
async def health(request: Request) -> dict:
    return {"status": "ok", "version": request.app.state.settings.app_version}


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    settings = request.app.state.settings
    checks = {
        "config": bool(settings.admin_password and settings.session_secret),
        "ffmpeg": _binary_available(settings.ffmpeg_bin),
        "ffprobe": _binary_available(settings.ffprobe_bin),
        "data_dir": _directory_writable(settings.data_dir),
        "log_dir": _directory_writable(settings.log_dir),
    }
    is_ready = all(checks.values())
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={
            "ready": is_ready,
            "checks": checks,
            "version": settings.app_version,
        },
    )
