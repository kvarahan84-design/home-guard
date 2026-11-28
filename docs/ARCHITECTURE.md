# Architecture

Home Guard is a Kotlin (Jetpack Compose) app with its network logic in Python, run
inside the app by [Chaquopy](https://chaquo.com/chaquopy/). Python is used because the
plug control relies on the `python-kasa` library.

The app's internal package name is `com.bandwatcher.app` and the Python package is
`bandwatch`, from the project's earlier name. Changing the package name would make
Android treat it as a different app and lose saved settings.

## Layout

```
app/src/main/java/com/bandwatcher/app/
  MainActivity.kt    screens, confirmations, gateway reading, camera refresh
  Dashboard.kt       main screen
  SettingsScreen.kt  schedule, sign-in, permissions
  Devices.kt         plug list and editor
  Cameras.kt         camera list and editor
  RebootScreen.kt    progress of a run; shared page frame
  RunService.kt      foreground service that runs checks and reboots
  RunState.kt        live progress and the history of the last 20 runs
  Scheduler.kt       daily exact alarm; restores it after restart or update
  Model.kt           settings and their storage
  Bridge.kt          calls into Python
  Account.kt         encrypted TP-Link sign-in
  App.kt             keeps the app's traffic on Wi-Fi
  Signal.kt, Theme.kt, SignInDialog.kt

app/src/main/python/bandwatch/
  api.py       entry points called from Kotlin (JSON in and out)
  engine.py    run logic: check, reboot, verify, retry
  plugs.py     Kasa discovery and the reboot commands
  gateway.py   reads and parses the gateway status page
  network.py   finds the gateway's address
  cameras.py   camera search and asleep detection
  sim.py       pretend plugs and cameras for testing
```

## Runs

`RunService` runs either **one full run** (daily or **Check band now**) or **any number
of plug reboots on different plugs**. A daily check that comes due during plug reboots
waits for them. Each job holds a wake lock and a Wi-Fi lock.

After a job that rebooted something, or a daily check, the service checks the cameras.
This happens after the run is reported, so plug buttons are free again.

## Plugs

A reboot must never depend on the network to switch a plug back on. Each plug gets
**one request** that turns it off and arms its own countdown to turn on. The order
differs by model, as found by testing:

| Model | Request | Why |
|---|---|---|
| EP10 | relay off, then add countdown | Switching off cancels an existing countdown |
| KP125M | set countdown, then device off | The countdown survives; the plug holds only one, so it is reused |

The plug's `reboot` command with a delay was tried and only blinks the relay.

Safeguards:

1. Every plug is connected and prepared before any is switched.
2. Each command is built beforehand, then all are sent concurrently.
3. The command is sent **once**. The library's automatic repeat is disabled, because a
   repeated "off" can cancel the timer the first one started.
4. A plug that is reachable, off and has no timer is switched on immediately.
5. After the wait, any plug left off is switched on. A plug that has been powered since
   before its command is reported as never switched off.

Plugs are found by asking every address on UDP port 20002, and are remembered by device
ID, so a changed IP address is handled.

## Network address

The gateway is taken to be the address ending `.1` on the network the device is on.
To fix it instead, create `app/src/main/python/bandwatch/network_local.py`
(ignored by Git) containing `GATEWAY = "<address>"`, and rebuild.

## Gateway

`GET http://<gateway>/TMI/v1/gateway?get=all`. "Good" means `n41` is listed in
`signal.5g.bands`. The same reply supplies the signal readings and uptime.

## Cameras

The local search message `f1 30 00 00` is sent to UDP port 32108 on every address.
Cameras reply from a different port with their connection ID, which identifies them.
Several rounds are sent because a camera can miss one.

A camera that does not answer gets a TCP connection attempt to its last address
(port 9). On Android, a timeout or refusal means something still holds the address
(**asleep**); "no route to host" means nothing does (**not on network**). The attempt is
made twice, at least 15 seconds apart, because the network remembers an address for a
while after its owner leaves.

An Android **emulator** drops the cameras' replies, so camera search only works on a
real device.

## Fixed values

| Value | Where |
|---|---|
| Addresses searched: the 254 sharing the gateway's first three parts | `network.py` |
| Status page path and wanted band | `gateway.py` |
| Delay, retry and wait limits | `engine.py` and `Model.kt` |
| Camera check attempts and timing | `RunService.kt`, `cameras.py` |
| Signal rating limits | `Signal.kt` |

## Dependencies

Chaquopy supplies Python 3.12 for 64-bit devices only. Versions in
`app/build.gradle.kts` are pinned to those with Android builds; `python-kasa` 0.12.0 is
the version tested against the plugs. It does not support TP-Link's newer TPAP sign-in,
which is why Third-Party Compatibility must be on for the KP125M.
