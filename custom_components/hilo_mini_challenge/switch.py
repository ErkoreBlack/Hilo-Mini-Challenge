"""Switch to enable or disable mini challenges."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import MiniChallengeEntity


async def async_setup_entry(
    hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Set up the switch."""
    async_add_entities([MiniChallengeEnabledSwitch(entry.runtime_data)])


class MiniChallengeEnabledSwitch(MiniChallengeEntity, SwitchEntity):
    """On = mini challenges run automatically when no real Hilo challenge."""

    _attr_icon = "mdi:lightning-bolt-circle"

    def __init__(self, manager) -> None:
        """Initialize."""
        super().__init__(manager, "enabled")

    @property
    def is_on(self) -> bool:
        """Enabled?"""
        return self.manager.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable."""
        await self.manager.async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable (restores thermostats if one is running)."""
        await self.manager.async_set_enabled(False)
