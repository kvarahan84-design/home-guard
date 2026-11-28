"""Functions the Android (Kotlin) side calls. Everything in and out is JSON text."""
import asyncio
import json

from . import cameras, engine, gateway, sim

log = print  # reaches Android's log


def check_band(mode="real"):
    try:
        return json.dumps({"ok": True, **gateway.band_reader(mode)()})
    except gateway.GatewayError as error:
        return json.dumps({"ok": False, "error": str(error)})


def find_plugs(email, password, simulate=False):
    """{"ok", "plugs", "seen", "error"}. "seen" counts plugs that answered at all."""
    if simulate:
        return json.dumps({"ok": True, "plugs": sim.found(), "seen": len(sim.PLUGS)})
    from kasa import AuthenticationError, Credentials

    from . import plugs
    seen = 0
    try:
        hosts = plugs.sweep()
        seen = len(hosts)
        if not hosts:
            return json.dumps({"ok": False, "seen": 0, "error":
                               "No plugs answered. Check that this device is on your home Wi-Fi."})
        if not email or not password:
            return json.dumps({"ok": False, "seen": seen, "error":
                               "Sign in to your TP-Link account to read the plug names."})
        found = asyncio.run(plugs.discover(Credentials(email, password), hosts))
        if not found:
            return json.dumps({"ok": False, "seen": seen,
                               "error": "Plugs answered, but none could be read."})
        return json.dumps({"ok": True, "plugs": found, "seen": seen})
    except AuthenticationError:
        return json.dumps({"ok": False, "seen": seen,
                           "error": "The TP-Link email or password was not accepted."})
    except Exception as error:
        return json.dumps({"ok": False, "seen": seen,
                           "error": f"{type(error).__name__}: {error}"})


def find_cameras(simulate=False):
    """{"ok", "cameras": [{"id", "host"}], "error"} for every camera that answers."""
    try:
        found = sim.cameras() if simulate else cameras.search()
        listed = sorted(found.items(), key=lambda pair: pair[1])
        return json.dumps({"ok": True,
                           "cameras": [{"id": i, "host": h} for i, h in listed]})
    except Exception as error:
        return json.dumps({"ok": False, "cameras": [],
                           "error": f"{type(error).__name__}: {error}"})


def check_cameras(settings_json, tries=1, gap=0):
    """Which saved cameras answer. Returns their addresses too, in case any changed."""
    settings = json.loads(settings_json)
    saved = settings.get("cameras") or []
    if settings.get("simulate"):
        result = cameras.check(saved, lambda wanted: sim.cameras(), tries, gap,
                               probe=sim.holds_address, settle=0)
    else:
        result = cameras.check(saved, cameras.search, tries, gap)
        log(f"bandwatch cameras: {len(result['online'])} online, "
            f"{len(result['asleep'])} asleep, {len(result['missing'])} missing")
    return json.dumps({**result, "cameras": saved})


def run(settings_json, email, password, listener):
    """listener.onEvent(json) is called as the run progresses."""
    settings = json.loads(settings_json)

    def emit(event):
        listener.onEvent(json.dumps(event))

    try:
        if settings.get("simulate"):
            backend = sim.SimBackend()
        else:
            from . import plugs
            backend = plugs.KasaBackend(email or "-", password or "-")
        only = settings.get("only")  # keys of the plugs the user chose to reboot
        if only:
            job = engine.reboot_plugs(settings, only, backend, emit)
        else:
            reader = gateway.band_reader(settings.get("test_band", "real"))
            job = engine.run(settings, backend, reader, emit)
        result = asyncio.run(job)
    except Exception as error:
        result = {"outcome": "error", "bands": [], "attempts": 0,
                  "message": f"The run stopped: {type(error).__name__}: {error}"}
        emit({"stage": "done", **result})
    # Plug addresses may have changed; hand them back so the app can remember them.
    return json.dumps({**result, "devices": settings.get("devices", [])})
