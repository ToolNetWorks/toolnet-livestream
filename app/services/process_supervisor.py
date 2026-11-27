from __future__ import annotations

import asyncio
import os
import signal
from dataclasses import dataclass

from app.core.exceptions import CommandTimeout


@dataclass
class CapturedProcess:
    returncode: int
    stdout: str
    stderr: str


class ProcessSupervisor:
    def __init__(self, stop_grace: float = 8.0) -> None:
        self.stop_grace = stop_grace

    async def run_capture(
        self,
        cmd: list[str],
        timeout: float,
        *,
        env: dict[str, str] | None = None,
    ) -> CapturedProcess:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
            env=env,
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            await self.terminate(process)
            raise CommandTimeout("Nguồn phản hồi quá chậm hoặc hết thời gian kiểm tra.") from exc
        except asyncio.CancelledError:
            await self.terminate(process)
            raise
        return CapturedProcess(
            returncode=process.returncode or 0,
            stdout=stdout.decode(errors="replace"),
            stderr=stderr.decode(errors="replace"),
        )

    async def spawn(self, cmd: list[str], *, env: dict[str, str] | None = None) -> asyncio.subprocess.Process:
        return await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
            env=env,
        )

    async def terminate(self, process: asyncio.subprocess.Process, grace: float | None = None) -> None:
        if process.returncode is not None:
            return
        wait_seconds = self.stop_grace if grace is None else grace
        await self._signal(process, signal.SIGINT)
        if await self._wait(process, wait_seconds):
            return
        await self._signal(process, signal.SIGTERM)
        if await self._wait(process, 3.0):
            return
        await self._signal(process, signal.SIGKILL)
        await self._wait(process, 3.0)

    async def _signal(self, process: asyncio.subprocess.Process, sig: int) -> None:
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            return
        except PermissionError:
            try:
                process.send_signal(sig)
            except ProcessLookupError:
                return

    async def _wait(self, process: asyncio.subprocess.Process, timeout: float) -> bool:
        try:
            await asyncio.wait_for(process.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False
