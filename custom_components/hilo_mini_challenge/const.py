"""Constants for the Hilo Mini Challenge integration."""

from __future__ import annotations

DOMAIN = "hilo_mini_challenge"

# Config keys
CONF_CHALLENGE_ENTITY = "challenge_entity"
CONF_CLIMATES = "climate_entities"
CONF_AM_ENABLED = "am_enabled"
CONF_AM_START = "am_start"
CONF_AM_END = "am_end"
CONF_PM_ENABLED = "pm_enabled"
CONF_PM_START = "pm_start"
CONF_PM_END = "pm_end"
CONF_WEEKDAYS = "weekdays"
CONF_PREHEAT_MINUTES = "preheat_minutes"
CONF_RECOVERY_MINUTES = "recovery_minutes"
CONF_PREHEAT_OFFSET = "preheat_offset"
CONF_REDUCTION_OFFSET = "reduction_offset"
CONF_MIN_TEMPERATURE = "min_temperature"
CONF_SWITCHES = "switch_entities"
CONF_SWITCHES_REAL = "switches_real_challenge"
CONF_SEASON_ENABLED = "season_enabled"
CONF_SEASON_START = "season_start"
CONF_SEASON_END = "season_end"

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

DEFAULTS: dict = {
    CONF_CHALLENGE_ENTITY: "sensor.defi_hilo",
    CONF_CLIMATES: [],
    # Same windows as real Hilo challenges
    CONF_AM_ENABLED: True,
    CONF_AM_START: "06:00:00",
    CONF_AM_END: "10:00:00",
    CONF_PM_ENABLED: True,
    CONF_PM_START: "16:00:00",
    CONF_PM_END: "20:00:00",
    CONF_WEEKDAYS: list(WEEKDAYS),
    CONF_PREHEAT_MINUTES: 60,
    CONF_RECOVERY_MINUTES: 30,
    CONF_PREHEAT_OFFSET: 1.0,
    CONF_REDUCTION_OFFSET: 3.0,
    CONF_MIN_TEMPERATURE: 15.0,
    # On/off loads (hot water tank, etc.) turned off during the reduction
    CONF_SWITCHES: [],
    # Also turn those loads off during the reduction of REAL Hilo challenges
    CONF_SWITCHES_REAL: True,
    # Season: only month and day are used, it repeats every year
    CONF_SEASON_ENABLED: True,
    CONF_SEASON_START: "2026-12-01",
    CONF_SEASON_END: "2027-03-31",
}

SWITCH_DOMAINS = ["switch", "input_boolean", "light", "fan"]

# Phases of a mini challenge (mirrors sensor.defi_hilo vocabulary)
PHASE_OFF = "off"
PHASE_SCHEDULED = "scheduled"
PHASE_PRE_HEAT = "pre_heat"
PHASE_REDUCTION = "reduction"
PHASE_RECOVERY = "recovery"
PHASES = [PHASE_OFF, PHASE_SCHEDULED, PHASE_PRE_HEAT, PHASE_REDUCTION, PHASE_RECOVERY]
ACTIVE_PHASES = (PHASE_PRE_HEAT, PHASE_REDUCTION)

# States of the real Hilo challenge sensor that mean "a real challenge is running"
REAL_ACTIVE_STATES = {"pre_cold", "appreciation", "pre_heat", "reduction", "on", "recovery"}
# Real challenge phases during which on/off loads must stay off
REAL_REDUCTION_STATES = {"reduction", "on"}
# States that tell us nothing reliable -> never start a mini challenge
REAL_UNKNOWN_STATES = {"unknown", "unavailable", None}

EVENT_PHASE_CHANGED = f"{DOMAIN}_phase"

SERVICE_START_NOW = "start_now"
SERVICE_CANCEL = "cancel"

STORAGE_VERSION = 1
UPDATE_INTERVAL_SECONDS = 30
SIGNAL_UPDATE = f"{DOMAIN}_update_{{}}"
