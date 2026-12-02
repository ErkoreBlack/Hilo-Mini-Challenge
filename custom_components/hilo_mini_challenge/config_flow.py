"""Config and options flow for Hilo Mini Challenge."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from .const import (
    CONF_AM_ENABLED,
    CONF_AM_END,
    CONF_AM_START,
    CONF_CHALLENGE_ENTITY,
    CONF_CLIMATES,
    CONF_MIN_TEMPERATURE,
    CONF_PM_ENABLED,
    CONF_PM_END,
    CONF_PM_MIN_TEMPERATURE,
    CONF_PM_PREHEAT_OFFSET,
    CONF_PM_REDUCTION_OFFSET,
    CONF_PM_SEPARATE,
    CONF_PM_START,
    CONF_PREHEAT_MINUTES,
    CONF_PREHEAT_OFFSET,
    CONF_RECOVERY_MINUTES,
    CONF_REDUCTION_OFFSET,
    CONF_SEASON_ENABLED,
    CONF_SEASON_END,
    CONF_SEASON_START,
    CONF_SWITCHES,
    CONF_WEEKDAYS,
    DEFAULTS,
    DOMAIN,
    SECTION_PM_TEMPS,
    SWITCH_DOMAINS,
    WEEKDAYS,
)


def _num(lo: float, hi: float, step: float, unit: str) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=lo, max=hi, step=step, unit_of_measurement=unit,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


def build_schema(values: dict[str, Any]) -> vol.Schema:
    """Form schema pre-filled with values."""
    v = {**DEFAULTS, **values}
    return vol.Schema(
        {
            vol.Required(CONF_CHALLENGE_ENTITY, default=v[CONF_CHALLENGE_ENTITY]): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            ),
            vol.Optional(CONF_CLIMATES, default=v[CONF_CLIMATES]): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="climate", multiple=True)
            ),
            vol.Optional(CONF_SWITCHES, default=v[CONF_SWITCHES]): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=SWITCH_DOMAINS, multiple=True)
            ),
            vol.Required(CONF_SEASON_ENABLED, default=v[CONF_SEASON_ENABLED]): selector.BooleanSelector(),
            vol.Required(CONF_SEASON_START, default=v[CONF_SEASON_START]): selector.DateSelector(),
            vol.Required(CONF_SEASON_END, default=v[CONF_SEASON_END]): selector.DateSelector(),
            vol.Required(CONF_AM_ENABLED, default=v[CONF_AM_ENABLED]): selector.BooleanSelector(),
            vol.Required(CONF_AM_START, default=v[CONF_AM_START]): selector.TimeSelector(),
            vol.Required(CONF_AM_END, default=v[CONF_AM_END]): selector.TimeSelector(),
            vol.Required(CONF_PM_ENABLED, default=v[CONF_PM_ENABLED]): selector.BooleanSelector(),
            vol.Required(CONF_PM_START, default=v[CONF_PM_START]): selector.TimeSelector(),
            vol.Required(CONF_PM_END, default=v[CONF_PM_END]): selector.TimeSelector(),
            vol.Required(CONF_WEEKDAYS, default=v[CONF_WEEKDAYS]): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=WEEKDAYS, multiple=True, translation_key="weekdays",
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
            vol.Required(CONF_PREHEAT_MINUTES, default=v[CONF_PREHEAT_MINUTES]): _num(0, 240, 5, "min"),
            vol.Required(CONF_RECOVERY_MINUTES, default=v[CONF_RECOVERY_MINUTES]): _num(0, 180, 5, "min"),
            vol.Required(CONF_PREHEAT_OFFSET, default=v[CONF_PREHEAT_OFFSET]): _num(0, 3, 0.5, "°C"),
            vol.Required(CONF_REDUCTION_OFFSET, default=v[CONF_REDUCTION_OFFSET]): _num(0.5, 10, 0.5, "°C"),
            vol.Required(CONF_MIN_TEMPERATURE, default=v[CONF_MIN_TEMPERATURE]): _num(5, 25, 0.5, "°C"),
            vol.Required(SECTION_PM_TEMPS): section(
                vol.Schema(
                    {
                        vol.Required(CONF_PM_SEPARATE, default=v[CONF_PM_SEPARATE]): selector.BooleanSelector(),
                        vol.Required(CONF_PM_PREHEAT_OFFSET, default=v[CONF_PM_PREHEAT_OFFSET]): _num(
                            0, 3, 0.5, "°C"
                        ),
                        vol.Required(CONF_PM_REDUCTION_OFFSET, default=v[CONF_PM_REDUCTION_OFFSET]): _num(
                            0.5, 10, 0.5, "°C"
                        ),
                        vol.Required(CONF_PM_MIN_TEMPERATURE, default=v[CONF_PM_MIN_TEMPERATURE]): _num(
                            5, 25, 0.5, "°C"
                        ),
                    }
                ),
                {"collapsed": not v[CONF_PM_SEPARATE]},
            ),
        }
    )


def flatten(user_input: dict[str, Any]) -> dict[str, Any]:
    """Store the section's fields at the top level, like the others."""
    data = dict(user_input)
    data.update(data.pop(SECTION_PM_TEMPS, None) or {})
    return data


def validate(user_input: dict[str, Any]) -> dict[str, str]:
    """Return form errors."""
    errors: dict[str, str] = {}
    if not user_input.get(CONF_CLIMATES) and not user_input.get(CONF_SWITCHES):
        errors["base"] = "no_devices"
    if not user_input[CONF_WEEKDAYS]:
        errors[CONF_WEEKDAYS] = "no_weekdays"
    if not user_input[CONF_AM_ENABLED] and not user_input[CONF_PM_ENABLED]:
        errors["base"] = "no_window"
    return errors


class MiniChallengeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the initial setup."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """First (and only) step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = flatten(user_input)
            errors = validate(user_input)
            if not errors:
                return self.async_create_entry(title="Mini défis Hilo", data=user_input)
        return self.async_show_form(
            step_id="user", data_schema=build_schema(user_input or {}), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        """Options flow."""
        return MiniChallengeOptionsFlow()


class MiniChallengeOptionsFlow(OptionsFlow):
    """Change settings after setup."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Single step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = flatten(user_input)
            errors = validate(user_input)
            if not errors:
                return self.async_create_entry(data=user_input)
        current = {**self.config_entry.data, **self.config_entry.options, **(user_input or {})}
        return self.async_show_form(step_id="init", data_schema=build_schema(current), errors=errors)
