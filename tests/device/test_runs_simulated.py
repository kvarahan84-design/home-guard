"""Every run outcome through the real app, using simulated plugs (nothing is switched)."""
import sys
import time

from drive import *  # noqa: F403

SIM = {i: {"id": f"sim-{i}", "name": n, "model": m, "host": f"sim-{i}"} for i, n, m in [
    (1, "Sim plug A", "EP10"), (2, "Sim plug B", "KP125M"),
    (5, "Sim broken plug", "EP10"), (6, "Sim missing plug", "KP125M")]}
A, B = SIM[1], SIM[2]
TWO = [device("a", "Lamp A", A, 30), device("b", "Lamp B", B, 35)]


def start(devices, band, retries=0):
    configure(devices, band=band, simulate=True, retries=retries)
    adb("logcat", "-c")
    launch()
    before = last_time()
    tap("Check band now")
    tap("Check", wait=1)
    return before


def scenario(label, devices, expected, band, timeout, retries=0, attempts=None):
    before = start(devices, band, retries)
    run = wait_for_run(before, timeout)
    time.sleep(2)
    shown = " | ".join(texts())
    snap(f"sim-{expected}")
    check(f"{label}: outcome {expected}", run["outcome"] == expected,
          f"got {run['outcome']}: {run['message']}")
    check(f"{label}: message shown on screen", run["message"] in shown)
    if attempts:
        check(f"{label}: attempt {attempts} of {attempts} on screen",
              f"Attempt {attempts} of {attempts}" in shown, shown[:200])
    check(f"{label}: no crash", not crashed())


def one_plug():
    configure(TWO, band="silent", simulate=True)  # the band must not matter
    adb("logcat", "-c")
    launch()
    before = last_time()
    tap("Reboot Sim plug B")
    shown = " ".join(texts())
    check("one plug: asks first, naming it", "Reboot Sim plug B?" in shown, shown[-200:])
    tap("Cancel")
    check("one plug: cancel starts nothing", last_time() == before)
    tap("Reboot Sim plug B")
    tap("Reboot", wait=1)
    check("one plug: dashboard counts down", any(t.startswith("Back in") for t in texts()),
          texts())
    run = wait_for_run(before, 150)
    time.sleep(2)
    final = texts()
    snap("sim-one-plug")
    check("one plug: outcome", run["outcome"] == "plug_rebooted", run["message"])
    check("one plug: recorded as one plug", run["trigger"] == "one plug", run["trigger"])
    check("one plug: one plug back on, the other untouched", final.count("Back on") == 1, final)
    check("one plug: result listed under Recent runs at once", on_page(run["message"]))
    check("one plug: no crash", not crashed())


def runs_after(moment):
    return [r for r in history() if r["time"] > moment]


def two_plugs_side_by_side():
    configure(TWO, band="silent", simulate=True)
    adb("logcat", "-c")
    launch()
    before = last_time()
    for name in ("Sim plug A", "Sim plug B"):
        tap(f"Reboot {name}")
        tap("Reboot", wait=1)
    shown = texts()
    check("two plugs: both count down at once",
          sum(t.startswith("Back in") for t in shown) == 2, shown)
    snap("sim-two-plugs")
    end = time.time() + 180
    while time.time() < end and len(runs_after(before)) < 2:
        time.sleep(4)
    done = runs_after(before)
    check("two plugs: both finish", [r["outcome"] for r in done] == ["plug_rebooted"] * 2,
          [r["message"] for r in done])
    time.sleep(2)
    check("two plugs: both back on", texts().count("Back on") == 2, texts())
    check("two plugs: no crash", not crashed())


def reboot_all():
    configure(TWO, band="silent", simulate=True)
    adb("logcat", "-c")
    launch()
    before = last_time()
    tap("Reboot all")
    shown = " ".join(texts())
    check("reboot all: confirmation lists both",
          "Sim plug A" in shown and "Sim plug B" in shown, shown[-250:])
    tap("Reboot", wait=1)
    run = wait_for_run(before, 180)
    time.sleep(2)
    check("reboot all: outcome", run["outcome"] == "plug_rebooted", run["message"])
    check("reboot all: recorded", run["trigger"] == "reboot all", run["trigger"])
    check("reboot all: both back on", texts().count("Back on") == 2, texts())
    check("reboot all: no crash", not crashed())


def second_start_is_ignored():
    before = start(TWO, "fix")
    time.sleep(4)
    tap("Back")
    check("while running: dashboard offers the progress screen",
          "Show run in progress" in texts() or find("Show run in progress") is not None)
    tap("Reboot Sim plug A")
    check("while running: plug buttons are off", "Reboot Sim plug A?" not in texts())
    tap("Reboot all")
    check("while running: Reboot all is off", "Reboot all plugs?" not in texts())
    to_top()
    tap("Settings")
    tap("Find plugs")
    check("while running: Find plugs waits",
          on_page("Wait until the run in progress finishes."))
    wait_for_run(before, 200)
    time.sleep(8)
    check("while running: no second run", len(runs_after(before)) == 1, len(runs_after(before)))


def survives_background():
    before = start(TWO, "fix")
    adb("shell", "input", "keyevent", "KEYCODE_HOME")
    adb("shell", "input", "keyevent", "KEYCODE_SLEEP")
    run = wait_for_run(before, 220)
    check("screen off: run still finishes", run["outcome"] == "fixed", run["message"])
    launch()


PLAN = {
    "no_reboot_needed": lambda: scenario("real n41 band", TWO, "no_reboot_needed", "real", 60),
    "gateway_unreachable": lambda: (
        scenario("silent gateway", TWO, "gateway_unreachable", "silent", 90),
        check("silent gateway: devices shown as not switched",
              texts().count("Not switched") == 2, texts())),
    "setup_needed": lambda: (
        scenario("no plug chosen", [device("a", "Lamp A", None)], "setup_needed", "fix", 40),
        scenario("same plug twice", [device("a", "Lamp A", A), device("b", "Lamp B", A)],
                 "setup_needed", "fix", 40),
        scenario("everything switched off in app",
                 [device("a", "Lamp A", A, enabled=False)], "setup_needed", "fix", 40)),
    "plugs_not_ready": lambda: scenario(
        "missing plug", [device("a", "Lamp A", A), device("m", "Lamp M", SIM[6])],
        "plugs_not_ready", "fix", 40),
    "reboot_failed": lambda: (
        scenario("only plug refuses", [device("x", "Lamp X", SIM[5])],
                 "reboot_failed", "fix", 40),
        # The refusing plug is first: the other must still get its command and be checked.
        scenario("one plug of two refuses",
                 [device("x", "Lamp X", SIM[5]), device("a", "Lamp A", A)],
                 "reboot_failed", "fix", 200),
        check("one plug of two refuses: screen shows both results",
              {"Did not accept", "Back on"} <= set(texts()), texts())),
    "fixed": lambda: scenario("reboot fixes band", TWO, "fixed", "fix", 200),
    "still_wrong_band": lambda: scenario(
        "retry then give up", TWO, "still_wrong_band", "stuck", 320, retries=1, attempts=2),
    "one_plug": one_plug,
    "two_plugs": two_plugs_side_by_side,
    "reboot_all": reboot_all,
    "second_start": second_start_is_ignored,
    "background": survives_background,
}

if __name__ == "__main__":
    wanted = sys.argv[1:] or list(PLAN)
    with Preserve():
        for name in wanted:
            print(f"--- {name}")
            try:
                PLAN[name]()
            except Exception as error:
                check(name, False, f"{type(error).__name__}: {error}")
    finish()
