#!/usr/bin/python3
"""Mac Sleep Control, the part that runs on the Mac.

Every 10 seconds it sends its state to Home Assistant and gets the switches and
button presses back. Both directions are signed (see protocol.py).

  helper.py              run (launchd does this)
  helper.py pair         read a pairing code and save the settings
  helper.py check        send one message and say whether pairing works
"""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

import protocol
import sleepctl

VERSION = "0.1.0"
DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(DIR, "config.json")
LOG = os.path.join(DIR, "helper.log")
EVERY = 10
out = sleepctl.out


def log(text):
    print(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), text, flush=True)


class Refused(Exception):
    """Home Assistant answered, but not as the one this Mac is paired with."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Link:
    """Signed messages to Home Assistant."""

    def __init__(self, config):
        self.url = f"{config['u']}/api/webhook/{config['w']}"
        self.key = config["k"]
        self.offset = 0.0  # Home Assistant's clock minus this one
        self.open = urllib.request.build_opener(NoRedirect).open

    def send(self, message, timeout=10):
        body = json.dumps(message)
        for _ in range(2):
            stamp = f"{time.time() + self.offset:.3f}"
            request = urllib.request.Request(self.url, data=body.encode(), method="POST", headers={
                "Content-Type": "application/json",
                "User-Agent": f"Mozilla/5.0 (Macintosh) mac-sleep-control/{VERSION}",
                "X-Msc-Time": stamp, "X-Msc-Signature": protocol.sign(self.key, "mac", stamp, body)})
            try:
                with self.open(request, timeout=timeout) as reply:
                    text = reply.read(100_000).decode()
                    signature = reply.headers.get("X-Msc-Signature", "")
            except urllib.error.HTTPError as error:
                if error.code == 403:
                    raise Refused("the pairing code doesn't match") from None
                raise
            if not signature:
                raise Refused("this Mac isn't known there (removed, or Home Assistant is still starting)")
            if not protocol.verify(self.key, signature, "ha", stamp, text):
                raise Refused("the answer had a wrong signature")
            answer = json.loads(text)
            if answer.get("error") != "clock":
                return answer
            self.offset = float(answer["time"]) - time.time()
        raise Refused("the clocks of the Mac and Home Assistant differ too much")


# ---- readings

def number(pattern, text):
    found = re.search(pattern, text)
    return int(found.group(1)) if found else None


def readings():
    r = {}
    battery = out(["/usr/sbin/ioreg", "-rn", "AppleSmartBattery"])
    full, design = number(r'"AppleRawMaxCapacity" ?= ?(\d+)', battery), number(r'"DesignCapacity" ?= ?(\d+)', battery)
    if full and design:
        r["battery_health"] = min(100, round(100 * full / design))
    power = number(r'"SystemPowerIn" ?= ?(\d+)', battery)
    if power is not None:
        r["power_draw"] = round(power / 1000, 1)
    level = re.search(r"(\d+)%; ([^;]+);", out(["/usr/bin/pmset", "-g", "batt"]))
    if level:
        words = {"charging": "charging", "finishing charge": "charging", "discharging": "on_battery", "charged": "full"}
        r["battery_level"] = int(level.group(1))
        r["battery_state"] = words.get(level.group(2).strip(), "not_charging")
    total = sum(float(x.replace(",", ".")) for x in out(["/bin/ps", "-A", "-o", "%cpu="]).split())
    r["cpu_usage"] = round(min(100, total / (os.cpu_count() or 1)))
    free = number(r"free percentage: (\d+)%", out(["/usr/bin/memory_pressure"]))
    if free is not None:
        r["memory_used"] = 100 - free
    try:
        r["storage_free"] = round(shutil.disk_usage("/System/Volumes/Data").free / 1e9)
    except OSError:
        pass
    r["started"] = number(r"sec = (\d+)", out(["/usr/sbin/sysctl", "-n", "kern.boottime"]))
    return r


def about():
    return {"model": out(["/usr/sbin/sysctl", "-n", "hw.model"]).strip(),
            "macos": "macOS " + out(["/usr/bin/sw_vers", "-productVersion"]).strip(), "helper": VERSION}


# ---- actions

def act(text):
    script = ["/usr/bin/osascript", "-e"]
    if text == "lock":
        out(["/usr/bin/pmset", "displaysleepnow"])
    elif text == "sound":
        volume = out([*script, "output volume of (get volume settings)"]).strip()
        muted = out([*script, "output muted of (get volume settings)"]).strip()
        out([*script, "set volume output volume 100 without output muted"])
        for _ in range(3):
            out(["/usr/bin/afplay", "/System/Library/Sounds/Sosumi.aiff"])
        if volume.isdigit():
            out([*script, f"set volume output volume {volume} output muted {muted or 'false'}"])
    elif text == "restart":
        out([*script, 'tell application "loginwindow" to «event aevtrrst»'])
    elif text == "shutdown":
        out([*script, 'tell application "loginwindow" to «event aevtrsdn»'])


class Helper:
    def __init__(self, config, link, control):
        self.config, self.link, self.control = config, link, control
        self.power = bool(config.get("allow_power"))
        self.revision, self.last_id = -1, 0
        self.state, self.next_readings = {**about(), "allow_power": self.power}, 0

    def exchange(self, sleeping=False):
        """Send the state, apply the answer. Returns the commands to run."""
        if time.time() >= self.next_readings:
            self.state.update(readings())
            self.next_readings = time.time() + 60
        ended = {key: True for key in self.control.s["ended"]}
        answer = self.link.send({"state": {**self.state, **self.control.report}, "ended": ended,
                                 "revision": self.revision, "sleeping": sleeping}, 5 if sleeping else 10)
        self.revision = answer["revision"]
        self.control.apply(answer["settings"])
        fresh = [c for c in answer["commands"] if c["id"] > self.last_id]
        if fresh:
            self.last_id = max(c["id"] for c in fresh)
        return [c["do"] for c in fresh]

    def sleep(self):
        self.control.mac.hold(None)
        try:
            for text in self.exchange(sleeping=True):
                if text == "cancel_sleep":
                    log("sleep cancelled")
                    return
        except Exception as error:
            log(f"could not tell Home Assistant before sleeping: {error}")
        self.control.sleep()

    def run(self, text):
        if self.control.command(text):
            log("command: " + text)
        elif text == "sleep":
            log("command: sleep")
            self.control.tries = 0
            self.sleep()
        elif text in ("restart", "shutdown") and not self.power:
            log(f"{text} refused: not allowed on this Mac")
        elif text in ("lock", "sound", "restart", "shutdown"):
            log("command: " + text)
            if text == "lock" and self.control.s["screen_on"]:
                self.control.off("screen_on")
                self.control.tick()
            act(text)
        else:
            log("unknown command ignored")

    def loop(self):
        wait, next_try, problem = EVERY, 0, None
        while True:
            again = False
            try:
                if time.time() >= next_try:
                    before = json.dumps(self.control.s, sort_keys=True)
                    commands = self.exchange()
                    for text in commands:
                        self.run(text)
                    # Show the result of a change straight away, not 10 seconds later.
                    again = bool(commands) or before != json.dumps(self.control.s, sort_keys=True)
                    if problem:
                        log("connected again")
                    wait, problem = EVERY, None
            except Exception as error:
                if str(error) != problem:
                    problem = str(error)
                    log(f"Home Assistant: {problem}")
                wait = 300 if isinstance(error, Refused) and "code" in problem else min(wait * 2, 60)
                next_try = time.time() + wait
            # The sleep rules run every round, also while Home Assistant is unreachable.
            try:
                if self.control.tick():
                    self.sleep()
                    self.control.last_tick = 0
            except Exception as error:
                log(f"error: {error!r}")
            time.sleep(1 if again else EVERY)


def unpack(code):
    """The settings inside a pairing code, or None."""
    code = "".join(code.split())
    try:
        data = json.loads(base64.urlsafe_b64decode(code + "=" * (-len(code) % 4)))
        if data["v"] == 1 and re.match(r"https?://[^/\s]+", data["u"]) and re.fullmatch(r"[\w-]{20,}", data["w"]) \
                and len(data["k"]) >= 32:
            return {k: data[k] for k in ("u", "w", "k")}
    except (ValueError, KeyError, TypeError):
        pass
    return None


def ask(question):
    return input(question + " [y/N] ").strip().lower() in ("y", "yes")


def pair():
    old = {}
    try:
        with open(CONFIG, encoding="utf-8") as handle:
            old = json.load(handle)
    except (OSError, ValueError):
        pass
    print("In Home Assistant: Settings > Devices & services > Add integration > Mac Sleep Control.")
    code = input("Paste the pairing code" + (" (Return keeps the current one)" if old else "") + ": ")
    config = {k: old[k] for k in ("u", "w", "k")} if old and not code.strip() else unpack(code)
    if not config:
        sys.exit("That isn't a complete pairing code. Copy all of it and try again.")
    config["claude"] = ask("Do you use Claude Code on this Mac, and may this check when it is working?")
    config["allow_power"] = ask("May Home Assistant restart and shut down this Mac?")
    handle = os.open(CONFIG + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        json.dump(config, file)
    os.replace(CONFIG + ".tmp", CONFIG)


def main():
    if sys.argv[1:] == ["pair"]:
        return pair()
    try:
        with open(CONFIG, encoding="utf-8") as handle:
            config = json.load(handle)
        link = Link(config)
    except (OSError, ValueError, KeyError):
        log("Not paired. Run install.sh again.")
        return None  # a clean exit, so launchd doesn't start it over and over
    if sys.argv[1:] == ["check"]:
        try:
            link.send({"state": about()})
            print("Connected to Home Assistant.")
        except Exception as error:
            sys.exit(f"Could not connect: {error}")
        return None
    try:
        if os.path.getsize(LOG) > 1_000_000:
            os.truncate(LOG, 0)
    except OSError:
        pass
    log(f"started, version {VERSION}")
    control = sleepctl.SleepControl(sleepctl.Mac(), os.path.join(DIR, "sleep.json"), log, bool(config.get("claude")))
    control.tick()
    Helper(config, link, control).loop()


if __name__ == "__main__":
    main()
