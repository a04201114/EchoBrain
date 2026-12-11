"""One playback driver per guild. Only the event loop mutates playback state."""

import asyncio
import subprocess
import tempfile
import threading
from contextlib import suppress
from pathlib import Path
from time import monotonic

import nextcord

from .sources import resolve, validate
from .state import MusicPlayerState
from .tracks import MAX_DURATION, MAX_WAITING, MediaError, Track


class OpusSource(nextcord.FFmpegOpusAudio):
    """Nextcord invokes after before cleanup. Serialize cleanup with directory removal."""

    def __init__(self, path: str, options: str, offset: float, volume: int):
        self._guard = threading.Lock()
        self._closed = False
        self.packets = 0
        super().__init__(
            path,
            stderr=subprocess.DEVNULL,
            before_options=f"{options} -ss {offset:.3f}",
            options=f"-map 0:a:0 -vn -t {MAX_DURATION - offset:.3f} -af volume={volume / 100:.2f}",
        )

    def read(self):
        data = super().read()
        if data:
            self.packets += 1
        return data

    def cleanup(self):
        with self._guard:
            if not self._closed and hasattr(self, "_process"):
                self._closed = True
                super().cleanup()


class Player:
    def __init__(self, voice, folder: Path, *, resolver=resolve, source_factory=OpusSource):
        self.voice = voice
        self.folder = folder
        self.state = MusicPlayerState()
        self.volume = 100
        self.error = False
        self.closed = False
        self.changed = asyncio.Event()
        self.idle_since = monotonic()
        self._resolve = resolver
        self._source = source_factory
        self._job: asyncio.Task | None = None
        self._segment: asyncio.Future | None = None
        self._restart = False

    def enqueue(self, tracks: tuple[Track, ...]):
        if self.closed:
            raise MediaError("expired")
        if not tracks or len(tracks) + len(self.state.waiting) > MAX_WAITING:
            raise MediaError("capacity")
        for t in tracks:
            validate(t.kind, t.value)
        for t in tracks:
            self.state.add(t)
        self.error = False
        self._advance()

    def _advance(self):
        self.changed.set()
        if self.closed or self._job is not None:
            return
        item = self.state.take()
        if item:
            self._job = asyncio.create_task(self._run(*item))
            # A task cancelled before its first instruction never reaches a finally clause.
            self._job.add_done_callback(self._retired)
        else:
            self.idle_since = monotonic()

    def _retired(self, task):
        self._job = None
        self._advance()

    async def _run(self, generation, track):
        success = False
        try:
            with tempfile.TemporaryDirectory(prefix="eb-") as directory:
                async with asyncio.timeout(95):
                    path, title, options, duration = await self._resolve(
                        track, self.folder, Path(directory) / "audio"
                    )
                if self.closed or generation != self.state.generation:
                    return
                if not 0 < duration <= MAX_DURATION:
                    raise MediaError("invalid")
                self.error = False
                self.state.mark_started(generation, title, duration)
                self.changed.set()
                while generation == self.state.generation and not self.closed:
                    snap = self.state.snapshot()
                    if snap.elapsed >= duration:
                        break
                    self._restart = False
                    await self._play_segment(path, options, snap)
                    if not self._restart:
                        break
                success = True
        except asyncio.CancelledError:
            raise
        except Exception:
            # Never forward extractor output, media paths, or Discord exception bodies.
            if generation == self.state.generation:
                self.error = True
        finally:
            self.state.finish(generation, successful=success)

    async def _play_segment(self, path, options, snap):
        loop = asyncio.get_running_loop()
        source = self._source(path, options, snap.elapsed, self.volume)
        future = self._segment = loop.create_future()

        def finish(error):
            if not future.done():
                future.set_result(error)

        def after(error):
            with suppress(RuntimeError):
                loop.call_soon_threadsafe(finish, error)

        try:
            self.voice.play(source, after=after)
            if snap.paused:
                self.voice.pause()
            error = await future
            if error or (not self._restart and not source.packets):
                raise MediaError("play_error")
        finally:
            self._segment = None
            try:
                self.voice.stop()
            finally:
                # A skip may arrive while the audio thread is releasing its file.
                cleanup = asyncio.create_task(asyncio.to_thread(source.cleanup))
                try:
                    await asyncio.shield(cleanup)
                except asyncio.CancelledError:
                    await cleanup
                    raise

    def control(self, action: str, key: str | None = None):
        if self.closed:
            raise MediaError("expired")
        s = self.state
        if action == "pause":
            if s.snapshot().paused:
                self.voice.resume()
                s.resume()
            elif s.pause():
                self.voice.pause()
            else:
                raise MediaError("expired")
        elif action == "repeat":
            s.cycle_repeat()
        elif action == "shuffle":
            s.toggle_shuffle()
        elif action in ("down", "up"):
            volume = min(150, max(0, self.volume + (10 if action == "up" else -10)))
            if volume != self.volume:
                self.volume = volume
                # Keep Opus on the wire. Restart the local encoder at the current offset.
                if self._segment and not self._segment.done():
                    self._restart = True
                    self._segment.set_result(None)
        elif action == "remove":
            s.remove(key, current=False)
        else:
            if action == "previous":
                s.previous()
            elif action == "skip":
                s.skip()
            elif action == "jump":
                s.select(key)
            elif action == "remove_current":
                s.remove(key, current=True)
            elif action == "stop":
                s.clear()
                self.error = False
            else:
                raise MediaError("invalid")
            self._cancel()
            self._advance()
        self.changed.set()

    def _cancel(self):
        if self._job and not self._job.cancelling():
            self._job.cancel()

    async def close(self):
        if self.closed:
            return
        self.closed = True
        self.state.clear()
        self._cancel()
        if self._job:
            await asyncio.gather(self._job, return_exceptions=True)
        self.changed.set()
        await self.voice.disconnect(force=True)
