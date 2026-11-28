# Testing

## Read this first

- Some device tests **switch real plugs off and on**. They refuse every plug you have
  not listed as a spare, and none is listed by default. Only list plugs that power
  nothing important, one EP10 and one KP125M, using their Kasa names, in
  `tests/device/spare_plugs.local.json` (ignored by Git):

  ```json
  {"spare": ["My EP10", "My KP125M"], "ep10": "My EP10", "kp125m": "My KP125M"}
  ```

  The environment variables `SPARE_PLUGS` (comma separated), `EP10_PLUG` and
  `KP125M_PLUG` override the file.
- Device tests change the app's settings while running and restore them afterwards. If a
  test is killed, settings are **not** restored.
- **Use an emulator or a spare device, not the phone you rely on.** With more than one
  device connected, choose one first:

```powershell
$env:ANDROID_SERIAL = "emulator-5554"
```

## Logic tests (this PC only)

```powershell
python -m pip install --target k python-kasa==0.12.0
```

```powershell
.\run_tests.ps1 unit
```

These cover the run logic, the plug commands against fake plugs that behave like the
real ones, camera replies and asleep detection, settings, scheduling and signal ratings.

## Device tests

The app must be installed. For parts that use real plugs, sign in and tap **Find plugs**
once.

```powershell
.\run_tests.ps1
```

```powershell
.\run_tests.ps1 screens sim
```

| Part | What it does | Switches real plugs |
|---|---|---|
| `unit` | Python and Kotlin logic tests | No |
| `screens` | Adding, editing and removing on screen | No |
| `sim` | Every run outcome with pretend plugs | No |
| `cameras` | Camera list and checks; a look-only real search | No |
| `flow` | Add, run and remove plugs by tapping | **Spare plugs** |
| `real` | Reboot scenarios | **Spare plugs** |
| `daily` | The daily alarm, including a sleeping device | No |
| `python tests\device\test_offline_manual.py` | Wi-Fi off during a run; needs you | **Spare plugs** |

A full run takes about 90 minutes. On an emulator, the real camera search is run on the
PC instead, and deep sleep cannot be forced shortly before an alarm, so the sleeping
test uses light idle.

## Test mode

Tests can set `test_band` (`fix`, `stuck`, `silent`) and `simulate` in the saved
settings. There are no controls for this in the app; if a killed test leaves it on,
**Settings** shows **Turn off test mode**.
