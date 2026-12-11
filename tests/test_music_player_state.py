import unittest
from random import Random

from echobrain.music.state import MAX_HISTORY, MusicPlayerState
from echobrain.music.tracks import MAX_WAITING, MediaError, Track


def track(name):
    return Track("local", name, name)


class StateTests(unittest.TestCase):
    def setUp(self):
        self.time = 100.0
        self.state = MusicPlayerState(now=lambda: self.time, rng=Random(5))

    def start(self, name=None, duration=10):
        result = self.state.take()
        self.assertIsNotNone(result)
        generation, selected = result
        if name is not None:
            self.assertEqual(selected.value, name)
        self.assertTrue(self.state.mark_started(generation, selected.title, duration))
        return generation, selected.value

    def add(self, *names):
        for name in names:
            self.state.add(track(name))

    def test_controls_preserve_identity_and_ignore_stale_audio_callback(self):
        self.add("one", "two", "three")
        first, _ = self.start("one")
        key = self.state.snapshot().waiting[1].key
        self.state.select(key)
        self.assertFalse(self.state.finish(first))
        self.assertFalse(self.state.mark_started(first, "obsolete"))
        with self.assertRaises(MediaError):
            self.state.select(key)
        second, _ = self.start("three")
        self.state.previous()
        self.assertFalse(self.state.finish(second))
        self.start("one")
        self.assertEqual([x.value for x in self.state.waiting], ["three", "two"])
        self.state.skip()
        self.start("three")
        self.state.skip()
        self.start("two")

    def test_repeat_one_only_applies_to_natural_success(self):
        self.add("one", "two")
        self.assertEqual(self.state.cycle_repeat(), "one")
        first, _ = self.start("one")
        self.assertTrue(self.state.finish(first))
        second, _ = self.start("one")
        self.assertNotEqual(first, second)
        self.state.skip()
        third, _ = self.start("two")
        self.assertTrue(self.state.finish(third, successful=False))
        self.assertIsNone(self.state.take())

    def test_failed_track_not_repeated_in_all_mode(self):
        self.add("broken", "ok")
        self.state.cycle_repeat()
        self.state.cycle_repeat()
        first, _ = self.start("broken")
        self.state.finish(first, successful=False)
        second, _ = self.start("ok")
        self.state.finish(second)
        self.start("ok")
        self.assertFalse(self.state.waiting)
        self.assertFalse(self.state.snapshot().has_previous)

    def test_repeat_all_requeues_in_order(self):
        self.add("one", "two", "three")
        self.state.cycle_repeat()
        self.state.cycle_repeat()
        for expected in ("one", "two", "three", "one", "two", "three"):
            generation, _ = self.start(expected)
            self.assertTrue(self.state.finish(generation))

    def test_shuffle_all_without_replacement_or_immediate_cycle_repeat(self):
        self.add("one", "two", "three", "four")
        self.state.toggle_shuffle()
        self.state.cycle_repeat()
        self.state.cycle_repeat()
        actual = []
        for _ in range(24):
            generation, value = self.start()
            actual.append(value)
            self.state.finish(generation)
        for start in range(0, len(actual), 4):
            self.assertEqual(set(actual[start : start + 4]), {"one", "two", "three", "four"})
        self.assertTrue(all(a != b for a, b in zip(actual, actual[1:])))

    def test_pause_clock_starts_with_audio_and_clamps_at_duration(self):
        self.add("one")
        generation, _ = self.state.take()
        self.time += 30
        self.assertTrue(self.state.snapshot().loading)
        self.assertEqual(self.state.snapshot().elapsed, 0)
        self.assertFalse(self.state.pause())
        self.state.mark_started(generation, "Resolved", 10.0)
        self.assertEqual(self.state.snapshot().current.track.title, "Resolved")
        self.time += 3
        self.assertTrue(self.state.pause())
        self.assertFalse(self.state.pause())
        self.time += 120
        self.assertTrue(self.state.snapshot().paused)
        self.assertEqual(self.state.snapshot().elapsed, 3)
        self.assertTrue(self.state.resume())
        self.time += 20
        self.assertEqual(self.state.snapshot().elapsed, 10)
        self.state.clear()
        self.assertFalse(self.state.finish(generation))
        self.assertIsNone(self.state.snapshot().current)
        self.assertEqual(self.state.snapshot().elapsed, 0)

    def test_queue_capacity_and_duplicate_key_handling(self):
        self.add("a")
        first, _ = self.start("a")
        self.add(*["a"] * MAX_WAITING)
        keys = [entry.key for entry in self.state.snapshot().waiting]
        self.assertEqual(len(set(keys)), MAX_WAITING)
        with self.assertRaises(MediaError):
            self.add("b")
        self.state.cycle_repeat()
        self.state.cycle_repeat()
        self.assertTrue(self.state.finish(first))
        self.assertEqual(len(self.state.waiting), MAX_WAITING)
        self.start("a")
        self.state.previous()
        self.assertEqual(len(self.state.waiting), MAX_WAITING)
        self.start("a")

    def test_history_cap_and_clear(self):
        for index in range(MAX_HISTORY + 5):
            self.add(str(index))
            generation, _ = self.start()
            self.state.finish(generation)
        observed = []
        for _ in range(MAX_HISTORY):
            self.state.previous()
            generation, value = self.start()
            observed.append(value)
            self.state.finish(generation, successful=False)
        self.assertEqual(observed, [str(number) for number in range(MAX_HISTORY + 4, 4, -1)])
        with self.assertRaises(MediaError):
            self.state.previous()
        self.state.toggle_shuffle()
        self.state.cycle_repeat()
        self.state.clear()
        snapshot = self.state.snapshot()
        self.assertEqual(snapshot.repeat, "off")
        self.assertFalse(snapshot.shuffle)
        self.assertFalse(snapshot.has_previous)
        self.assertEqual(snapshot.waiting, ())
