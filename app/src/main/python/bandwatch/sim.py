"""Pretend plugs, selected in the app's test settings. No hardware is contacted.

A plug whose name contains "broken" refuses the reboot, and one containing "missing"
cannot be found, so the error paths can be tried from the app.
"""

PLUGS = [
    {"host": "sim-1", "id": "sim-1", "name": "Sim plug A", "model": "EP10"},
    {"host": "sim-2", "id": "sim-2", "name": "Sim plug B", "model": "KP125M"},
    {"host": "sim-3", "id": "sim-3", "name": "Sim plug C", "model": "EP10"},
    {"host": "sim-4", "id": "sim-4", "name": "Sim plug D", "model": "EP10"},
    {"host": "sim-5", "id": "sim-5", "name": "Sim broken plug", "model": "EP10"},
    {"host": "sim-6", "id": "sim-6", "name": "Sim missing plug", "model": "KP125M"},
]


def cameras():
    """Two pretend cameras that answer."""
    return {"SIMCAM-000001-AAAAA": "sim-cam-1", "SIMCAM-000002-BBBBB": "sim-cam-2"}


def holds_address(host):
    """The address "sim-asleep" stands for a sleeping camera; no other is in use."""
    return host == "sim-asleep"


def found():
    return [{**p, "supported": True, "on": True} for p in PLUGS]


class SimBackend:
    async def connect(self, device):
        name = device.get("plugName", "").lower()
        if "missing" in name or not device.get("plugId", "").startswith("sim-"):
            raise RuntimeError("it was not found (simulated)")
        return device

    async def prepare(self, dev):
        pass

    async def arm(self, dev, delay):
        return delay

    async def fire(self, dev, command):
        return "failed" if "broken" in dev.get("plugName", "").lower() else "confirmed"

    async def ensure_on(self, device):
        return "on"

    async def close(self):
        pass
