"""The sleep rules, on a pretend Mac with a pretend clock. Run: python3 -m unittest discover tests"""
import base64
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "helper"))
import helper  # noqa: E402
import protocol  # noqa: E402
import sleepctl  # noqa: E402


class FakeMac:
    def __init__(self):
        self.t, self.bat, self.i, self.busy, self.flags = 1e6, (False, 80), 1000, False, None
        self.b, self.notes, self.sleeps, self.slept, self.open = 40, 0, 0, False, False

    def now(self): return self.t
    def battery(self): return self.bat
    def idle(self): return self.i
    def claude_working(self): return self.busy
    def blockers(self): return []
    def hold(self, flags): self.flags = flags
    def notify(self, text): self.notes += 1
    def brightness(self): return self.b
    def set_brightness(self, value): self.b = value; return True
    def sleep(self): self.sleeps += 1
    def sleep_mark(self): return 0
    def slept_since(self, mark): return self.slept
    def unlocked(self): return self.open


def settings(mode="normal", screen=False, after=False, awake_limit=0, screen_limit=2):
    return {"mode": mode, "screen_on": screen, "sleep_after_claude": after,
            "awake_limit": awake_limit, "screen_limit": screen_limit}


class Rules(unittest.TestCase):
    def setUp(self):
        self.make()

    def make(self, claude=True):
        self.mac = FakeMac()
        self.path = tempfile.mktemp()
        self.c = sleepctl.SleepControl(self.mac, self.path, lambda text: None, claude)
        self.mac.t += 1000
        self.c.last_tick, self.c.last_busy = self.mac.t, self.mac.t - 1000

    def tearDown(self):
        if os.path.exists(self.path):
            os.remove(self.path)

    def run_for(self, seconds):
        for _ in range(seconds // 10):
            self.mac.t += 10
            if self.c.tick():
                return True
        return False

    def test_normal_holds_nothing(self):
        self.c.apply(settings())
        self.assertFalse(self.run_for(60))
        self.assertIsNone(self.mac.flags)

    def test_awake_only_while_claude_works(self):
        self.c.apply(settings("claude"))
        self.run_for(30)
        self.assertIsNone(self.mac.flags)
        self.mac.busy = True
        self.run_for(20)
        self.assertEqual(self.mac.flags, "-i")
        self.mac.busy = False
        self.run_for(170)
        self.assertEqual(self.mac.flags, "-i")
        self.run_for(30)
        self.assertIsNone(self.mac.flags)

    def test_claude_rules_need_detection(self):
        self.make(claude=False)
        self.mac.busy = True
        self.c.apply(settings("claude", after=True))
        self.assertFalse(self.run_for(3000))
        self.assertIsNone(self.mac.flags)

    def test_always_awake_limit(self):
        self.c.apply(settings("always", awake_limit=1))
        self.run_for(3500)
        self.assertEqual(self.mac.flags, "-i")
        self.run_for(200)
        self.assertIsNone(self.mac.flags)
        self.assertEqual(self.c.s["ended"], ["mode"])
        self.c.apply(settings("always", awake_limit=1))  # old news from Home Assistant
        self.assertEqual(self.c.s["mode"], "normal")
        self.c.apply(settings())
        self.c.apply(settings("always"))
        self.assertEqual(self.c.s["mode"], "always")

    def test_screen_limit_and_low_battery(self):
        self.c.apply(settings(screen=True))
        self.run_for(7000)
        self.assertEqual(self.mac.flags, "-di")
        self.run_for(300)
        self.assertIsNone(self.mac.flags)
        self.make()
        self.c.apply(settings("always", screen=True))
        self.mac.bat = (True, 19)
        self.run_for(10)
        self.assertIsNone(self.mac.flags)
        self.assertFalse(self.c.s["screen_on"])
        self.mac.bat = (False, 19)
        self.run_for(10)
        self.assertEqual(self.mac.flags, "-i")

    def test_sleep_when_claude_finishes(self):
        self.mac.busy = True
        self.c.apply(settings(after=True))
        self.assertFalse(self.run_for(3000))
        self.assertEqual(self.mac.flags, "-i")
        self.mac.busy = False
        self.assertFalse(self.run_for(170))
        self.mac.i = 10
        self.assertFalse(self.run_for(600))
        self.mac.i = 400
        self.assertTrue(self.run_for(20))
        self.assertFalse(self.run_for(1000))

    def test_timer(self):
        self.assertTrue(self.c.command("sleep_in:15"))
        self.assertFalse(self.run_for(890))
        self.assertEqual(self.mac.notes, 1)
        self.assertTrue(self.run_for(20))
        self.assertFalse(self.run_for(500))
        self.c.command("sleep_in:15")
        self.c.command("cancel_sleep")
        self.assertFalse(self.run_for(2000))
        self.c.command("sleep_in:15")
        self.mac.t += 5000  # was asleep when the timer passed
        self.assertFalse(self.run_for(100))

    def test_unknown_commands_are_refused(self):
        for text in ("sleep_in:0", "sleep_in:9999", "brightness:101", "brightness:-1", "lock", "rm -rf", ""):
            self.assertFalse(self.c.command(text), text)

    def interrupted(self, **kwargs):
        for name, value in kwargs.items():
            setattr(self.mac, name, value)
        self.c.sleep()
        last = self.mac.t
        for _ in range(30):
            self.mac.t += 10
            if "i" not in kwargs:
                self.mac.i = self.mac.t - last - 4
            if self.c.tick():
                self.c.sleep()
                last = self.mac.t
        return self.mac.sleeps

    def test_retry(self):
        self.assertEqual(self.interrupted(), 4)
        for reason in ({"slept": True}, {"i": 1}, {"open": True}):
            self.make()
            self.assertEqual(self.interrupted(**reason), 1, reason)

    def test_brightness(self):
        self.c.command("brightness:0")
        self.assertEqual(self.mac.b, 0)
        self.c.undark()
        self.assertEqual(self.mac.b, 40)
        self.c.apply(settings(screen=True))
        self.c.command("brightness:0")
        self.c.apply(settings())
        self.assertEqual(self.mac.b, 40)

    def test_survives_restart(self):
        self.c.apply(settings("always"))
        self.run_for(10)
        again = sleepctl.SleepControl(self.mac, self.path, lambda text: None)
        self.assertEqual(again.s["mode"], "always")


class Messages(unittest.TestCase):
    def test_signature(self):
        good = protocol.sign("key", "mac", "1", "body")
        self.assertTrue(protocol.verify("key", good, "mac", "1", "body"))
        for key, parts in (("other", ("mac", "1", "body")), ("key", ("ha", "1", "body")),
                           ("key", ("mac", "2", "body")), ("key", ("mac", "1b", "ody"))):
            self.assertFalse(protocol.verify(key, good, *parts))

    def test_pairing_code(self):
        code = protocol.pairing_code("http://ha.test:8123", "w" * 64, "k" * 43)
        self.assertEqual(helper.unpack(f" {code[:30]}\n{code[30:]} ")["u"], "http://ha.test:8123")
        bad = base64.urlsafe_b64encode(json.dumps({"v": 1, "u": "file:///x", "w": "w" * 64, "k": "k" * 43}).encode()).decode()
        for text in ("", "hello", code[:-9], bad):
            self.assertIsNone(helper.unpack(text), text)

    def test_both_sides_use_the_same_protocol(self):
        paths = ("helper/protocol.py", "custom_components/mac_sleep_control/protocol.py")
        texts = []
        for path in paths:
            with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
                texts.append(handle.read())
        self.assertEqual(*texts)


if __name__ == "__main__":
    unittest.main()
