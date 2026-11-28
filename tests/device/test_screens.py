"""Screens: add, edit, remove, save, discard, values, and choosing plugs. No switching."""
import time

from drive import *  # noqa: F403

TWO = ["Device one", "Device two"]


def rows():
    """The device rows on the Settings screen, in order, read from their Remove buttons."""
    seen = []
    to_top()
    for _ in range(9):
        for node in nodes():
            description = node.get("content-desc") or ""
            if description.startswith("Remove ") and description[7:] not in seen:
                seen.append(description[7:])
        swipe()
    to_top()
    return seen


def open_settings():
    launch()
    tap("Settings")


def add_by_label(name):
    tap("Add device")
    tap("What's plugged in (optional)")
    type_text(name)
    tap("Done")


def main():
    stop_app()
    keep = prefs("settings").get("found", "[]")
    write_prefs("settings", {"found": keep})  # a fresh install's settings, same plug list
    adb("logcat", "-c")

    open_settings()
    check("fresh install: no devices are preset", rows() == [])
    tap("Back")
    check("fresh install: dashboard says to add plugs", on_page("Add your plugs in Settings."))
    check("fresh install: daily run is off", on_page("Daily off"))
    live = texts()
    check("dashboard: live band and signal bars shown",
          "T-Mobile 5G band now" in live and any("of 5 bars" in t for t in live), live[:8])
    for title in ("RSRP · Signal strength", "SINR · Signal vs noise",
                  "RSRQ · Signal quality", "RSSI · Total received"):
        check(f"dashboard shows {title}", on_page(title))
    check("dashboard shows how long the gateway has been up",
          any(t.startswith("Gateway up for") for t in texts()), texts()[:10])
    check("dashboard: no gateway details list", not on_page("Firmware"))

    tap("Settings")
    for name in TWO:
        add_by_label(name)
    check("devices are added in order", rows() == TWO, rows())

    tap("Save")
    check("dashboard lists the new device", on_page(TWO[0]))
    check("a device without a plug says what to do", on_page("Choose a plug in Settings"))
    open_settings()
    check("changes survive a restart", rows() == TWO)

    tap("Remove Device one")
    check("remove asks first", "Remove Device one?" in texts())
    tap("Cancel")
    check("cancel keeps the device", "Device one" in rows())
    tap("Device two")
    tap("Remove this device")
    check("remove from the edit window asks too", "Remove Device two?" in texts())
    tap("Cancel")
    tap("Remove Device two")
    tap("Yes, remove")
    tap("Save")
    open_settings()
    check("removed device stays removed", rows() == TWO[:1])

    tap("Remove Device one")
    tap("Yes, remove")
    tap("Back")
    check("leaving with changes asks to discard", "Discard changes?" in texts())
    tap("Discard")
    tap("Settings")
    check("discarded change is not kept", rows() == TWO[:1])
    check("permissions: all set, or each problem has a button",
          on_page("All set: alarms, battery and notifications are allowed.")
          or on_page("Allow unrestricted battery") or on_page("Turn on notifications"))
    check("no leftover testing or reorder controls",
          not on_page("Turn off test mode") and not on_page("↑"))

    # Adding a found plug, and one plug cannot be used twice.
    titles = TWO[:1]
    plug = next((p for p in found() if p["name"] == EP10_NAME), None)
    if plug:
        label = f"{EP10_NAME} ({plug['model']})"
        check("found plugs are listed as not added", on_page(f"{plug['model']} · not added"))
        tap(f"Add {EP10_NAME}")
        tap("Done")
        titles = titles + [EP10_NAME]
        shown = rows()
        check("added plug is titled with its own name", shown == titles, shown)
        check("its delay is shown", on_page(f"{plug['model']} · on after 60 s"))
        offered = True
        try:
            find(f"Add {EP10_NAME}", scrolls=5)
        except AssertionError:
            offered = False
        to_top()
        check("an added plug is not offered again", not offered)
        tap("Device one")
        check("nor offered to another device", label not in texts(), texts())
        tap("Cancel")
        tap("Save")
        saved = saved_settings()["devices"][1]
        check("chosen plug is saved with its address",
              saved["plugName"] == EP10_NAME and saved["host"], saved)
        check("main page shows the interval", on_page("(60s reboot interval)"))
        check("main page leaves out the model",
              not on_page(f"{plug['model']} · on after 60 s"))
        open_settings()

    # Remove every device: the app copes with an empty list.
    for name in titles:
        tap(f"Remove {name}")
        tap("Yes, remove")
    tap("Save")
    check("empty list shows on dashboard", on_page("Add your plugs in Settings."))
    tap("Check band now")
    tap("Cancel")
    time.sleep(1)
    check("no crash on any screen", not crashed())


if __name__ == "__main__":
    with Preserve():
        main()
    finish()
