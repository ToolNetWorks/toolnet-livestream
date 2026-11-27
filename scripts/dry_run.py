#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.adapters.destinations.tiktok import TikTokDestinationAdapter
from app.adapters.destinations.youtube import YouTubeDestinationAdapter
from app.core.config import Settings


async def run(tiktok_server: str | None, timeout: float) -> list[dict]:
    settings = Settings(
        admin_password="dry-run-placeholder",
        session_secret="dry-run-placeholder-0123456789abcdef0123456789abcdef",
        dry_run_timeout=timeout,
    )
    results: list[dict] = []

    youtube = YouTubeDestinationAdapter()
    youtube_config = youtube.validate("dryrunkey123")
    results.append(await youtube.dry_run(youtube_config, settings.dry_run_timeout))

    if tiktok_server:
        tiktok = TikTokDestinationAdapter()
        tiktok_config = tiktok.validate("dryruntoken123", tiktok_server)
        results.append(await tiktok.dry_run(tiktok_config, settings.dry_run_timeout))

    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Kiểm tra TCP tới server đầu ra mà không gửi stream key và không phát thử."
    )
    parser.add_argument("--tiktok-server", default="", help="TikTok RTMP/RTMPS Server URL")
    parser.add_argument("--timeout", type=float, default=6.0)
    parser.add_argument("--strict", action="store_true", help="Thoát mã 1 nếu có đầu ra không kết nối được")
    args = parser.parse_args()

    results = asyncio.run(run(args.tiktok_server.strip() or None, args.timeout))
    payload = {"ok": all(item.get("reachable") for item in results), "results": results}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.strict and not payload["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
