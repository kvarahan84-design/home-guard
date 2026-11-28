"""Start to finish by tapping only: add a plug, reboot, add another, remove one, remove all.

Switches ONLY the spare plugs (see drive.SPARE). Needs sign-in and "Find plugs" done.
"""
import json
import sys
import time

from drive import *  # noqa: F403

OFF, BACK = "Off, timer running", "Back on"


def retype(label, text):
    """Replace the contents of the field found by this label or value."""
    tap(label)
    adb("shell", "input", "keyevent", "123")  # end of the text
    adb("shell", "input", "keyevent", "67", "67", "67")  # delete up to three characters
    type_text(text)


def add_device(name, plug, seconds):
    check_plug = plug["name"] in SPARE
    assert check_plug, f"refusing to choose non-spare plug {plug['name']}"
    tap("Add device")
    tap(f"{plug['name']} ({plug['model']})")
    retype("Turn back on after (seconds)", str(seconds))
    tap("What's plugged in (optional)")
    type_text(name)
    tap("Done")


def assigned():
    return {d["name"]: d["plugName"] for d in saved_settings()["devices"]}


def run_check(label, expected, names=()):
    """Press Check band now, watch the run screen, and report what it showed."""
    # Last line of defence: nothing but spare plugs may be assigned when a run starts.
    used = {p for p in assigned().values() if p}
    assert used <= SPARE, f"refusing to run with non-spare plugs: {used - SPARE}"
    to_top()
    before = last_time()
    tap("Check band now")
    shown = " ".join(texts())
    check(f"{label}: confirmation names exactly the chosen devices",
          all(n in shown for n in names), shown[-200:])
    if not names:
        check(f"{label}: confirmation says nothing will be switched",
              "nothing will be switched" in shown, shown[-200:])
    tap("Check", wait=1)
    seen_off, end = set(), time.time() + 240
    while time.time() < end and last_time() == before:
        screen = texts()
        if OFF in screen:
            seen_off.add(screen.count(OFF))
        time.sleep(3)
    run = wait_for_run(before, 20)
    time.sleep(2)
    final = texts()
    snap(f"flow-{label.replace(' ', '-')}")
    check(f"{label}: outcome {expected}", run["outcome"] == expected,
          f"got {run['outcome']}: {run['message']}")
    if expected == "fixed":
        check(f"{label}: {len(names)} switched off", max(seen_off, default=0) == len(names),
              seen_off)
        check(f"{label}: all back on", final.count(BACK) == len(names), final)
        check(f"{label}: only these devices on the run screen",
              all(n in final for n in names), final)
    else:
        check(f"{label}: nothing switched", not seen_off, seen_off)
    check(f"{label}: no crash", not crashed())
    tap("Back")
    return final


def main():
    known = {p["name"]: p for p in found()}
    ep10, kp = known[EP10_NAME], known[KP125M_NAME]

    # Empty list and a pretend bad band; everything after this is done by tapping.
    configure([], band="fix", recheck=5)
    adb("logcat", "-c")
    launch()
    tap("Settings")
    retype("5", "1")  # recheck after 1 minute

    add_device("Lamp one", ep10, 30)
    tap("Save")
    check("added first plug", assigned() == {"Lamp one": EP10_NAME}, assigned())
    check("dashboard shows it", find(EP10_NAME) is not None)
    run_check("one device", "fixed", [EP10_NAME])

    tap("Settings")
    add_device("Lamp two", kp, 45)
    tap("Save")
    check("added second plug",
          assigned() == {"Lamp one": EP10_NAME, "Lamp two": KP125M_NAME}, assigned())
    run_check("two devices", "fixed", [EP10_NAME, KP125M_NAME])

    tap("Settings")
    tap(f"Remove {EP10_NAME}")
    tap("Yes, remove")
    tap("Save")
    check("removed first plug", assigned() == {"Lamp two": KP125M_NAME}, assigned())
    final = run_check("after removal", "fixed", [KP125M_NAME])
    check("removed device is not in the run", EP10_NAME not in final, final)

    # The removed plug can be chosen again.
    tap("Settings")
    add_device("Lamp again", ep10, 30)
    tap("Save")
    check("removed plug can be reused", assigned().get("Lamp again") == EP10_NAME, assigned())

    tap("Settings")
    for name in (KP125M_NAME, EP10_NAME):
        tap(f"Remove {name}")
        tap("Yes, remove")
    tap("Save")
    check("all removed", assigned() == {}, assigned())
    run_check("no devices", "setup_needed")

    states = plug_states()
    check("both spare plugs are on at the end",
          states.get(EP10_NAME) is True and states.get(KP125M_NAME) is True,
          {k: states.get(k) for k in (EP10_NAME, KP125M_NAME)})


if __name__ == "__main__":
    with Preserve():
        try:
            main()
        except Exception as error:
            check("flow", False, f"{type(error).__name__}: {error}")
    finish()
