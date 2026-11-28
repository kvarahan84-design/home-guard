"""NEEDS YOU: switch the Wi-Fi access point off during a real run on the spare plugs.

Run it, then follow the prompts. The plugs use 60 and 75 second timers.
"""
import time

from drive import *  # noqa: F403


def main():
    known = {p["name"]: p for p in found()}
    devices = [device("ep10", "Lamp EP10", known[EP10_NAME], 60),
               device("kp", "Lamp KP125M", known[KP125M_NAME], 75)]
    configure(devices, band="fix", recheck=3)
    launch()
    input("Stand near the access point the test plugs use. Press Enter to start...")
    before = last_time()
    tap("Check band now")
    tap("Check", wait=1)
    end = time.time() + 60
    while time.time() < end and texts().count("Off, timer running") < 2:
        time.sleep(1)
    input("SWITCH THE ACCESS POINT OFF NOW. When BOTH lamps have lit again, press Enter...")
    lit = input("Did both lamps light while the access point was off? y/n ").lower()
    check("offline: both lamps lit with the access point off", lit.startswith("y"))
    input("Switch the access point back ON, then press Enter...")
    run = wait_for_run(before, 400)
    check("offline: app reports fixed with no trouble",
          run["outcome"] == "fixed" and "Check:" not in run["message"], run["message"])
    check("offline: no crash", not crashed())


if __name__ == "__main__":
    with Preserve():
        main()
    finish()
