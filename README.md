# Hilo Mini Challenge (Mini défis Hilo)

[![Validate](https://github.com/ErkoreBlack/Hilo-Mini-Challenge/actions/workflows/validate.yml/badge.svg)](https://github.com/ErkoreBlack/Hilo-Mini-Challenge/actions/workflows/validate.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)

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

### On/off devices (hot water tank, etc.)

Pick any `switch`, `input_boolean`, `light` or `fan` under **On/off devices**. They stay on during
pre-heat (so the tank is full of hot water), are turned off when the reduction starts, and are turned
back on when it ends. A device that was already off is left alone and is **not** turned on afterwards.

**Real Hilo challenges:** with **Also off during real Hilo challenges** checked (default), the same
devices are also turned off for the reduction of every real Hilo challenge and back on when it ends
(they stay on during the real pre-heat so the water is hot). If a real challenge interrupts a mini
challenge, the tank stays off. It's never turned back on in the middle of a real reduction.
Uncheck the option if Hilo or your own automations already handle the tank: the extension then leaves
it alone during real challenges and only turns back on what it turned off, once the real challenge is over.
This works even when the mini challenges switch is off. Thermostats are optional if you only want to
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
| `sensor.mini_defis_hilo_etat` (EN: `_status`) | Current phase. Attributes: window times, `saved_setpoints`, `switched_off`, `last_skip` (reason), `completed_count` |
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
- If you enabled the Hilo option that locks thermostats during challenges, it only applies to
  real challenges, so it doesn't affect mini challenges.
- Tests: `pip install pytest-homeassistant-custom-component && pytest` (22 tests).
