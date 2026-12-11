"""Single-guild playback state. Call mutators on the bot's event loop."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import count
from math import isfinite
from random import Random
from time import monotonic
from uuid import uuid4

from .tracks import MAX_WAITING, MediaError, Track

MAX_HISTORY = 30
REPEAT_MODES = ("off", "one", "all")


@dataclass(frozen=True)
class QueueEntry:
    key: str
    track: Track


@dataclass(frozen=True)
class PlaybackSnapshot:
    current: QueueEntry | None
    waiting: tuple[QueueEntry, ...]
    repeat: str
    shuffle: bool
    elapsed: float
    duration: float | None
    paused: bool
    loading: bool
    has_previous: bool
    generation: int


class MusicPlayerState:
    """Own the queue and clock; the Discord driver owns voice and task cancellation."""

    def __init__(self, *, now: Callable[[], float] = monotonic, rng: Random | None = None):
        self._waiting: list[QueueEntry] = []
        self._history: deque[QueueEntry] = deque(maxlen=MAX_HISTORY)
        self._current: QueueEntry | None = None
        self._forced: QueueEntry | None = None
        self._now = now
        self._rng = rng if rng is not None else Random()
        self._keys = count(1)
        self._instance = uuid4().hex
        self._seen: set[str] = set()
        self._last_key: str | None = None
        self.repeat = "off"
        self.shuffle = False
        self.generation = 0
        self._reset_clock()

    @property
    def current(self) -> Track | None:
        entry = self._current or self._forced
        return entry.track if entry else None

    @property
    def waiting(self) -> tuple[Track, ...]:
        return tuple(entry.track for entry in self._waiting)

    def _reset_clock(self) -> None:
        self._started = False
        self._paused = False
        self._saved_elapsed = 0.0
        self._running_since: float | None = None
        self._duration: float | None = None

    def add(self, track: Track) -> int:
        if len(self._waiting) >= MAX_WAITING:
            raise MediaError("capacity")
        self._waiting.append(QueueEntry(f"{self._instance}:{next(self._keys)}", track))
        return len(self._waiting)

    def take(self) -> tuple[int, Track] | None:
        if self._current is not None:
            return None
        entry = self._forced
        if entry is None:
            entry = self._pop_next()
        if entry is None:
            return None
        self._forced = None
        self._current = entry
        self._reset_clock()
        self.generation += 1
        return self.generation, entry.track

    def _pop_next(self) -> QueueEntry | None:
        if not self._waiting:
            return None
        if not self.shuffle:
            return self._waiting.pop(0)
        candidates = [i for i, entry in enumerate(self._waiting) if entry.key not in self._seen]
        if not candidates:
            self._seen.clear()
            candidates = [
                i
                for i, entry in enumerate(self._waiting)
                if len(self._waiting) == 1 or entry.key != self._last_key
            ]
        return self._waiting.pop(self._rng.choice(candidates))

    def mark_started(self, generation: int, title: str, duration: float | None = None) -> bool:
        if self._current is None or self._started or generation != self.generation:
            return False
        entry = self._current
        self._current = replace(entry, track=replace(entry.track, title=title))
        if type(duration) in (int, float) and duration > 0 and isfinite(duration):
            self._duration = float(duration)
        self._started = True
        self._running_since = self._now()
        return True

    def _elapsed(self) -> float:
        elapsed = self._saved_elapsed
        if self._running_since is not None:
            elapsed += max(0.0, self._now() - self._running_since)
        return min(elapsed, self._duration) if self._duration is not None else elapsed

    def pause(self) -> bool:
        if not self._started or self._paused:
            return False
        self._saved_elapsed = self._elapsed()
        self._running_since = None
        self._paused = True
        return True

    def resume(self) -> bool:
        if not self._started or not self._paused:
            return False
        self._running_since = self._now()
        self._paused = False
        return True

    def _remember(self, entry: QueueEntry) -> None:
        if not self._history or self._history[-1].key != entry.key:
            self._history.append(entry)
        self._last_key = entry.key
        if self.shuffle and self.repeat == "all":
            self._seen.intersection_update(e.key for e in self._waiting)
            self._seen.add(entry.key)

    def _retire(self) -> QueueEntry | None:
        entry = self._current or self._forced
        self._current = self._forced = None
        self.generation += 1
        self._reset_clock()
        return entry

    def finish(self, generation: int, *, successful: bool = True) -> bool:
        if self._current is None or generation != self.generation:
            return False
        entry = self._retire()
        assert entry is not None
        if successful:
            self._remember(entry)
            if self.repeat == "one":
                self._forced = entry
            elif self.repeat == "all":
                self._forced = self._pop_next()
                if self._forced is None:
                    self._forced = entry
                else:
                    self._waiting.append(entry)
        return True

    def skip(self) -> None:
        if self.current is None:
            raise MediaError("nothing")
        started = self._started
        entry = self._retire()
        assert entry is not None
        if started:
            self._remember(entry)
        self._forced = self._pop_next()
        if started and self.repeat == "all" and self._forced is not None:
            self._waiting.append(entry)

    def previous(self) -> None:
        active = self._current or self._forced
        target = next(
            (
                entry
                for entry in reversed(self._history)
                if active is None or entry.key != active.key
            ),
            None,
        )
        if target is None:
            raise MediaError("no_previous")
        target_is_waiting = any(entry.key == target.key for entry in self._waiting)
        if active and not target_is_waiting and len(self._waiting) >= MAX_WAITING:
            raise MediaError("capacity")
        while self._history.pop().key != target.key:
            pass
        self._waiting[:] = [entry for entry in self._waiting if entry.key != target.key]
        self._retire()
        if active:
            self._waiting.insert(0, active)
        self._forced = target

    def remove(self, key: str, *, current: bool) -> Track:
        if current:
            entry = self._current or self._forced
            if entry is None or entry.key != key:
                raise MediaError("expired")
            self._retire()
        else:
            index = next((i for i, entry in enumerate(self._waiting) if entry.key == key), None)
            if index is None:
                raise MediaError("expired")
            entry = self._waiting.pop(index)
        self._history = deque(
            (item for item in self._history if item.key != key), maxlen=MAX_HISTORY
        )
        self._seen.discard(key)
        if self._last_key == key:
            self._last_key = None
        return entry.track

    def select(self, key: str) -> None:
        index = next((i for i, entry in enumerate(self._waiting) if entry.key == key), None)
        if index is None:
            raise MediaError("expired")
        target = self._waiting.pop(index)
        started = self._started
        entry = self._retire()
        if entry and started:
            self._remember(entry)
            if self.repeat == "all":
                self._waiting.append(entry)
        self._forced = target

    def cycle_repeat(self) -> str:
        self.repeat = REPEAT_MODES[(REPEAT_MODES.index(self.repeat) + 1) % len(REPEAT_MODES)]
        self._seen.clear()
        return self.repeat

    def toggle_shuffle(self) -> bool:
        self.shuffle = not self.shuffle
        self._seen.clear()
        return self.shuffle

    def snapshot(self) -> PlaybackSnapshot:
        current = self._current or self._forced
        return PlaybackSnapshot(
            current,
            tuple(self._waiting),
            self.repeat,
            self.shuffle,
            self._elapsed(),
            self._duration,
            self._paused,
            current is not None and not self._started,
            any(current is None or entry.key != current.key for entry in self._history),
            self.generation,
        )

    def clear(self) -> None:
        self._retire()
        self._waiting.clear()
        self._history.clear()
        self._seen.clear()
        self._last_key = None
        self.repeat = "off"
        self.shuffle = False
