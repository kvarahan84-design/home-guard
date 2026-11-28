"""Drive Home Guard on an emulator or USB device. Shared by the device tests.

Never clears app data, so the TP-Link sign-in survives. Settings are backed up before
the tests and restored afterwards.

SAFETY: tests that switch real plugs refuse any plug not named in SPARE. Only list
plugs there that power nothing important.
"""
import html
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

sys.stdout.reconfigure(line_buffering=True)
OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)
ADB = os.environ.get("ADB") or os.path.join(
    os.environ["LOCALAPPDATA"], "Android", "Sdk", "platform-tools", "adb.exe")
APP = "com.bandwatcher.app"
# Your spare plugs' names go in this file (not committed) or in the environment.
# With neither, SPARE is empty and no real plug can be switched.
_LOCAL = Path(__file__).with_name("spare_plugs.local.json")
_names = json.loads(_LOCAL.read_text(encoding="utf-8")) if _LOCAL.exists() else {}
SPARE = set(os.environ["SPARE_PLUGS"].split(",") if os.environ.get("SPARE_PLUGS")
            else _names.get("spare", []))
EP10_NAME = os.environ.get("EP10_PLUG") or _names.get("ep10", "Spare EP10")
KP125M_NAME = os.environ.get("KP125M_PLUG") or _names.get("kp125m", "Spare KP125M")


def adb(*args, stdin=None, check=True):
    done = subprocess.run([ADB, *args], capture_output=True, input=stdin, check=False)
    if check and done.returncode != 0:
        raise RuntimeError(f"adb {args}: {done.stderr.decode(errors='replace')}")
    return done.stdout.decode("utf-8", errors="replace")


# ---- saved data ------------------------------------------------------------------

def prefs(name):
    text = adb("shell", "run-as", APP, "cat", f"shared_prefs/{name}.xml", check=False)
    if "<map" not in text:
        return {}
    return {e.get("name"): e.text for e in ET.fromstring(text.encode()).findall("string")}


def write_prefs(name, values):
    body = "".join(f'<string name="{k}">{html.escape(v)}</string>' for k, v in values.items())
    xml = f"<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map>{body}</map>\n"
    adb("shell", f"run-as {APP} sh -c 'cat > shared_prefs/{name}.xml'", stdin=xml.encode())


def stop_app():
    adb("shell", "am", "force-stop", APP)


class Preserve:
    """Put the user's settings and run history back when the tests finish."""

    def __enter__(self):
        stop_app()
        self.saved = {name: prefs(name) for name in ("settings", "history")}
        return self

    def __exit__(self, *exc):
        stop_app()
        for name, values in self.saved.items():
            write_prefs(name, values)


def found():
    return json.loads(prefs("settings").get("found", "[]"))


def saved_settings():
    return json.loads(prefs("settings").get("json", "{}"))


def history():
    return json.loads(prefs("history").get("runs", "[]"))


def device(key, name, plug, delay=30, enabled=True):
    plug = plug or {}
    return {"key": key, "name": name, "delay": delay, "enabled": enabled,
            "plugId": plug.get("id", ""), "plugName": plug.get("name", ""),
            "model": plug.get("model", ""), "host": plug.get("host", "")}


def configure(devices, band="real", simulate=False, retries=0, recheck=1,
              daily=False, hour=6, minute=30, cameras=()):
    if not simulate:
        used = {d["plugName"] for d in devices if d["plugId"]}
        assert used <= SPARE, f"refusing to use non-spare plugs: {used - SPARE}"
    settings = {"daily": daily, "hour": hour, "minute": minute, "retries": retries,
                "recheckMinutes": str(recheck), "recheck_minutes": recheck,
                "test_band": band, "simulate": simulate, "devices": devices,
                "cameras": list(cameras)}
    stop_app()
    write_prefs("settings", {"json": json.dumps(settings),
                             "found": prefs("settings").get("found", "[]")})


# ---- screen ----------------------------------------------------------------------

def launch(wait=6):
    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
    adb("shell", "wm", "dismiss-keyguard", check=False)
    adb("shell", "am", "start", "-n", f"{APP}/.MainActivity")
    time.sleep(wait)


def size():
    return tuple(map(int, re.findall(r"\d+", adb("shell", "wm", "size"))[-2:]))


def nodes():
    for _ in range(3):
        adb("shell", "uiautomator", "dump", "/sdcard/ui.xml", check=False)
        text = adb("exec-out", "cat", "/sdcard/ui.xml", check=False)
        if "<hierarchy" in text:
            return list(ET.fromstring(text.encode()).iter("node"))
        time.sleep(1)
    return []


def texts():
    return [n.get("text") for n in nodes() if n.get("text")]


def swipe(down=True):
    """down=True moves further down the page."""
    width, height = size()
    start, end = (0.72, 0.42) if down else (0.35, 0.85)
    adb("shell", "input", "swipe", str(width // 2), str(int(height * start)),
        str(width // 2), str(int(height * end)), "300")
    time.sleep(0.8)


def to_top():
    for _ in range(5):
        swipe(down=False)


def find(label, scrolls=9):
    height = size()[1]
    for attempt in range(scrolls * 2):
        for n in nodes():
            if label in (n.get("text"), n.get("content-desc")):
                x1, y1, x2, y2 = map(int, re.findall(r"\d+", n.get("bounds")))
                if y2 - y1 >= 20 and y2 <= height * 0.96:
                    return (x1 + x2) // 2, (y1 + y2) // 2
        swipe(down=attempt < scrolls)  # look further down first, then back up
    raise AssertionError(f"not on screen: {label}; saw {texts()}")


def on_page(label):
    """Is the text anywhere on this scrolling page? Returns to the top afterwards."""
    try:
        find(label, scrolls=5)
        return True
    except AssertionError:
        return False
    finally:
        to_top()


def tap(label, wait=1.5):
    x, y = find(label)
    adb("shell", "input", "tap", str(x), str(y))
    time.sleep(wait)


def type_text(text):
    adb("shell", "input", "text", text.replace(" ", "%s"))
    time.sleep(1)


def snap(name):
    adb("shell", "screencap", "-p", "/sdcard/s.png")
    adb("pull", "/sdcard/s.png", str(OUT / f"{name}.png"))


# ---- runs and results ------------------------------------------------------------

def last_time():
    runs = history()
    return runs[0]["time"] if runs else 0


def wait_for_run(after, timeout):
    """Wait until a history entry newer than the given millisecond time appears."""
    end = time.time() + timeout
    while time.time() < end:
        runs = history()
        if runs and runs[0]["time"] > after:
            return runs[0]
        time.sleep(4)
    raise AssertionError("run did not finish in time")


def crashed():
    log = adb("logcat", "-d", "-s", "AndroidRuntime:E", "BandWatcher:E")
    return "FATAL" in log or "run failed" in log


def plug_states():
    """Search from the app, then return {plug name: powered?}: an independent check."""
    stop_app()
    old = prefs("settings")
    write_prefs("settings", {k: v for k, v in old.items() if k != "found"})
    launch()
    tap("Settings")
    tap("Find plugs", wait=3)
    end = time.time() + 90
    while time.time() < end and not found():
        time.sleep(3)
    states = {p["name"]: p.get("on") for p in found()}
    if not states:
        write_prefs("settings", old)
    stop_app()
    return states


results = []


def check(label, condition, detail=""):
    results.append((label, bool(condition)))
    print(("PASS " if condition else "FAIL ") + label, detail)


def finish():
    failed = [label for label, ok in results if not ok]
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed", failed or "")
    sys.exit(1 if failed else 0)
