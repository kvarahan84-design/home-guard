# Home Guard

An Android app that looks after a home network fed by a **T-Mobile 5G gateway**.

Sometimes the gateway drifts from the faster **n41** band to **n25** and stays there until
it is restarted. Rather than power-cycling everything every morning, Home Guard checks
the band and reboots your chosen devices through **TP-Link Kasa smart plugs only when
n41 is missing**. It can also tell you whether your **cameras** came back.

## Screenshots

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/dashboard.png" width="260" alt="Dashboard showing the n41 band, signal bars and readings, the next check and the plug list"></td>
    <td align="center"><img src="docs/screenshots/slow-band.png" width="260" alt="Dashboard in amber after the gateway dropped to n25"></td>
    <td align="center"><img src="docs/screenshots/rebooting.png" width="260" alt="Four plugs counting down during a reboot"></td>
  </tr>
  <tr>
    <td align="center"><b>All good on n41</b></td>
    <td align="center"><b>n41 is missing</b></td>
    <td align="center"><b>Rebooting, each on its own timer</b></td>
  </tr>
</table>

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/plugs-and-cameras.png" width="260" alt="Plugs, cameras that are online or asleep, and recent runs"></td>
    <td align="center"><img src="docs/screenshots/settings.png" width="260" alt="Settings with the daily schedule, retries and device list"></td>
  </tr>
  <tr>
    <td align="center"><b>Cameras and history</b></td>
    <td align="center"><b>Settings</b></td>
  </tr>
</table>

<sub>Taken on an emulator with made-up devices, account and gateway readings. In place of
"Mains powered" and "Solar powered", the app shows each camera's network address.</sub>

## What it does

- **Dashboard:** the current 5G band, signal bars, RSRP, SINR, RSRQ and RSSI, how long
  the gateway has been up, the next automatic check, your plugs and cameras, and recent
  runs.
- **Daily check:** at a time you choose. Reboots only if n41 is missing. Optional retries.
- **Manual control:** **Check band now**, **Reboot** beside a single plug, or
  **Reboot all**.
- **Safe power cycling:** each plug turns itself back on with its **own timer**, so it
  comes back even if the network is down.
- **Cameras:** shows each as Online, Asleep or Not on network, and notifies you about
  cameras that are not on the network after a reboot or at the daily check.

## Requirements

| Item | Needed |
|---|---|
| Android device | Android 8.0 or later, 64-bit; it should stay at home, powered |
| Gateway | T-Mobile 5G home gateway that serves `/TMI/v1/gateway?get=all` at the first address (ending `.1`) of the home network |
| Network | The device on that home network. To use another gateway address, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#network-address) |
| Plugs | Kasa **EP10** or **KP125M**. Other models are refused |
| Kasa app | **Me > Settings > Third-Party Compatibility** switched on (see [Security](#security-and-privacy)) |
| Cameras (optional) | Eufy cameras on Wi-Fi. No Eufy account is used |

## Install

Build the app (see [Build](#build)), then copy
`app/build/outputs/apk/debug/app-debug.apk` to the device and open it, or with USB
debugging on:

```powershell
adb install -r app\build\outputs\apk\debug\app-debug.apk
```

This is a debug build for personal use. It is not published in an app store.

## First-time setup

1. Open the app and allow notifications.
2. **Settings > Sign in** with the TP-Link account used in the Kasa app. The app then
   finds your plugs.
3. Under **Devices to reboot**, tap **Add** beside each plug you want rebooted. Set its
   delay and, optionally, what is plugged into it.
4. Under **Cameras**, tap **Find cameras** while they are awake, **Add** each and name it.
5. Under **Needed for the daily run**, allow anything listed (alarms, unrestricted
   battery, notifications).
6. Tap **Save**.
7. Do one real **Reboot all** while you are there to watch it.
8. Then switch on **Run automatically every day** and set the time.

### Choosing delays

Each delay is how long after switching off that plug turns back on (30 to 900 seconds).
All plugs switch off together, so give a device **a longer delay than the one it depends
on**: gateway first, then the router or access point, then extenders in the order they
are chained. For example 60, 90, 150 and 210 seconds.

## How a run works

1. Read the band. If the gateway does not answer after three tries, notify and stop.
   If n41 is listed, stop.
2. Connect to every included plug. **If any is not ready, nothing is switched off.**
3. Send all plugs their command at the same time.
4. Wait for the longest delay plus **Wait after reboot** minutes.
5. Check each plug (switching on any left off), then check the band again.
6. If n41 is still missing and retries are on, repeat (at most 5 retries).
7. If cameras are saved, check that they are back.

**Reboot** and **Reboot all** skip the band: they check the plugs, switch them off,
and confirm that each came back about 30 seconds after the last timer.

Turning off **Include in full reboots** on a device leaves it out of the daily check,
**Check band now** and **Reboot all**. Its own **Reboot** button still works.

## Cameras

| Status | Meaning | Notified? |
|---|---|---|
| **Online** | The camera answers | No |
| **Asleep** | Silent, but its address is still in use, as with battery and solar cameras | No |
| **Not on network** | Nothing is at its address | Yes |
| **Not found yet** | Added by name but not yet linked to a camera | Yes |

**Asleep is a likely answer, not a certain one.** A sleeping camera cannot identify
itself, so the app relies on its last address. If that address changed while it slept,
it can show **Not on network** until it wakes.

The app only looks. It never switches or changes a camera, and a missing camera never
causes a reboot.

## Troubleshooting

| Problem | What to try |
|---|---|
| Find plugs finds none | Be on home Wi-Fi; check Third-Party Compatibility and the sign-in |
| A plug "did not accept" or is "not ready" | Check it is online in the Kasa app, then retry |
| A plug "never switched off" | Its command did not arrive; reboot it with its own button |
| Find cameras misses one | Wake it by opening it in its own app, then search again |
| Daily check did not run | Allow unrestricted battery; do not force-stop the app |
| No run after a device restart | Unlock the device once, then check **Next automatic check** |

## Security and privacy

- **Third-Party Compatibility lowers the plugs' protection.** TP-Link warns about this
  setting. On the EP10 plugs tested, other devices on the home network could then query
  them without signing in. Decide whether that is acceptable on your network.
- The TP-Link email and password are encrypted with a key held in the Android Keystore,
  excluded from backups, and used to authenticate with plugs on the local network.
- The app has no server of its own and does not use a Eufy account.
- The gateway status page is read over plain HTTP on the local network, without sign-in.

## Limits

- The home network is assumed to use addresses sharing their first three parts, with
  the gateway ending `.1`.
- Commands are sent together so the app's own Wi-Fi going down does not matter, but a
  delayed command can still be lost if another plug has already cut its path.
- Signal ratings: "Excellent" follows the ideal values shown in the T-Mobile app; the
  lower limits are estimates.

## Verification status (28 November 2026)

| Checked on real hardware | Not yet observed |
|---|---|
| EP10 and KP125M reboot commands, with and without network | The app itself restoring n41 after a real drop to n25 |
| A full reboot on a real home network | Long-term reliability of the unattended daily run |
| Camera search; asleep versus disconnected (one test) | Asleep detection after many hours |

## Disclaimer

A personal project, not affiliated with or endorsed by T-Mobile, TP-Link or Eufy. Product
names belong to their owners. It switches power to your equipment: use it at your own
risk.

## Build

You need the Android SDK (platform 35), JDK 17 and Python 3.12 on the `PATH`. Android
Studio provides the first two. Set `sdk.dir` in `local.properties`, then:

```powershell
.\gradlew.bat assembleDebug
```

The first build downloads Gradle, Android and Python packages.

## Documentation

- [Architecture](docs/ARCHITECTURE.md): code layout, how plugs and cameras are handled
- [Testing](docs/TESTING.md): what the tests do and how to run them safely
