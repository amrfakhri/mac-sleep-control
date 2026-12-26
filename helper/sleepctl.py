"""The sleep rules, and everything that touches the Mac.

Uses only Apple's own caffeinate and pmset. caffeinate is tied to the helper, so
it ends with it, and no macOS setting is ever changed. The rules keep working
with the last known switches while Home Assistant can't be reached.
"""
import ctypes
import json
import os
import re
import subprocess
import time

LOW_BATTERY = 20          # percent, on battery only
GRACE = 180               # Claude must be quiet this long to count as finished
USER_IDLE = 300           # "sleep when Claude finishes" waits until nobody used the Mac this long
CLAUDE_FRESH = 60         # a session file changed this recently means Claude is busy
BACKGROUND_MAX = 60 * 60  # a background command older than this is a server, not a task
ARMED_MAX = 12 * 3600     # forget "sleep when Claude finishes" after this
RETRIES = 3               # tries again when something stops the Mac from falling asleep
RETRY_WAIT = 15           # seconds after a try before looking whether it worked
SETTLE = 6                # input this soon after a try doesn't count as somebody using the Mac
LATE = 120                # a sleep timer that passed while the Mac was asleep is dropped

CLAUDE_FILES = os.path.expanduser("~/.claude/projects")
IGNORED_BLOCKERS = {"powerd", "caffeinate", "WindowServer", "sharingd", "runningboardd",
                    "useractivityd", "coreaudiod", "bluetoothd", "apsd"}


def out(cmd, timeout=10):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


def seconds(etime):
    """ps etime ([[dd-]hh:]mm:ss) in seconds."""
    days, _, rest = etime.rpartition("-")
    total = 0
    for part in rest.split(":"):
        total = total * 60 + int(part)
    return total + int(days or 0) * 86400


class Mac:
    """Everything that touches the computer, so tests can replace it."""

    def __init__(self):
        self.proc = None
        self.flags = None

    def now(self):
        return time.time()

    def battery(self):
        text = out(["/usr/bin/pmset", "-g", "batt"])
        level = re.search(r"(\d+)%", text)
        return "Battery Power" in text, int(level.group(1)) if level else 100

    def idle(self):
        found = re.search(r'"HIDIdleTime" = (\d+)', out(["/usr/sbin/ioreg", "-c", "IOHIDSystem", "-d", "4"]))
        return int(found.group(1)) / 1e9 if found else 0

    def claude_working(self):
        """True while a Claude Code session on this Mac is busy.

        Looks only at when its files last changed and at running commands,
        never at what is in them.
        """
        limit = time.time() - CLAUDE_FRESH
        for folder, _, files in os.walk(CLAUDE_FILES):
            for name in files:
                if name.endswith(".jsonl"):
                    try:
                        if os.stat(os.path.join(folder, name)).st_mtime > limit:
                            return True
                    except OSError:
                        pass
        for line in out(["/bin/ps", "-Axo", "etime=,command="]).splitlines():
            if "/.claude/shell-snapshots/snapshot-" in line:
                try:
                    if seconds(line.split()[0]) < BACKGROUND_MAX:
                        return True
                except ValueError:
                    pass
        return False

    def blockers(self):
        names = re.findall(r"pid \d+\(([^)]+)\): \[\w+\] [\d:]+ (?:PreventUserIdleSystemSleep|NoIdleSleepAssertion|"
                           r"PreventUserIdleDisplaySleep|NoDisplaySleepAssertion|PreventSystemSleep)",
                           out(["/usr/bin/pmset", "-g", "assertions"]))
        return sorted(set(names) - IGNORED_BLOCKERS)

    def hold(self, flags):
        """flags: None, "-i" (Mac awake) or "-di" (Mac and screen awake)."""
        alive = self.proc is not None and self.proc.poll() is None
        if flags == self.flags and (alive or flags is None):
            return
        old = self.proc if alive else None
        self.proc = subprocess.Popen(["/usr/bin/caffeinate", flags, "-w", str(os.getpid())],
                                     stdin=subprocess.DEVNULL) if flags else None
        self.flags = flags
        if old:
            old.terminate()
            old.wait()

    def display(self):
        """The built-in screen: (library, id), or None with the lid closed."""
        try:
            cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
            ds = ctypes.CDLL("/System/Library/PrivateFrameworks/DisplayServices.framework/DisplayServices")
            ds.DisplayServicesSetBrightness.argtypes = [ctypes.c_uint32, ctypes.c_float]
            ds.DisplayServicesGetBrightness.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_float)]
            ids, count = (ctypes.c_uint32 * 8)(), ctypes.c_uint32()
            cg.CGGetOnlineDisplayList(8, ids, ctypes.byref(count))
            return next(((ds, i) for i in ids[:count.value] if cg.CGDisplayIsBuiltin(i)), None)
        except (OSError, AttributeError):
            return None

    def brightness(self):
        """Percent, or None when it can't be read."""
        found, value = self.display(), ctypes.c_float()
        if not found or found[0].DisplayServicesGetBrightness(found[1], ctypes.byref(value)):
            return None
        return round(value.value * 100)

    def set_brightness(self, percent):
        found = self.display()
        return bool(found) and found[0].DisplayServicesSetBrightness(found[1], percent / 100) == 0

    def notify(self, text):
        out(["/usr/bin/osascript", "-e", f'display notification "{text}" with title "Mac sleep"'])

    def sleep(self):
        out(["/usr/bin/pmset", "sleepnow"])

    def sleep_mark(self):
        """Changes when the Mac has really slept (the monotonic clock stands still meanwhile)."""
        return out(["/usr/sbin/sysctl", "-n", "kern.sleeptime"]), time.time() - time.monotonic()

    def slept_since(self, mark):
        now = self.sleep_mark()
        return now[0] != mark[0] or now[1] - mark[1] > 3

    def unlocked(self):
        return '"IOConsoleLocked" = No' in out(["/usr/sbin/ioreg", "-n", "Root", "-d", "1"])


class SleepControl:
    def __init__(self, mac, path, log, claude=False):
        self.mac, self.path, self.log, self.claude = mac, path, log, claude
        self.s = {"mode": "normal", "awake_limit": 0, "screen_on": False, "screen_limit": 2,
                  "sleep_after_claude": False, "mode_since": 0, "screen_on_since": 0,
                  "sleep_after_claude_since": 0, "sleep_at": 0, "warned": False,
                  "before_dark": None,  # brightness to go back to
                  "ended": []}          # switched off here, not yet in Home Assistant
        try:
            with open(path, encoding="utf-8") as handle:
                saved = json.load(handle)
            self.s.update({k: saved[k] for k in self.s if k in saved})
        except (OSError, ValueError, TypeError):
            pass
        self.saved = None
        self.last_busy = self.last_tick = mac.now()
        self.working = False
        self.tries = 0       # repeats of the current sleep request
        self.attempt = None  # (time, sleep mark) of a try whose result isn't known yet
        self.report = {}

    def save(self):
        text = json.dumps(self.s, sort_keys=True)
        if text != self.saved:
            with open(self.path + ".tmp", "w", encoding="utf-8") as handle:
                handle.write(text)
            os.replace(self.path + ".tmp", self.path)
            self.saved = text

    # ---- from Home Assistant

    def apply(self, settings):
        now, s = self.mac.now(), self.s
        for key in ("awake_limit", "screen_limit"):
            try:
                s[key] = min(24.0, max(0.0, float(settings[key])))
            except (KeyError, TypeError, ValueError):
                pass
        off = {"mode": "normal", "screen_on": False, "sleep_after_claude": False}
        allowed = {"mode": ("normal", "claude", "always"), "screen_on": (True, False),
                   "sleep_after_claude": (True, False)}
        for key, idle in off.items():
            value = settings.get(key)
            if value not in allowed[key]:
                continue
            if key in s["ended"]:  # wait until Home Assistant shows it off too
                if value != idle:
                    continue
                s["ended"].remove(key)
            if value == s[key]:
                continue
            self.log(f"{key}: {value}")
            s[key], s[key + "_since"], s["warned"] = value, now, False
            if key == "screen_on" and not value and s["before_dark"]:
                self.undark()
            if key == "sleep_after_claude" and value:
                self.last_busy = now  # always give at least the grace period

    def command(self, text):
        """True when the command was one of ours."""
        timer = re.fullmatch(r"sleep_in:(\d{1,4})", text)
        bright = re.fullmatch(r"brightness:(\d{1,3})", text)
        if timer and 1 <= int(timer.group(1)) <= 1440:
            self.s["sleep_at"], self.s["warned"] = self.mac.now() + int(timer.group(1)) * 60, False
            self.attempt = None
        elif text == "cancel_sleep":
            self.s["sleep_at"], self.s["warned"] = 0, False
            self.attempt = None
        elif bright and int(bright.group(1)) <= 100:
            self.set_bright(int(bright.group(1)))
        else:
            return False
        return True

    def set_bright(self, percent):
        before = self.mac.brightness()
        if before is not None and self.mac.set_brightness(percent):
            if percent:
                self.s["before_dark"] = None
            elif before:
                self.s["before_dark"] = before

    def undark(self):
        """Light the screen again, unless somebody already did on the Mac."""
        if self.mac.brightness() == 0:
            self.set_bright(self.s["before_dark"] or 50)
        self.s["before_dark"] = None

    def off(self, key):
        if key == "screen_on" and self.s["before_dark"]:
            self.undark()  # don't leave a black screen behind
        self.s[key] = "normal" if key == "mode" else False
        if key not in self.s["ended"]:
            self.s["ended"].append(key)

    # ---- falling asleep

    def sleep(self):
        self.attempt = (self.mac.now(), self.mac.sleep_mark())
        self.mac.sleep()

    def again(self, now, awake):
        """True when the last try was interrupted and nobody is using the Mac."""
        if not self.attempt or now - self.attempt[0] < RETRY_WAIT:
            return False
        (at, mark), self.attempt = self.attempt, None
        if self.mac.slept_since(mark) or now - at > LATE:
            return False
        if awake or self.s["screen_on"] or self.mac.unlocked() or self.mac.idle() < now - at - SETTLE:
            self.log("sleep interrupted: the Mac is in use or kept awake")
            return False
        if self.tries >= RETRIES:
            self.log(f"sleep interrupted: gave up after {RETRIES} more tries")
            return False
        self.tries += 1
        self.log(f"sleep interrupted: trying again ({self.tries} of {RETRIES})")
        return True

    # ---- every few seconds

    def tick(self):
        """Hold or release sleep. Returns True when it is time to sleep now."""
        now, s = self.mac.now(), self.s
        if now - self.last_tick > 90:  # the Mac was asleep: count the quiet time again
            self.last_busy = now
        self.last_tick = now

        self.working = self.claude and self.mac.claude_working()
        if self.working:
            self.last_busy = now
        claude = self.claude and now - self.last_busy < GRACE
        on_battery, level = self.mac.battery()
        low = on_battery and level < LOW_BATTERY

        if s["mode"] == "always" and s["awake_limit"] and now - s["mode_since"] >= s["awake_limit"] * 3600:
            self.log("Always awake: time limit reached")
            self.off("mode")
        if s["screen_on"] and (low or (s["screen_limit"] and now - s["screen_on_since"] >= s["screen_limit"] * 3600)):
            self.log("Keep screen on: " + ("battery low" if low else "time limit reached"))
            self.off("screen_on")
        if s["sleep_after_claude"] and now - s["sleep_after_claude_since"] > ARMED_MAX:
            self.off("sleep_after_claude")
        if s["sleep_at"] and now - s["sleep_at"] > LATE:
            s["sleep_at"] = 0

        # An armed "sleep when Claude finishes" also has to keep the Mac up until then.
        awake = not low and (s["mode"] == "always" or (claude and (s["mode"] == "claude" or s["sleep_after_claude"])))
        self.mac.hold("-di" if s["screen_on"] else "-i" if awake else None)

        due = bool(s["sleep_at"]) and now >= s["sleep_at"]
        finished = self.claude and s["sleep_after_claude"] and not claude and self.mac.idle() >= USER_IDLE
        if s["sleep_at"] and not s["warned"] and 0 < s["sleep_at"] - now <= 60:
            self.mac.notify("Going to sleep in one minute")
            s["warned"] = True
        if due or finished:
            self.log("sleeping: " + ("timer" if due else "Claude finished"))
            s["sleep_at"], s["warned"] = 0, False
            self.tries, self.attempt = 0, None
            if s["sleep_after_claude"]:
                self.off("sleep_after_claude")
        again = self.again(now, awake)

        if low and s["mode"] != "normal":
            status = "low_battery"
        elif s["screen_on"]:
            status = "screen"
        elif s["mode"] == "always":
            status = "always"
        elif awake:
            status = "claude"
        else:
            status = "normal"

        def until(key, limit):
            return int(s[key + "_since"] + s[limit] * 3600) if s[limit] else None
        next_try = self.attempt[0] + RETRY_WAIT if self.attempt else 0
        self.report = {
            "status": status, "claude": self.claude, "claude_working": self.working,
            "sleep_at": int(s["sleep_at"] or next_try) or None,
            "awake_until": until("mode", "awake_limit") if s["mode"] == "always" else None,
            "screen_until": until("screen_on", "screen_limit") if s["screen_on"] else None,
            "brightness": self.mac.brightness(), "other_apps": self.mac.blockers()}
        self.save()
        return due or finished or again
