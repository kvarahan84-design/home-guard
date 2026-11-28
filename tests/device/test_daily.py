"""The daily trigger: does it fire by itself, with the screen off and the app closed?"""
import re
import sys
import time
from pathlib import Path

from drive import *  # noqa: F403

SIM = {"id": "sim-1", "name": "Sim plug A", "model": "EP10", "host": "sim-1"}


def soon(minutes=2):
    hour, minute = map(int, adb("shell", "date", "+%H:%M").strip().split(":"))
    total = (hour * 60 + minute + minutes) % 1440
    return total // 60, total % 60


def alarm_set():
    """A pending alarm owned by the app. (Past alarms also linger in the dump's history.)"""
    pending = adb("shell", "dumpsys", "alarm")
    return re.search(r"Alarm\{\w+ type \d+ origWhen \d+ whenElapsed \d+ "
                     + re.escape(APP) + r"\}", pending) is not None


def fire(label, devices, expected, **options):
    hour, minute = soon()
    configure(devices, daily=True, hour=hour, minute=minute, **options)
    adb("logcat", "-c")
    before = last_time()
    launch()
    check(f"{label}: alarm registered", alarm_set())
    check(f"{label}: dashboard says daily on", on_page("Daily on"))
    adb("shell", "input", "keyevent", "KEYCODE_HOME")
    adb("shell", "am", "kill", APP)  # as if Android reclaimed the app
    adb("shell", "input", "keyevent", "KEYCODE_SLEEP")
    run = wait_for_run(before, 330)
    when = adb("shell", "date", "+%H:%M").strip()
    check(f"{label}: ran by itself", run["trigger"] == "daily", f"{run['trigger']} near {when}")
    check(f"{label}: outcome {expected}", run["outcome"] == expected, run["message"])
    check(f"{label}: next alarm set", alarm_set())
    check(f"{label}: no crash", not crashed())


def waits_for_plug_reboot():
    """A daily check that comes due during a plug reboot runs after it, not never."""
    hour, minute = soon()
    configure([device("a", "Lamp A", SIM, 150)], daily=True, hour=hour, minute=minute,
              simulate=True)
    adb("logcat", "-c")
    launch()
    before = last_time()
    tap("Reboot Sim plug A")
    tap("Reboot", wait=1)
    end = time.time() + 330
    while time.time() < end and len([r for r in history() if r["time"] > before]) < 2:
        time.sleep(5)
    done = [(r["trigger"], r["outcome"]) for r in history() if r["time"] > before]
    check("daily during a plug reboot: runs afterwards",
          done == [("daily", "no_reboot_needed"), ("one plug", "plug_rebooted")], done)
    check("daily during a plug reboot: no crash", not crashed())


def while_dozing():
    """Screen off, unplugged and in Android's light idle mode.

    Deep idle cannot be tested this way: Android refuses it while an alarm clock like
    ours is due within an hour (min_time_to_alarm).
    """
    try:
        adb("shell", "dumpsys", "battery", "unplug")
        hour, minute = soon()
        configure([device("a", "Lamp A", SIM)], daily=True, hour=hour, minute=minute,
                  simulate=True)
        adb("logcat", "-c")
        launch()
        before = last_time()
        adb("shell", "input", "keyevent", "KEYCODE_HOME")
        adb("shell", "input", "keyevent", "KEYCODE_SLEEP")
        forced = adb("shell", "dumpsys", "deviceidle", "force-idle", "light")
        check("dozing: device is idle", "forced in to light idle" in forced, forced.strip())
        run = wait_for_run(before, 330)
        check("dozing: daily check still runs", run["trigger"] == "daily", run["message"])
        check("dozing: no crash", not crashed())
    finally:
        adb("shell", "dumpsys", "deviceidle", "unforce")
        adb("shell", "dumpsys", "battery", "reset")


if __name__ == "__main__":
    with Preserve():
        if "dozing" in sys.argv[1:]:  # just that one scenario
            try:
                while_dozing()
            except Exception as error:
                check("dozing", False, f"{type(error).__name__}: {error}")
            finish()
        known = {p["name"]: p for p in found()}
        try:
            fire("daily simulated reboot", [device("a", "Lamp A", SIM)], "fixed",
                 band="fix", simulate=True)

            # The alarm must come back after the app is updated (as after a new version).
            hour, minute = soon(30)
            configure([device("a", "Lamp A", SIM)], daily=True, hour=hour, minute=minute,
                      simulate=True)
            launch()
            apk = Path(__file__).parents[2] / "app/build/outputs/apk/debug/app-debug.apk"
            adb("install", "-r", str(apk))
            time.sleep(8)
            check("after an app update: alarm set again", alarm_set())
            if EP10_NAME in known:
                spare = [device("ep10", "Lamp EP10", known[EP10_NAME])]
                fire("daily real band", spare, "no_reboot_needed", band="real")
                fire("daily with pretend band and real plug", spare, "skipped", band="fix")
            waits_for_plug_reboot()
            while_dozing()
            configure([device("a", "Lamp A", SIM)], daily=False, simulate=True)
            launch()
            check("daily off: dashboard says off", on_page("Daily off"))
            check("daily off: no alarm left", not alarm_set())
        except Exception as error:
            check("daily tests", False, f"{type(error).__name__}: {error}")
    finish()
