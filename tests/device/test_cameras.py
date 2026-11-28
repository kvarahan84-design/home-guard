"""Cameras through the app: add, rename, remove, dashboard status and the check after a
reboot, with pretend cameras. The last part searches for real cameras (look-only).

    python test_cameras.py            everything
    python test_cameras.py real       only the look at real cameras
"""
import re
import sys
import time
from pathlib import Path

from drive import *  # noqa: F403

PLUG = {"id": "sim-1", "name": "Sim plug A", "model": "EP10", "host": "sim-1"}


def camera(key, name, number=None):
    ident = f"SIMCAM-{number:06d}-{'AB'[number - 1] * 5 if number < 3 else 'ZZZZZ'}" if number else ""
    return {"key": key, "name": name, "cameraId": ident, "host": ""}


def newest_after(moment, trigger):
    return [r for r in history() if r["time"] > moment and r["trigger"] == trigger]


def add_and_remove():
    configure([], simulate=True)
    launch()
    check("no cameras: no section on the dashboard", not on_page("Cameras"))
    tap("Settings")
    tap("Find cameras", wait=4)
    check("search says how many answered", on_page("2 cameras answered"))
    tap("Add sim-cam-1")
    tap("Camera name")
    type_text("Camera A")
    tap("Done")
    check("added camera is listed", on_page("Camera A"))
    tap("Add a camera that is offline")
    tap("Camera name")
    type_text("Camera B")
    tap("Done")
    tap("Save", wait=6)
    saved = saved_settings()["cameras"]
    check("both saved, one without an ID yet",
          [(c["name"], bool(c["cameraId"])) for c in saved]
          == [("Camera A", True), ("Camera B", False)], saved)
    check("dashboard: one online", on_page("Online"))
    check("dashboard: the other not found yet", on_page("Not found yet"))
    to_top()
    tap("Settings")
    tap("Camera B")
    tap("sim-cam-2")
    tap("Done")
    tap("Save", wait=6)
    check("offline camera linked later", all(c["cameraId"] for c in saved_settings()["cameras"]))
    to_top()
    tap("Refresh cameras", wait=4)
    check("refresh: both online", on_page("2 of 2 online") or any(
        t.startswith("2 of 2 online") for t in texts()), texts())
    to_top()
    tap("Settings")
    tap("Remove Camera A")
    check("remove asks first", "Remove Camera A?" in texts())
    tap("Cancel")
    tap("Remove Camera A")
    tap("Yes, remove")
    tap("Save")
    check("removed camera is gone",
          [c["name"] for c in saved_settings()["cameras"]] == ["Camera B"])
    check("no crash", not crashed())


def statuses():
    sleeper = dict(camera("s", "Camera C", 8), host="sim-asleep")
    configure([], simulate=True,
              cameras=[camera("a", "Camera A", 1), sleeper, camera("c", "Camera D", 9)])
    launch(10)
    check("dashboard: asleep", on_page("Asleep"))
    check("dashboard: not on network", on_page("Not on network"))
    check("dashboard: online", on_page("Online"), texts())
    snap("cameras-dashboard")
    to_top()


def after_reboot(label, cams, expected_outcome, words, timeout):
    configure([device("a", "", PLUG, 30)], simulate=True, cameras=cams)
    adb("logcat", "-c")
    launch()
    before = last_time()
    tap("Reboot Sim plug A")
    tap("Reboot", wait=1)
    end = time.time() + timeout
    while time.time() < end and not newest_after(before, "cameras"):
        time.sleep(5)
    entries = newest_after(before, "cameras")
    check(f"{label}: camera result recorded", bool(entries), history()[:2])
    if entries:
        check(f"{label}: {expected_outcome}",
              entries[0]["outcome"] == expected_outcome and words in entries[0]["message"],
              entries[0])
    check(f"{label}: no crash", not crashed())


def real_cameras():
    """Look-only: nothing is switched or changed.

    Cameras reply from a different port than the one asked. An Android emulator's
    network drops such replies, so there the app's search code is run on this PC instead.
    """
    if adb("shell", "getprop", "ro.boot.qemu").strip() == "1":
        sys.path.insert(0, str(Path(__file__).parents[2] / "app/src/main/python"))
        from bandwatch import cameras as search_code
        answers = search_code.search()
        check("real search (on this PC): cameras answered", bool(answers))
        print("    found:", sorted(answers.values()))
        return
    configure([], simulate=False)
    launch()
    tap("Settings")
    tap("Find cameras", wait=12)
    shown = texts() if on_page("New camera") else []
    find("Find cameras")
    shown = texts()
    answered = [t for t in shown if re.fullmatch(r"\d+(\.\d+){3}", t)]
    check("real search: cameras answered", bool(answered), shown)
    print("    found:", answered)
    snap("cameras-real-search")
    check("real search: no crash", not crashed())


if __name__ == "__main__":
    wanted = sys.argv[1:]
    with Preserve():
        try:
            if "real" not in wanted:
                add_and_remove()
                statuses()
                after_reboot("all back", [camera("a", "Camera A", 1)], "cameras_ok",
                             "All cameras are answering.", 150)
                after_reboot("one missing", [camera("c", "Camera D", 9)], "cameras_missing",
                             "Cameras not on the network: Camera D.", 330)
                after_reboot("one asleep",
                             [dict(camera("s", "Camera C", 8), host="sim-asleep")], "cameras_ok",
                             "Asleep: Camera C.", 330)
            real_cameras()
        except Exception as error:
            check("cameras", False, f"{type(error).__name__}: {error}")
    finish()
