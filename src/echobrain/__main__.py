import argparse
import asyncio
import logging
import os
import signal
from contextlib import suppress
from pathlib import Path

from dotenv import load_dotenv

from .bootstrap import application
from .music.sources.local import make_demo
from .settings import Settings


async def serve():
    load_dotenv(".env", interpolate=False)
    token = os.environ.pop("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set DISCORD_TOKEN before starting EchoBrain.")
    settings = Settings.from_env()
    async with application(settings) as bot:
        # Let Compose SIGTERM unwind the same cleanup path as Ctrl+C.
        loop = asyncio.get_running_loop()
        task = asyncio.current_task()
        with suppress(NotImplementedError):
            loop.add_signal_handler(signal.SIGTERM, task.cancel)
        try:
            await bot.start(token)
        finally:
            with suppress(NotImplementedError):
                loop.remove_signal_handler(signal.SIGTERM)


def main():
    parser = argparse.ArgumentParser(prog="echobrain")
    parser.add_argument(
        "--demo", type=Path, metavar="PATH", help="Write a synthetic WAV and exit offline"
    )
    args = parser.parse_args()
    if args.demo:
        if args.demo.suffix.lower() != ".wav":
            parser.error("Expected a .wav path")
        args.demo.parent.mkdir(exist_ok=True, parents=True)
        with args.demo.open("xb") as handle:
            make_demo(handle)
        return
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(serve())
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    except Exception:
        raise SystemExit(
            "Could not start EchoBrain. Check configuration, storage and connection."
        ) from None


if __name__ == "__main__":
    main()
