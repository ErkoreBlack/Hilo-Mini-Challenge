"""Mini challenge engine: decides the phase and drives the thermostats."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.components.climate import (
    ATTR_MAX_TEMP,
    ATTR_MIN_TEMP,
    ATTR_TARGET_TEMP_STEP,
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_SET_TEMPERATURE,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    ACTIVE_PHASES,
    CONF_CHALLENGE_ENTITY,
    CONF_CLIMATES,
    CONF_MIN_TEMPERATURE,
    CONF_PM_MIN_TEMPERATURE,
    CONF_PM_PREHEAT_OFFSET,
    CONF_PM_REDUCTION_OFFSET,
    CONF_PM_SEPARATE,
    CONF_PREHEAT_OFFSET,
    CONF_RECOVERY_MINUTES,
    CONF_REDUCTION_OFFSET,
    CONF_SWITCHES,
    DEFAULTS,
    DOMAIN,
    EVENT_PHASE_CHANGED,
    PHASE_OFF,
    PHASE_PRE_HEAT,
    PHASE_RECOVERY,
    PHASE_REDUCTION,
    PHASE_SCHEDULED,
    REAL_ACTIVE_STATES,
    REAL_UNKNOWN_STATES,
    SIGNAL_UPDATE,
    STORAGE_VERSION,
    UPDATE_INTERVAL_SECONDS,
)
from .schedule import (
    Window,
    candidate_windows,
    current_or_next_window,
    make_window,
    overlaps_real_event,
    real_event_ranges,
)

_LOGGER = logging.getLogger(__name__)

REASON_REAL_ACTIVE = "real_challenge_active"
REASON_REAL_SCHEDULED = "real_challenge_scheduled"
REASON_HILO_UNAVAILABLE = "hilo_unavailable"
REASON_CANCELLED = "cancelled"
REASON_DISABLED = "disabled"
REASON_NO_THERMOSTAT = "no_thermostat"


class MiniChallengeManager:
    """Runs mini challenges for one config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize."""
        self.hass = hass
        self.entry = entry
        self._store: Store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._lock = asyncio.Lock()
        self._unsubs: list[CALLBACK_TYPE] = []

        self.enabled: bool = True
        self.phase: str = PHASE_OFF
        self.active_window: Window | None = None
        self.manual_window: Window | None = None
        self.next_window: Window | None = None
        self.saved_setpoints: dict[str, float] = {}
        self.applied_setpoints: dict[str, float] = {}
        self.switched_off: list[str] = []  # loads we turned off (to turn back on)
        # Restores refused (e.g. Hilo challenge lock): retried every tick
        self.pending_setpoints: dict[str, float] = {}
        self.pending_on: list[str] = []
        self.skipped: dict[str, str] = {}  # window key -> reason
        self.last_skip: dict[str, Any] | None = None
        self.completed_count: int = 0
        self.last_completed: str | None = None

    # ------------------------------------------------------------------ config
    @property
    def config(self) -> dict[str, Any]:
        """Effective configuration (defaults < data < options)."""
        return {**DEFAULTS, **self.entry.data, **self.entry.options}

    @property
    def signal(self) -> str:
        """Dispatcher signal for entity updates."""
        return SIGNAL_UPDATE.format(self.entry.entry_id)

    # --------------------------------------------------------------- lifecycle
    async def async_setup(self) -> None:
        """Load state and start listening."""
        data = await self._store.async_load() or {}
        self.enabled = data.get("enabled", True)
        self.phase = data.get("phase", PHASE_OFF)
        self.saved_setpoints = data.get("saved_setpoints", {})
        self.applied_setpoints = data.get("applied_setpoints", {})
        self.switched_off = data.get("switched_off", [])
        self.pending_setpoints = data.get("pending_setpoints", {})
        self.pending_on = data.get("pending_on", [])
        self.skipped = data.get("skipped", {})
        self.last_skip = data.get("last_skip")
        self.completed_count = data.get("completed_count", 0)
        self.last_completed = data.get("last_completed")
        if data.get("active_window"):
            self.active_window = Window.from_dict(data["active_window"])
        if data.get("manual_window"):
            self.manual_window = Window.from_dict(data["manual_window"])

        self._unsubs.append(
            async_track_time_interval(
                self.hass,
                self._async_tick,
                timedelta(seconds=UPDATE_INTERVAL_SECONDS),
            )
        )
        self._unsubs.append(
            async_track_state_change_event(
                self.hass, [self.config[CONF_CHALLENGE_ENTITY]], self._async_real_changed
            )
        )
        # Evaluate once HA is fully running so thermostats are available
        self.hass.async_create_task(self.async_evaluate())

    async def async_unload(self) -> None:
        """Stop listening (setpoints stay as they are; state is persisted)."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        await self._async_save()

    async def _async_tick(self, _now: datetime) -> None:
        await self.async_evaluate()

    async def _async_real_changed(self, _event: Event) -> None:
        await self.async_evaluate()

    # ------------------------------------------------------------------ public
    async def async_set_enabled(self, enabled: bool) -> None:
        """Enable/disable mini challenges (disabling aborts a running one)."""
        self.enabled = enabled
        await self.async_evaluate()

    async def async_start_now(self, duration: float, preheat: float) -> None:
        """Start a manual mini challenge right now."""
        async with self._lock:
            if self.active_window is not None:
                raise HomeAssistantError("A mini challenge is already running")
            now = dt_util.now()
            window = make_window(
                "manual",
                now + timedelta(minutes=preheat),
                now + timedelta(minutes=preheat + duration),
                preheat,
                self.config[CONF_RECOVERY_MINUTES],
            )
            reason = self._conflict(window, starting=True)
            if reason:
                raise HomeAssistantError(f"Cannot start a mini challenge: {reason}")
            self.manual_window = window
        await self.async_evaluate()

    async def async_cancel(self) -> None:
        """Cancel the running mini challenge, or skip the next one."""
        async with self._lock:
            if self.active_window is not None:
                await self._async_abort(REASON_CANCELLED)
            elif self.next_window is not None:
                self._skip(self.next_window, REASON_CANCELLED)
        await self.async_evaluate()

    # ------------------------------------------------------------------ engine
    async def async_evaluate(self) -> None:
        """Decide what should be happening now and make it so."""
        async with self._lock:
            await self._async_evaluate_locked(dt_util.now())
        async_dispatcher_send(self.hass, self.signal)

    async def _async_evaluate_locked(self, now: datetime) -> None:
        if self.manual_window and now >= self.manual_window.recovery_end:
            self.manual_window = None
        self._prune_skipped(now)
        await self._async_retry_pending()

        if not self.enabled:
            if self.active_window is not None:
                await self._async_abort(REASON_DISABLED)
            await self._async_set_phase(PHASE_OFF)
            self.next_window = None
            await self._async_save()
            return

        # 1. Continue a mini challenge we already committed to
        if self.active_window is not None:
            window = self.active_window
            desired = window.phase_at(now)
            if desired in ACTIVE_PHASES and (reason := self._conflict(window, starting=False)):
                await self._async_abort(reason)
            else:
                await self._async_apply(desired, window)
                if desired == PHASE_OFF:
                    self.active_window = None
                    if self.manual_window and self.manual_window.key == window.key:
                        self.manual_window = None

        # 2. Maybe start a new one
        if self.active_window is None:
            current, _ = current_or_next_window(now, self._windows(now))
            if current is not None and current.key not in self.skipped:
                desired = current.phase_at(now)
                # Only start in pre-heat/reduction, never late in recovery
                if desired in ACTIVE_PHASES:
                    if reason := self._conflict(current, starting=True):
                        self._skip(current, reason)
                    else:
                        self.active_window = current
                        await self._async_apply(desired, current)

        if self.active_window is None:
            await self._async_set_phase(PHASE_OFF)

        self._refresh_next(now)
        if self.active_window is None and self.next_window is not None:
            await self._async_set_phase(PHASE_SCHEDULED)
        await self._async_save()

    def _windows(self, now: datetime) -> list[Window]:
        windows = candidate_windows(now, self.config, dt_util.get_default_time_zone())
        if self.manual_window is not None:
            windows.append(self.manual_window)
        return sorted(windows, key=lambda w: w.preheat_start)

    def _refresh_next(self, now: datetime) -> None:
        self.next_window = next(
            (
                w
                for w in self._windows(now)
                if w.preheat_start > now
                and w.key not in self.skipped
                and (self.active_window is None or w.key != self.active_window.key)
            ),
            None,
        )

    def _conflict(self, window: Window, starting: bool) -> str | None:
        """Why this window must not run (None if it can)."""
        state = self.hass.states.get(self.config[CONF_CHALLENGE_ENTITY])
        real_state = state.state if state else None
        if real_state in REAL_ACTIVE_STATES:
            return REASON_REAL_ACTIVE
        if starting and real_state in REAL_UNKNOWN_STATES:
            # Don't start blind; a running mini challenge survives a Hilo blip
            return REASON_HILO_UNAVAILABLE
        if state is not None:
            ranges = real_event_ranges(state.attributes.get("next_events"))
            if overlaps_real_event(window, ranges):
                return REASON_REAL_SCHEDULED
        if starting and not self._usable_climates() and not self.config[CONF_SWITCHES]:
            return REASON_NO_THERMOSTAT
        return None

    def _skip(self, window: Window, reason: str) -> None:
        if window.key in self.skipped:
            return
        self.skipped[window.key] = reason
        self.last_skip = {
            "window": window.period,
            "reduction_start": window.reduction_start.isoformat(),
            "reason": reason,
        }
        _LOGGER.info("Mini challenge %s skipped: %s", window.key, reason)

    def _prune_skipped(self, now: datetime) -> None:
        cutoff = now - timedelta(days=2)
        for key in list(self.skipped):
            try:
                start = datetime.fromisoformat(key.split("@", 1)[1])
            except (IndexError, ValueError):
                start = cutoff - timedelta(days=1)
            if start < cutoff:
                del self.skipped[key]

    async def _async_abort(self, reason: str) -> None:
        window = self.active_window
        _LOGGER.info("Aborting mini challenge: %s", reason)
        await self._async_restore()
        if window is not None:
            self._skip(window, reason)
            if self.manual_window and self.manual_window.key == window.key:
                self.manual_window = None
        self.active_window = None
        await self._async_set_phase(PHASE_OFF, window, reason=reason)

    async def _async_apply(self, desired: str, window: Window) -> None:
        """Transition to the desired phase of a running window."""
        if desired == self.phase:
            return
        if desired == PHASE_PRE_HEAT:
            self._save_setpoints()
            preheat, _, floor = self._temperatures(window)
            await self._async_set_all(preheat, floor)
        elif desired == PHASE_REDUCTION:
            self._save_setpoints()
            _, reduction, floor = self._temperatures(window)
            await self._async_set_all(-reduction, floor)
            await self._async_switches_off()
        elif desired in (PHASE_RECOVERY, PHASE_OFF):
            if self.saved_setpoints or self.switched_off or self.phase in ACTIVE_PHASES:
                await self._async_restore()
                self.completed_count += 1
                self.last_completed = window.reduction_end.isoformat()
        await self._async_set_phase(desired, window)

    async def _async_set_phase(
        self, phase: str, window: Window | None = None, reason: str | None = None
    ) -> None:
        if phase == self.phase:
            return
        previous, self.phase = self.phase, phase
        # Idle bookkeeping (off <-> scheduled) is not worth an event
        if {previous, phase} <= {PHASE_OFF, PHASE_SCHEDULED} and reason is None:
            return
        self.hass.bus.async_fire(
            EVENT_PHASE_CHANGED,
            {
                "entry_id": self.entry.entry_id,
                "phase": phase,
                "previous_phase": previous,
                "period": window.period if window else None,
                "reason": reason,
            },
        )

    # ------------------------------------------------------------- thermostats
    def _usable_climates(self) -> list[str]:
        usable = []
        for entity_id in self.config[CONF_CLIMATES]:
            state = self.hass.states.get(entity_id)
            if (
                state is None
                or state.state in (STATE_UNAVAILABLE, HVACMode.OFF, "unknown")
                or state.attributes.get(ATTR_TEMPERATURE) is None
            ):
                continue
            usable.append(entity_id)
        return usable

    def _save_setpoints(self) -> None:
        """Remember the user's setpoints, once per mini challenge."""
        if self.saved_setpoints:
            return
        for entity_id in self._usable_climates():
            state = self.hass.states.get(entity_id)
            # A setpoint still waiting to be restored is the real "user" value
            self.saved_setpoints[entity_id] = self.pending_setpoints.pop(
                entity_id, float(state.attributes[ATTR_TEMPERATURE])
            )
        _LOGGER.debug("Saved setpoints: %s", self.saved_setpoints)

    def _temperatures(self, window: Window) -> tuple[float, float, float]:
        """(pre-heat offset, reduction offset, floor) for this window."""
        cfg = self.config
        if window.period == "pm" and cfg[CONF_PM_SEPARATE]:
            return (
                float(cfg[CONF_PM_PREHEAT_OFFSET]),
                float(cfg[CONF_PM_REDUCTION_OFFSET]),
                float(cfg[CONF_PM_MIN_TEMPERATURE]),
            )
        return (
            float(cfg[CONF_PREHEAT_OFFSET]),
            float(cfg[CONF_REDUCTION_OFFSET]),
            float(cfg[CONF_MIN_TEMPERATURE]),
        )

    def _target(self, entity_id: str, base: float, offset: float, floor: float) -> float:
        state = self.hass.states.get(entity_id)
        attrs = state.attributes if state else {}
        step = float(attrs.get(ATTR_TARGET_TEMP_STEP) or 0.5)
        lo = float(attrs.get(ATTR_MIN_TEMP, 5))
        hi = float(attrs.get(ATTR_MAX_TEMP, 30))
        value = base + offset
        if offset < 0:
            floor = max(floor, lo)
            # never raise a room that was already below the floor
            value = min(base, max(value, floor))
        value = min(max(value, lo), hi)
        return round(round(value / step) * step, 2)

    async def _async_set_all(self, offset: float, floor: float) -> None:
        self.applied_setpoints = {}
        for entity_id, base in self.saved_setpoints.items():
            target = self._target(entity_id, base, offset, floor)
            if await self._async_set(entity_id, target):
                self.applied_setpoints[entity_id] = target

    async def _async_restore(self) -> None:
        """Give back the user's setpoints and turn loads back on.

        Anything refused (Hilo's challenge lock refuses setpoint changes
        during a real reduction) is kept and retried until it succeeds.
        """
        for entity_id, value in self.saved_setpoints.items():
            if not await self._async_set(entity_id, value):
                self.pending_setpoints[entity_id] = value
        self.saved_setpoints = {}
        self.applied_setpoints = {}
        for entity_id in self.switched_off:
            if not await self._async_call("homeassistant", SERVICE_TURN_ON, entity_id):
                self.pending_on.append(entity_id)
        self.switched_off = []

    def _ready(self, entity_id: str) -> bool:
        """HA silently ignores service calls to missing/unavailable entities."""
        state = self.hass.states.get(entity_id)
        return state is not None and state.state not in (STATE_UNAVAILABLE, "unknown")

    async def _async_retry_pending(self) -> None:
        # Forget devices removed from the configuration
        configured = set(self.config[CONF_CLIMATES]) | set(self.config[CONF_SWITCHES])
        self.pending_setpoints = {
            k: v for k, v in self.pending_setpoints.items() if k in configured
        }
        self.pending_on = [k for k in self.pending_on if k in configured]
        for entity_id, value in list(self.pending_setpoints.items()):
            if await self._async_set(entity_id, value, quiet=True):
                del self.pending_setpoints[entity_id]
                _LOGGER.info("Restored %s to %s after retry", entity_id, value)
        for entity_id in list(self.pending_on):
            if await self._async_call("homeassistant", SERVICE_TURN_ON, entity_id, quiet=True):
                self.pending_on.remove(entity_id)

    async def _async_switches_off(self) -> None:
        """Turn off the on/off loads that are currently on."""
        for entity_id in self.config[CONF_SWITCHES]:
            state = self.hass.states.get(entity_id)
            if state is None or state.state != STATE_ON or entity_id in self.switched_off:
                continue
            if await self._async_call("homeassistant", SERVICE_TURN_OFF, entity_id):
                self.switched_off.append(entity_id)

    async def _async_call(
        self, domain: str, service: str, entity_id: str, quiet: bool = False
    ) -> bool:
        if not self._ready(entity_id):
            (_LOGGER.debug if quiet else _LOGGER.warning)(
                "%s is not available, will retry %s", entity_id, service
            )
            return False
        try:
            await self.hass.services.async_call(
                domain, service, {ATTR_ENTITY_ID: entity_id}, blocking=True
            )
        except Exception as err:  # noqa: BLE001 - keep going with other loads
            (_LOGGER.debug if quiet else _LOGGER.warning)(
                "Could not %s %s: %s", service, entity_id, err
            )
            return False
        return True

    async def _async_set(self, entity_id: str, temperature: float, quiet: bool = False) -> bool:
        if not self._ready(entity_id):
            (_LOGGER.debug if quiet else _LOGGER.warning)(
                "%s is not available, will retry setting %s", entity_id, temperature
            )
            return False
        try:
            await self.hass.services.async_call(
                CLIMATE_DOMAIN,
                SERVICE_SET_TEMPERATURE,
                {ATTR_ENTITY_ID: entity_id, ATTR_TEMPERATURE: temperature},
                blocking=True,
            )
        except Exception as err:  # noqa: BLE001 - keep going with other rooms
            (_LOGGER.debug if quiet else _LOGGER.warning)(
                "Could not set %s to %s (will retry): %s", entity_id, temperature, err
            )
            return False
        return True

    # ----------------------------------------------------------------- storage
    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "enabled": self.enabled,
                "phase": self.phase,
                "saved_setpoints": self.saved_setpoints,
                "applied_setpoints": self.applied_setpoints,
                "switched_off": self.switched_off,
                "pending_setpoints": self.pending_setpoints,
                "pending_on": self.pending_on,
                "skipped": self.skipped,
                "last_skip": self.last_skip,
                "completed_count": self.completed_count,
                "last_completed": self.last_completed,
                "active_window": self.active_window.as_dict() if self.active_window else None,
                "manual_window": self.manual_window.as_dict() if self.manual_window else None,
            }
        )

    @callback
    def attributes(self) -> dict[str, Any]:
        """Attributes exposed on the status sensor."""
        window = self.active_window or self.next_window
        return {
            "period": window.period if window else None,
            "preheat_start": window.preheat_start.isoformat() if window else None,
            "reduction_start": window.reduction_start.isoformat() if window else None,
            "reduction_end": window.reduction_end.isoformat() if window else None,
            "recovery_end": window.recovery_end.isoformat() if window else None,
            "saved_setpoints": dict(self.saved_setpoints),
            "applied_setpoints": dict(self.applied_setpoints),
            "switched_off": list(self.switched_off),
            "pending_restore": dict(self.pending_setpoints),
            "last_skip": self.last_skip,
            "completed_count": self.completed_count,
            "last_completed": self.last_completed,
        }
