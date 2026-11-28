"""Real reboots through the app using ONLY the spare plugs (see drive.SPARE).

Needs: sign-in done in the app, and "Find plugs" run once. The spare plugs switch off
and on many times. Stops at the first unexpected error.
"""
import re
import sys
import time

from drive import *  # noqa: F403

known = {p["name"]: p for p in found()}
missing = {EP10_NAME, KP125M_NAME} - set(known)
if missing:
    sys.exit(f"Spare plugs not in the app's list: {missing}. Run Find plugs in the app.")
EP10, KP = known[EP10_NAME], known[KP125M_NAME]
OFF, BACK = "Off, timer running", "Back on"


def lamps(ep10=True, kp=True):
    chosen = []
    if ep10:
        chosen.append(device("ep10", "Lamp EP10", EP10, 30))
    if kp:
        chosen.append(device("kp", "Lamp KP125M", KP, 45))
    return chosen


def watch(label, devices, expected, band="fix", retries=0, timeout=240, during=None):
    configure(devices, band=band, retries=retries)
    adb("logcat", "-c")
    launch()
    before, started = last_time(), time.time()
    tap("Check band now")
    tap("Check", wait=1)
    if during:
        during()
    seen, pictured = set(), False
    end = time.time() + timeout
    while time.time() < end and last_time() == before:
        screen = texts()
        seen |= {s for s in (OFF, "Sent, now unreachable", BACK) if s in screen}
        if OFF in screen and not pictured:
            snap(f"real-{label}")
            pictured = True
        time.sleep(3)
    run = wait_for_run(before, 20)
    took = time.time() - started
    time.sleep(2)
    final = texts()
    snap(f"real-{label}-end")
    check(f"{label}: outcome {expected}", run["outcome"] == expected,
          f"got {run['outcome']} after {took:.0f}s: {run['message']}")
    check(f"{label}: no plug trouble reported", "Check:" not in run["message"], run["message"])
    if expected in ("fixed", "still_wrong_band") and not during:
        enabled = sum(d["enabled"] for d in devices)
        check(f"{label}: saw plugs off with timer running", OFF in seen, seen)
        check(f"{label}: every plug ends Back on",
              final.count(BACK) == enabled and OFF not in final, final)
    check(f"{label}: no crash", not crashed())
    return run, took, seen


def quiet_paths():
    for label, band, expected in (("real-n41", "real", "no_reboot_needed"),
                                  ("silent", "silent", "gateway_unreachable")):
        _, _, seen = watch(label, lamps(), expected, band=band, timeout=90)
        check(f"{label}: no plug switched", not seen, seen)


def one_ep10():
    _, took, _ = watch("one-ep10", lamps(kp=False), "fixed")
    check("one-ep10: took at least delay plus recheck", took >= 90, f"{took:.0f}s")


def one_kp125m():
    watch("one-kp125m", lamps(ep10=False), "fixed")


def both():
    watch("both", lamps(), "fixed")
    lines = adb("logcat", "-d")
    sends = re.findall(r"bandwatch: (\S+) sent at ([\d.]+), (answered|no answer) after (\d+) ms",
                       lines)
    for model, _, reply, took in sends:
        print(f"    {model}: {reply} after {took} ms")
    check("both: one command to each plug", len(sends) == 2, len(sends))
    if len(sends) == 2:
        apart = abs(float(sends[0][1]) - float(sends[1][1])) * 1000
        answered = min(int(s[3]) for s in sends)
        check("both: commands sent together", apart < 100, f"{apart:.0f} ms apart")
        check("both: second sent before the first was answered", apart < answered,
              f"{apart:.0f} ms apart, quickest answer {answered} ms")


def both_reversed():
    watch("reversed", list(reversed(lamps())), "fixed")


def moved_address():
    devices = lamps(kp=False)
    devices[0]["host"] = EP10["host"].rsplit(".", 1)[0] + ".250"  # a stale address
    watch("moved-ip", devices, "fixed")
    saved = saved_settings()["devices"][0]["host"]
    check("moved-ip: new address remembered", saved == EP10["host"], saved)


def disabled_device():
    devices = lamps()
    devices[1]["enabled"] = False
    watch("disabled", devices, "fixed")
    check("disabled: run screen leaves it out", KP125M_NAME not in texts())


def unknown_plug_aborts():
    ghost = dict(KP, id="not-a-real-id", host=KP["host"].rsplit(".", 1)[0] + ".251")
    devices = lamps(kp=False) + [device("ghost", "Ghost", ghost, 30)]
    _, _, seen = watch("unknown-plug", devices, "plugs_not_ready", timeout=150)
    check("unknown-plug: nothing was switched off", OFF not in seen, seen)



def back_to_back():
    for number in (1, 2, 3):  # timers are reused or replaced each time
        watch(f"repeat-{number}", lamps(), "fixed")


def screen_off():
    def sleep_screen():
        adb("shell", "input", "keyevent", "KEYCODE_HOME")
        adb("shell", "input", "keyevent", "KEYCODE_SLEEP")
        time.sleep(100)
        launch()

    watch("screen-off", lamps(), "fixed", during=sleep_screen)


def app_killed_mid_run():
    """The plugs must come back even if the app dies right after switching them off."""
    configure(lamps(), band="fix")
    launch()
    tap("Check band now")
    tap("Check", wait=1)
    end = time.time() + 60
    while time.time() < end and texts().count(OFF) < 2:
        time.sleep(1)
    off = texts().count(OFF)
    killed_after = last_time()
    stop_app()
    check("app-killed: both were off when the app was killed", off == 2, off)
    time.sleep(60)
    launch()
    newest = history()[0] if history() else {}
    check("app-killed: history says the run was cut off",
          newest.get("outcome") == "interrupted" and newest.get("time", 0) > killed_after,
          newest.get("message"))
    states = plug_states()
    check("app-killed: both plugs turned themselves on",
          states.get(EP10_NAME) is True and states.get(KP125M_NAME) is True,
          {k: states.get(k) for k in (EP10_NAME, KP125M_NAME)})


def retry():
    run, _, _ = watch("retry", lamps(), "still_wrong_band", band="stuck", retries=1,
                      timeout=330)
    check("retry: two reboots", "2 reboot" in run["message"], run["message"])


def plug_reboots(label, buttons, runs, commands, back_on):
    """Press dashboard buttons, watch the countdowns, and wait for the runs to finish."""
    configure(lamps(), band="real")
    adb("logcat", "-c")
    launch()
    before = last_time()
    for button in buttons:
        tap(button)
        tap("Reboot", wait=1)
    counting, end = 0, time.time() + 240
    while time.time() < end and len([r for r in history() if r["time"] > before]) < runs:
        counting = max(counting, sum(t.startswith("Back in") for t in texts()))
        time.sleep(3)
    time.sleep(2)
    done = [r for r in history() if r["time"] > before]
    final = texts()
    snap(f"real-{label}")
    check(f"{label}: {runs} finished well",
          [r["outcome"] for r in done] == ["plug_rebooted"] * runs,
          [r["message"] for r in done])
    check(f"{label}: {back_on} counting down together", counting == back_on, counting)
    check(f"{label}: {back_on} back on, the rest untouched", final.count(BACK) == back_on, final)
    sends = re.findall(r"bandwatch: (\S+) sent at ([\d.]+)", adb("logcat", "-d"))
    check(f"{label}: {commands} command(s) sent", len(sends) == commands, sends)
    check(f"{label}: no crash", not crashed())
    return sends


def one_plug_button():
    """The Reboot button beside a plug switches that plug and no other."""
    for chosen in (EP10_NAME, KP125M_NAME):
        label = f"button-{chosen}".replace(" ", "-")
        plug_reboots(label, [f"Reboot {chosen}"], runs=1, commands=1, back_on=1)


def two_buttons_side_by_side():
    plug_reboots("side-by-side", [f"Reboot {EP10_NAME}", f"Reboot {KP125M_NAME}"],
                 runs=2, commands=2, back_on=2)


def reboot_all_button():
    sends = plug_reboots("reboot-all", ["Reboot all"], runs=1, commands=2, back_on=2)
    if len(sends) == 2:
        apart = abs(float(sends[0][1]) - float(sends[1][1])) * 1000
        check("reboot-all: commands sent together", apart < 100, f"{apart:.0f} ms apart")


def final_state():
    states = plug_states()
    check("end: both spare plugs are on",
          states.get(EP10_NAME) is True and states.get(KP125M_NAME) is True,
          {k: states.get(k) for k in (EP10_NAME, KP125M_NAME)})


STEPS = [quiet_paths, one_ep10, one_kp125m, both, both_reversed, moved_address,
         disabled_device, unknown_plug_aborts, back_to_back, screen_off, app_killed_mid_run,
         retry, one_plug_button, two_buttons_side_by_side, reboot_all_button, final_state]

if __name__ == "__main__":
    wanted = sys.argv[1:]
    with Preserve():
        for step in STEPS:
            if wanted and step.__name__ not in wanted:
                continue
            print(f"--- {step.__name__}")
            try:
                step()
            except Exception as error:
                check(step.__name__, False, f"{type(error).__name__}: {error}")
                break  # stop rather than keep switching plugs after something unexpected
    finish()
