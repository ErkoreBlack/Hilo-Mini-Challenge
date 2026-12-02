"""Sensors: mini challenge status and next start."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PHASE_PRE_HEAT, PHASE_RECOVERY, PHASE_REDUCTION, PHASE_SCHEDULED, PHASES
from .entity import MiniChallengeEntity

ICONS = {
    PHASE_SCHEDULED: "mdi:progress-clock",
    PHASE_PRE_HEAT: "mdi:radiator",
    PHASE_REDUCTION: "mdi:power-plug-off",
    PHASE_RECOVERY: "mdi:calendar-check",
}


async def async_setup_entry(
    hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Set up sensors."""
    manager = entry.runtime_data
    async_add_entities([MiniChallengeStatusSensor(manager), MiniChallengeNextSensor(manager)])


class MiniChallengeStatusSensor(MiniChallengeEntity, SensorEntity):
    """Current phase, same vocabulary as sensor.defi_hilo."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = PHASES

    def __init__(self, manager) -> None:
        """Initialize."""
        super().__init__(manager, "status")

    @property
    def native_value(self) -> str:
        """Phase."""
        return self.manager.phase

    @property
    def icon(self) -> str:
        """Icon per phase."""
        return ICONS.get(self.manager.phase, "mdi:sleep")

    @property
    def extra_state_attributes(self) -> dict:
        """Window details and saved setpoints."""
        return self.manager.attributes()


class MiniChallengeNextSensor(MiniChallengeEntity, SensorEntity):
    """When the next mini challenge starts its pre-heat."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, manager) -> None:
        """Initialize."""
        super().__init__(manager, "next_start")

    @property
    def native_value(self) -> datetime | None:
        """Start of next (or running) window."""
        window = self.manager.active_window or self.manager.next_window
        return window.preheat_start if window else None
