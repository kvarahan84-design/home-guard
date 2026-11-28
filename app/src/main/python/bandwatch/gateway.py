"""Read the 5G band from the T-Mobile gateway's local status page."""
import json
import urllib.request

from . import network

STATUS_PATH = "/TMI/v1/gateway?get=all"
GOOD_BAND = "n41"
TEST_MODES = ("real", "fix", "stuck", "silent")


class GatewayError(Exception):
    """The gateway did not answer, or answered with something unexpected."""


def parse_status(data):
    """Pick out what the app shows. No 5G band listed counts as 'not n41'."""
    signal = data.get("signal") if isinstance(data, dict) else None
    if not isinstance(signal, dict):
        raise GatewayError("The gateway reply has no signal section.")
    five_g = signal.get("5g") or {}
    four_g = signal.get("4g") or {}
    bands = [str(b).lower() for b in five_g.get("bands") or []]

    def section(name):
        value = data.get(name)
        return value if isinstance(value, dict) else {}

    generic = signal.get("generic") or {}
    return {
        "bands": bands,
        "good": GOOD_BAND in bands,
        # Signal measurements; any the gateway leaves out come through as None.
        "bars": five_g.get("bars"),
        "rsrp": five_g.get("rsrp"),
        "rsrq": five_g.get("rsrq"),
        "rssi": five_g.get("rssi"),
        "sinr": five_g.get("sinr"),
        "antenna": five_g.get("antennaUsed"),
        "cell": five_g.get("cid"),
        "tower": five_g.get("gNBID"),
        "lte_bands": [str(b).lower() for b in four_g.get("bands") or []],
        "registration": generic.get("registration"),
        "uptime": section("time").get("upTime"),
        "model": section("device").get("model"),
        "firmware": section("device").get("softwareVersion"),
    }


def read_status(url=None, timeout=8, opener=urllib.request.urlopen):
    try:
        url = url or f"http://{network.gateway()}{STATUS_PATH}"
        with opener(url, timeout=timeout) as reply:
            data = json.loads(reply.read().decode("utf-8"))
    except (OSError, ValueError) as error:
        raise GatewayError(f"No usable answer from the gateway: {error}") from error
    return parse_status(data)


def band_reader(mode, real=read_status):
    """The band source for one run. Test modes never contact the gateway.

    fix    : n25 on the first check, n41 afterwards (a reboot that works)
    stuck  : n25 every time (exercises retries)
    silent : the gateway never answers
    """
    if mode not in TEST_MODES:
        raise ValueError(f"unknown test mode {mode!r}")
    if mode == "real":
        return real
    calls = [0]

    def pretend():
        if mode == "silent":
            raise GatewayError("Test mode: pretending the gateway is silent.")
        calls[0] += 1
        band = "n41" if mode == "fix" and calls[0] > 1 else "n25"
        return {"bands": [band], "good": band == GOOD_BAND, "rsrp": None, "sinr": None}

    return pretend
