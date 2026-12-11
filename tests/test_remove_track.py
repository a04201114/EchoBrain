import unittest

from echobrain.music.state import MusicPlayerState
from echobrain.music.tracks import MediaError, Track


def build():
    p = MusicPlayerState()
    for title in ("正在播", "候播甲", "候播乙"):
        p.add(Track("local", "demo", title))
    g, t = p.take()
    p.mark_started(g, t.title, 30)
    return p


class RemoveStateTests(unittest.TestCase):
    def test_remove_waiting_preserves_current(self):
        p = build()
        s = p.snapshot()
        p.remove(s.waiting[0].key, current=False)
        now = p.snapshot()
        self.assertEqual(
            (now.generation, now.current, now.waiting), (s.generation, s.current, (s.waiting[1],))
        )

    def test_stale_waiting_cannot_remove_current(self):
        p = build()
        key = p.snapshot().waiting[0].key
        p.skip()
        p.take()
        with self.assertRaises(MediaError):
            p.remove(key, current=False)
        self.assertEqual(p.snapshot().current.key, key)

    def test_remove_current_does_not_repeat(self):
        for mode in ("one", "all"):
            p = build()
            p.repeat = mode
            s = p.snapshot()
            p.remove(s.current.key, current=True)
            self.assertFalse(p.finish(s.generation))
            self.assertEqual(p.take()[1].title, "候播甲")
            self.assertEqual([t.title for t in p.waiting], ["候播乙"])
