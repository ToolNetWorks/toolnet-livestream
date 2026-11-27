from __future__ import annotations

import asyncio
from typing import Any

from app.services.stream_manager import StreamManager


def csrf_headers(client) -> dict[str, str]:
    token = client.cookies.get("toolnet_csrf")
    return {
        "Origin": "http://testserver",
        "X-CSRF-Token": token or "",
    }


def json_csrf_headers(client) -> dict[str, str]:
    return {"Content-Type": "application/json", **csrf_headers(client)}


async def wait_for_state(manager: StreamManager, expected: str, timeout: float = 3.0) -> dict:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        status = manager.status()
        if status["state"] == expected:
            return status
        await asyncio.sleep(0.01)
    raise AssertionError(f"State {manager.status()['state']} != {expected}")


async def wait_until(predicate, timeout: float = 3.0) -> Any:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        value = predicate()
        if value:
            return value
        await asyncio.sleep(0.01)
    raise AssertionError("Condition not met before timeout")
