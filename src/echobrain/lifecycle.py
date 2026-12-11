"""Track integration callbacks which may still be using SQLite during shutdown."""

import asyncio
from functools import wraps


def managed(callback):
    @wraps(callback)
    async def run(self, *args, **kwargs):
        bot = self.bot
        if bot.stopping:
            return
        task = asyncio.current_task()
        bot.inflight.add(task)
        try:
            return await callback(self, *args, **kwargs)
        finally:
            bot.inflight.discard(task)

    return run
