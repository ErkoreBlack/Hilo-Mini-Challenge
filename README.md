# Hilo Mini Challenge (Mini défis Hilo)

[![Validate](https://github.com/ErkoreBlack/Hilo-Mini-Challenge/actions/workflows/validate.yml/badge.svg)](https://github.com/ErkoreBlack/Hilo-Mini-Challenge/actions/workflows/validate.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)

🇫🇨 [Version française](README.fr.md)

A companion integration for [dvd-dev/hilo](https://github.com/dvd-dev/hilo).
It runs **mini Hilo challenges** during the usual peak windows (AM 6–10 h, PM 16–20 h), and
only when **no real Hilo challenge** is running or scheduled at that time. It's a way to
get the same habit (and lower peak bills) on days when Hydro-Québec doesn't call a challenge.

Each mini challenge goes through the same phases as `sensor.defi_hilo`:

| Phase | What happens |
|---|---|
| `scheduled` | Waiting for the next window |
| `pre_heat` | Every selected thermostat gets **+X °C** above *its own* setpoint |
| `reduction` | Every thermostat goes **−Y °C** below its own setpoint, never under the floor (default 15 °C). On/off devices (hot water tank, plugs…) that are on are turned **off** |
| `recovery` | The saved setpoints are restored exactly, and the devices that were turned off are turned back **on** |
| `off` | Disabled, or no window configured |

## When does a mini challenge NOT run?

- `sensor.defi_hilo` is in an active phase (`pre_cold`, `appreciation`, `pre_heat`, `reduction`, `recovery`).
- A real challenge listed in `sensor.defi_hilo` → `next_events` **overlaps** the mini window.
  A real challenge scheduled for *tomorrow* does not block today's mini challenges.
- Hilo is `unavailable`/`unknown` when the mini challenge would start (it never starts blind).
- The day is not selected, or the switch is off.
- The date is outside the season (default **December 1 → March 31**, Hilo's winter season).
  Only the month and day are used, so it repeats every year. Turn "Limit to a season" off to run all year.

If a real challenge starts **during** a mini challenge, the mini challenge is aborted at once,
your setpoints are restored, and Hilo takes over.

### Different temperatures in the evening

By default both windows use the same **Pre-heat (+°C)**, **Reduction (−°C)** and **Never go below**
values. Open the **Evening temperatures (optional)** section of the settings and check
**Different evening temperatures** to give the evening window its own three values, for example a
gentler −2 °C in the evening when everyone is home and a −3 °C in the morning.
Manual mini challenges (`start_now`) use the morning values.

### On/off devices (hot water tank, etc.)

Pick any `switch`, `input_boolean`, `light` or `fan` under **On/off devices**. They stay on during
pre-heat (so the tank is full of hot water), are turned off when the reduction starts, and are turned
back on when it ends, or right away if the mini challenge is aborted. A device that was already
off is left alone and is **not** turned on afterwards. Thermostats are optional if you only want to
control on/off devices.

A thermostat that is `off` or unavailable when the mini challenge starts is left alone.
The saved setpoints are stored on disk, so if Home Assistant restarts mid-challenge they are
still restored at the right time.

## Install

1. Copy `custom_components/hilo_mini_challenge` into your HA `config/custom_components/` folder
   (next to `custom_components/hilo`).
   *Or* in HACS → ⋮ → **Custom repositories**, add `https://github.com/ErkoreBlack/Hilo-Mini-Challenge` (type: Integration), then download it.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → "Hilo Mini Challenge"**.
4. Pick `sensor.defi_hilo`, your thermostats, the windows and the offsets.
   You can change everything later with **Configure**.

## Entities

Entity IDs depend on your HA language. In French they are:

| Entity | Description |
|---|---|
| `sensor.mini_defis_hilo_etat` (EN: `_status`) | Current phase. Attributes: window times, `saved_setpoints`, `switched_off`, `pending_restore`, `last_skip` (reason), `completed_count` |
| `sensor.mini_defis_hilo_prochain_debut` (EN: `_next_start`) | Timestamp of the next pre-heat |
| `switch.mini_defis_hilo_mini_defis` (EN: `_mini_challenges`) | Turns automatic mini challenges on/off. Turning it off during a challenge restores setpoints |

## Services

- `hilo_mini_challenge.start_now`: `duration` (min, default 60) and `preheat` (min, default 0).
  Starts a manual mini challenge now. It is refused if a real Hilo challenge is on.
- `hilo_mini_challenge.cancel`: stops the running mini challenge (and restores setpoints),
  or skips the next scheduled one.

## Building your own automations

Every phase change fires the event **`hilo_mini_challenge_phase`**:

```yaml
event_type: hilo_mini_challenge_phase
data:
  entry_id: ...
  phase: reduction          # pre_heat | reduction | recovery | off
  previous_phase: pre_heat
  period: am                # am | pm | manual
  reason: null              # set when aborted: real_challenge_active, real_challenge_scheduled, cancelled, disabled
```

See [`examples/automations.yaml`](examples/automations.yaml) for automations that turn off the air
exchanger during the reduction, send a notification, delay the dishwasher, and enable mini challenges
only on cold days.

## Notes

- If you turn a device back on by hand during the reduction, it simply stays on.
- If you change a setpoint by hand during a mini challenge, it is overwritten with the
  saved value at recovery (same behaviour as real Hilo challenges).
- **Hilo's challenge lock:** if you enabled the Hilo option that locks thermostats, Hilo refuses
  setpoint changes during a real challenge's reduction. A mini challenge normally gives your setpoints
  back before that (as soon as the real challenge is announced for the same time, or at the latest when
  its pre-heat starts). If the restore is refused anyway (e.g. HA restarted and first saw the real
  challenge already in reduction), the extension keeps the values and retries every 30 s until the lock
  lifts. You can see what's waiting in the `pending_restore` attribute of the status sensor.
  Mini challenges themselves don't lock the thermostats.
- **Power outage / restart:** the saved setpoints and the current phase are stored on disk. When HA
  comes back (even hours later, after the window is over), it restores everything. If Hilo hasn't
  reconnected yet and the thermostats are still `unavailable`, it waits and retries every 30 s until
  they're back.
- When a real challenge interrupts a mini challenge, on/off devices (hot water tank) are turned back on
  right away; Hilo or your own automations turn them off for the real reduction.
- Tests: `pip install pytest-homeassistant-custom-component && pytest` (22 tests).
