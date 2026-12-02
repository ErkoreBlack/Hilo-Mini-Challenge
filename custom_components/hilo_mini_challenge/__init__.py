"""Hilo Mini Challenge: run small Hilo-style challenges when no real one is on."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, SERVICE_CANCEL, SERVICE_START_NOW
from .manager import MiniChallengeManager

PLATFORMS = [Platform.SENSOR, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type MiniChallengeConfigEntry = ConfigEntry[MiniChallengeManager]

ATTR_ENTRY_ID = "config_entry_id"
START_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ENTRY_ID): cv.string,
        vol.Optional("duration", default=60): vol.All(vol.Coerce(float), vol.Range(min=5, max=480)),
        vol.Optional("preheat", default=0): vol.All(vol.Coerce(float), vol.Range(min=0, max=240)),
    }
)
CANCEL_SCHEMA = vol.Schema({vol.Optional(ATTR_ENTRY_ID): cv.string})


def _managers(hass: HomeAssistant, call: ServiceCall) -> list[MiniChallengeManager]:
    entry_id = call.data.get(ATTR_ENTRY_ID)
    entries = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED and (entry_id is None or e.entry_id == entry_id)
    ]
    if not entries:
        raise ServiceValidationError("No loaded Hilo Mini Challenge entry found")
    return [e.runtime_data for e in entries]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register services."""

    async def start_now(call: ServiceCall) -> None:
        for manager in _managers(hass, call):
            await manager.async_start_now(call.data["duration"], call.data["preheat"])

    async def cancel(call: ServiceCall) -> None:
        for manager in _managers(hass, call):
            await manager.async_cancel()

    hass.services.async_register(DOMAIN, SERVICE_START_NOW, start_now, START_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_CANCEL, cancel, CANCEL_SCHEMA)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MiniChallengeConfigEntry) -> bool:
    """Set up from a config entry."""
    manager = MiniChallengeManager(hass, entry)
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await manager.async_setup()
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: MiniChallengeConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: MiniChallengeConfigEntry) -> bool:
    """Unload a config entry."""
    await entry.runtime_data.async_unload()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
