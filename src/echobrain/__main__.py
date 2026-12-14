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
from .settings import ConfigurationError, Settings


def configuration():
    load_dotenv(".env", interpolate=False)
    token = os.environ.pop("DISCORD_TOKEN", "").strip()
    if not token:
        raise ConfigurationError("Set DISCORD_TOKEN before starting EchoBrain.")
    return token, Settings.from_env()


async def serve(token, settings):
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--demo", type=Path, metavar="PATH", help="Write a synthetic WAV and exit offline"
    )
    mode.add_argument(
        "--check-config",
        action="store_true",
        help="Validate environment settings offline without opening the database",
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
        token, settings = configuration()
        if args.check_config:
            print("Configuration OK. Credentials and connectivity were not tested.")
            return
        asyncio.run(serve(token, settings))
    except ConfigurationError as error:
        raise SystemExit(str(error)) from None
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    except Exception:
        raise SystemExit(
            "Could not start EchoBrain. Check configuration, storage and connection."
        ) from None


if __name__ == "__main__":
    main()
