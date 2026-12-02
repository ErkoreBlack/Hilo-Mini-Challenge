"""Tests for hilo_mini_challenge."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from homeassistant import config_entries
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from custom_components.hilo_mini_challenge.const import DOMAIN, EVENT_PHASE_CHANGED

TZ = "America/Toronto"
CLIMATES = ["climate.salon", "climate.chambre"]
CONFIG = {
    "challenge_entity": "sensor.defi_hilo",
    "climate_entities": CLIMATES,
    "am_enabled": True, "am_start": "06:00:00", "am_end": "10:00:00",
    "pm_enabled": True, "pm_start": "16:00:00", "pm_end": "20:00:00",
    "weekdays": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
    "preheat_minutes": 60, "recovery_minutes": 30,
    "preheat_offset": 1.0, "reduction_offset": 3.0, "min_temperature": 15.0,
    "switch_entities": [],
    "season_enabled": True, "season_start": "2026-12-01", "season_end": "2027-03-31",
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def local(h: int, m: int = 0, day: int = 2) -> datetime:
    return datetime(2026, 12, day, h, m, tzinfo=dt_util.get_time_zone(TZ))


def setpoint(hass, eid) -> float:
    return hass.states.get(eid).attributes["temperature"]


async def _setup(hass: HomeAssistant, freezer, start: datetime, real="off", attrs=None):
    await hass.config.async_set_time_zone(TZ)
    freezer.move_to(start)
    hass.states.async_set("sensor.defi_hilo", real, attrs or {"next_events": []})
    hass.states.async_set("climate.salon", "heat", {"temperature": 21.0, "min_temp": 5, "max_temp": 30, "target_temp_step": 0.5})
    hass.states.async_set("climate.chambre", "heat", {"temperature": 17.0, "min_temp": 5, "max_temp": 30, "target_temp_step": 0.5})
    calls: list[ServiceCall] = []

    async def set_temp(call: ServiceCall):
        calls.append(call)
        eid = call.data["entity_id"]
        st = hass.states.get(eid)
        hass.states.async_set(eid, st.state, {**st.attributes, "temperature": call.data["temperature"]})

    hass.services.async_register("climate", "set_temperature", set_temp)
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG, title="Mini défis Hilo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, calls


async def _goto(hass, freezer, when: datetime):
    freezer.move_to(when)
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done()


def _status(hass):
    return hass.states.get("sensor.mini_defis_hilo_status")


async def test_config_flow(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    bad = {**CONFIG, "climate_entities": [], "pm_temperatures": {}}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], bad)
    assert result["errors"] == {"base": "no_devices"}
    pm = {"pm_separate_temperatures": True, "pm_preheat_offset": 0.5,
          "pm_reduction_offset": 2.0, "pm_min_temperature": 17.0}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**CONFIG, "pm_temperatures": pm})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    # stored flat, next to the other settings
    assert result["data"]["pm_reduction_offset"] == 2.0
    assert "pm_temperatures" not in result["data"]


async def test_full_day(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    events = async_capture_events(hass, EVENT_PHASE_CHANGED)
    entry, _ = await _setup(hass, freezer, local(3, 0))
    assert _status(hass).state == "scheduled"
    assert _status(hass).attributes["period"] == "am"
    assert hass.states.get("sensor.mini_defis_hilo_next_start").state == local(5, 0).astimezone(dt_util.UTC).isoformat()

    await _goto(hass, freezer, local(5, 1))
    assert _status(hass).state == "pre_heat"
    assert setpoint(hass, "climate.salon") == 22.0
    assert setpoint(hass, "climate.chambre") == 18.0

    await _goto(hass, freezer, local(6, 0, ) + timedelta(seconds=30))
    assert _status(hass).state == "reduction"
    assert setpoint(hass, "climate.salon") == 18.0
    assert setpoint(hass, "climate.chambre") == 15.0  # floor

    await _goto(hass, freezer, local(10, 0) + timedelta(seconds=30))
    assert _status(hass).state == "recovery"
    assert setpoint(hass, "climate.salon") == 21.0
    assert setpoint(hass, "climate.chambre") == 17.0

    await _goto(hass, freezer, local(10, 31))
    assert _status(hass).state == "scheduled"
    assert _status(hass).attributes["period"] == "pm"
    assert _status(hass).attributes["completed_count"] == 1
    assert [e.data["phase"] for e in events] == ["pre_heat", "reduction", "recovery", "off"]


async def test_skipped_when_real_challenge_today(hass, freezer) -> None:
    real = {"next_events": [{"event_id": 1, "phases": {
        "preheat_start": local(4, 0), "reduction_start": local(6, 0),
        "reduction_end": local(10, 0), "recovery_end": local(11, 0),
        "pre_cold_start": datetime(2099, 12, 31, tzinfo=dt_util.UTC)}}]}
    await _setup(hass, freezer, local(3, 0), real="scheduled", attrs=real)
    await _goto(hass, freezer, local(5, 1))
    assert _status(hass).state == "scheduled"  # AM skipped, PM next
    assert _status(hass).attributes["period"] == "pm"
    assert _status(hass).attributes["last_skip"]["reason"] == "real_challenge_scheduled"
    assert setpoint(hass, "climate.salon") == 21.0


async def test_real_challenge_tomorrow_does_not_block(hass, freezer) -> None:
    real = {"next_events": [{"event_id": 1, "phases": {
        "preheat_start": local(4, 0, day=3).isoformat(), "reduction_start": local(6, 0, day=3).isoformat(),
        "reduction_end": local(10, 0, day=3).isoformat(), "recovery_end": local(10, 30, day=3).isoformat()}}]}
    await _setup(hass, freezer, local(5, 10), real="scheduled", attrs=real)
    assert _status(hass).state == "pre_heat"


async def test_abort_when_real_challenge_starts(hass, freezer) -> None:
    await _setup(hass, freezer, local(6, 30))
    assert _status(hass).state == "reduction"
    assert setpoint(hass, "climate.salon") == 18.0
    hass.states.async_set("sensor.defi_hilo", "pre_heat", {"next_events": []})
    await hass.async_block_till_done()
    assert _status(hass).state == "scheduled"
    assert setpoint(hass, "climate.salon") == 21.0
    assert _status(hass).attributes["last_skip"]["reason"] == "real_challenge_active"


async def test_hilo_unavailable_does_not_start(hass, freezer) -> None:
    await _setup(hass, freezer, local(6, 30), real="unavailable", attrs={})
    assert _status(hass).state == "scheduled"
    assert setpoint(hass, "climate.salon") == 21.0


async def test_switch_off_restores(hass, freezer) -> None:
    await _setup(hass, freezer, local(6, 30))
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.mini_defis_hilo_mini_challenges"}, blocking=True)
    await hass.async_block_till_done()
    assert _status(hass).state == "off"
    assert setpoint(hass, "climate.salon") == 21.0


async def test_restart_mid_challenge_restores_after(hass, freezer) -> None:
    entry, _ = await _setup(hass, freezer, local(6, 30))
    assert setpoint(hass, "climate.salon") == 18.0
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    freezer.move_to(local(12, 0))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert setpoint(hass, "climate.salon") == 21.0
    assert _status(hass).state == "scheduled"


async def test_start_now_and_cancel(hass, freezer) -> None:
    await _setup(hass, freezer, local(12, 0))
    await hass.services.async_call(DOMAIN, "start_now", {"duration": 30}, blocking=True)
    await hass.async_block_till_done()
    assert _status(hass).state == "reduction"
    assert _status(hass).attributes["period"] == "manual"
    assert setpoint(hass, "climate.salon") == 18.0
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "start_now", {"duration": 30}, blocking=True)
    await hass.services.async_call(DOMAIN, "cancel", {}, blocking=True)
    await hass.async_block_till_done()
    assert setpoint(hass, "climate.salon") == 21.0
    assert _status(hass).state == "scheduled"


async def test_start_now_refused_during_real(hass, freezer) -> None:
    await _setup(hass, freezer, local(12, 0), real="reduction")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "start_now", {"duration": 30}, blocking=True)


async def test_options_flow_reloads(hass, freezer) -> None:
    entry, _ = await _setup(hass, freezer, local(3, 0))
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**CONFIG, "am_enabled": False, "pm_temperatures": {}})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert _status(hass).attributes["period"] == "pm"


async def test_thermostat_off_is_left_alone(hass, freezer) -> None:
    await hass.config.async_set_time_zone(TZ)
    entry, calls = await _setup(hass, freezer, local(3, 0))
    hass.states.async_set("climate.chambre", "off", {"temperature": 17.0})
    await _goto(hass, freezer, local(6, 30))
    assert setpoint(hass, "climate.salon") == 18.0
    assert setpoint(hass, "climate.chambre") == 17.0
    assert all(c.data["entity_id"] == "climate.salon" for c in calls)


async def test_weekday_filter(hass, freezer) -> None:
    # 2026-12-05 is a Saturday
    await hass.config.async_set_time_zone(TZ)
    freezer.move_to(local(6, 30, day=5))
    hass.states.async_set("sensor.defi_hilo", "off", {"next_events": []})
    hass.states.async_set("climate.salon", "heat", {"temperature": 21.0})
    hass.services.async_register("climate", "set_temperature", lambda c: None)
    entry = MockConfigEntry(domain=DOMAIN, data={**CONFIG, "climate_entities": ["climate.salon"],
        "weekdays": ["mon", "tue", "wed", "thu", "fri"]}, title="Mini défis Hilo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    st = _status(hass)
    assert st.state == "scheduled"
    assert st.attributes["reduction_start"].startswith("2026-12-07T06:00")


async def _setup_loads(hass, freezer, start, **extra):
    await hass.config.async_set_time_zone(TZ)
    freezer.move_to(start)
    hass.states.async_set("sensor.defi_hilo", "off", {"next_events": []})
    hass.states.async_set("switch.chauffe_eau", "on")
    hass.states.async_set("switch.prise_deja_off", "off")
    calls = []

    async def turn(call: ServiceCall):
        calls.append((call.service, call.data["entity_id"]))
        hass.states.async_set(call.data["entity_id"], "on" if call.service == "turn_on" else "off")

    hass.services.async_register("homeassistant", "turn_on", turn)
    hass.services.async_register("homeassistant", "turn_off", turn)
    entry = MockConfigEntry(domain=DOMAIN, title="Mini défis Hilo", data={
        **CONFIG, "climate_entities": [],
        "switch_entities": ["switch.chauffe_eau", "switch.prise_deja_off"], **extra})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, calls


async def test_hot_water_tank_off_during_reduction_only(hass, freezer) -> None:
    _, calls = await _setup_loads(hass, freezer, local(5, 30))
    assert _status(hass).state == "pre_heat"
    assert hass.states.get("switch.chauffe_eau").state == "on"  # heats water during pre-heat
    await _goto(hass, freezer, local(6, 0) + timedelta(seconds=30))
    assert _status(hass).state == "reduction"
    assert hass.states.get("switch.chauffe_eau").state == "off"
    assert _status(hass).attributes["switched_off"] == ["switch.chauffe_eau"]
    await _goto(hass, freezer, local(10, 0) + timedelta(seconds=30))
    assert hass.states.get("switch.chauffe_eau").state == "on"
    assert hass.states.get("switch.prise_deja_off").state == "off"  # was off -> untouched
    assert ("turn_on", "switch.prise_deja_off") not in calls
    assert _status(hass).attributes["completed_count"] == 1


async def test_hot_water_tank_back_on_when_real_challenge(hass, freezer) -> None:
    await _setup_loads(hass, freezer, local(6, 30))
    assert hass.states.get("switch.chauffe_eau").state == "off"
    hass.states.async_set("sensor.defi_hilo", "pre_heat", {"next_events": []})
    await hass.async_block_till_done()
    assert hass.states.get("switch.chauffe_eau").state == "on"


async def test_out_of_season(hass, freezer) -> None:
    # Season Dec 1 -> Mar 31; May 6 is outside
    await _setup_loads(hass, freezer, datetime(2026, 5, 6, 6, 30, tzinfo=dt_util.get_time_zone(TZ)))
    assert _status(hass).state == "off"
    assert hass.states.get("switch.chauffe_eau").state == "on"


async def test_season_disabled_runs_all_year(hass, freezer) -> None:
    await _setup_loads(hass, freezer, datetime(2026, 5, 6, 6, 30, tzinfo=dt_util.get_time_zone(TZ)),
                       season_enabled=False)
    assert _status(hass).state == "reduction"


def test_in_season_wraps_new_year() -> None:
    from datetime import date
    from custom_components.hilo_mini_challenge.schedule import in_season
    cfg = {"season_enabled": True, "season_start": "2026-12-01", "season_end": "2027-03-31"}
    assert in_season(date(2027, 1, 15), cfg)
    assert in_season(date(2026, 12, 1), cfg)
    assert in_season(date(2028, 3, 31), cfg)
    assert not in_season(date(2027, 4, 1), cfg)
    assert not in_season(date(2026, 11, 30), cfg)
    summer = {"season_enabled": True, "season_start": "2026-06-01", "season_end": "2026-08-31"}
    assert in_season(date(2030, 7, 1), summer) and not in_season(date(2030, 9, 1), summer)


async def test_restore_retried_while_hilo_lock_active(hass, freezer) -> None:
    """Real challenge first seen in reduction: Hilo's lock refuses setpoints."""
    await hass.config.async_set_time_zone(TZ)
    freezer.move_to(local(6, 30))
    hass.states.async_set("sensor.defi_hilo", "off", {"next_events": []})
    hass.states.async_set("climate.salon", "heat", {"temperature": 21.0, "target_temp_step": 0.5})
    hass.states.async_set("switch.chauffe_eau", "on")
    lock = {"on": False}

    async def set_temp(call: ServiceCall):
        if lock["on"]:
            raise HomeAssistantError("Challenge lock is active, unable to change temperature target")
        st = hass.states.get(call.data["entity_id"])
        hass.states.async_set(call.data["entity_id"], st.state, {**st.attributes, "temperature": call.data["temperature"]})

    async def turn(call: ServiceCall):
        hass.states.async_set(call.data["entity_id"], "on" if call.service == "turn_on" else "off")

    hass.services.async_register("climate", "set_temperature", set_temp)
    hass.services.async_register("homeassistant", "turn_on", turn)
    hass.services.async_register("homeassistant", "turn_off", turn)
    entry = MockConfigEntry(domain=DOMAIN, title="Mini défis Hilo", data={
        **CONFIG, "climate_entities": ["climate.salon"], "switch_entities": ["switch.chauffe_eau"]})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert setpoint(hass, "climate.salon") == 18.0
    assert hass.states.get("switch.chauffe_eau").state == "off"

    lock["on"] = True
    hass.states.async_set("sensor.defi_hilo", "reduction", {"next_events": []})
    await hass.async_block_till_done()
    # Tank given back right away (Hilo handles it), thermostat refused -> pending
    assert hass.states.get("switch.chauffe_eau").state == "on"
    assert setpoint(hass, "climate.salon") == 18.0
    assert _status(hass).attributes["pending_restore"] == {"climate.salon": 21.0}

    await _goto(hass, freezer, local(7, 0))
    assert setpoint(hass, "climate.salon") == 18.0  # still locked

    lock["on"] = False  # lock lifts near the end of the real reduction
    await _goto(hass, freezer, local(9, 59))
    assert setpoint(hass, "climate.salon") == 21.0
    assert _status(hass).attributes["pending_restore"] == {}


async def test_power_outage_19h45_to_23h50(hass, freezer) -> None:
    """HA and the thermostats go down mid-reduction and come back after the window."""
    await hass.config.async_set_time_zone(TZ)
    freezer.move_to(local(19, 45))
    hass.states.async_set("sensor.defi_hilo", "off", {"next_events": []})
    hass.states.async_set("climate.salon", "heat", {"temperature": 21.0, "target_temp_step": 0.5})
    hass.states.async_set("switch.chauffe_eau", "on")

    async def set_temp(call: ServiceCall):
        st = hass.states.get(call.data["entity_id"])
        hass.states.async_set(call.data["entity_id"], st.state, {**st.attributes, "temperature": call.data["temperature"]})

    async def turn(call: ServiceCall):
        hass.states.async_set(call.data["entity_id"], "on" if call.service == "turn_on" else "off")

    hass.services.async_register("climate", "set_temperature", set_temp)
    hass.services.async_register("homeassistant", "turn_on", turn)
    hass.services.async_register("homeassistant", "turn_off", turn)
    entry = MockConfigEntry(domain=DOMAIN, title="Mini défis Hilo", data={
        **CONFIG, "climate_entities": ["climate.salon"], "switch_entities": ["switch.chauffe_eau"]})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _status(hass).state == "reduction"
    assert setpoint(hass, "climate.salon") == 18.0
    assert hass.states.get("switch.chauffe_eau").state == "off"

    # Power loss at 19:45
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    # 23:50: HA boots, Hilo hasn't reconnected yet
    freezer.move_to(local(23, 50))
    hass.states.async_set("climate.salon", "unavailable", {})
    hass.states.async_set("switch.chauffe_eau", "unavailable", {})
    hass.states.async_set("sensor.defi_hilo", "unknown", {})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _status(hass).attributes["pending_restore"] == {"climate.salon": 21.0}

    # Hilo reconnects; the thermostat still holds the reduced setpoint
    hass.states.async_set("climate.salon", "heat", {"temperature": 18.0, "target_temp_step": 0.5})
    hass.states.async_set("switch.chauffe_eau", "off")
    hass.states.async_set("sensor.defi_hilo", "off", {"next_events": []})
    await _goto(hass, freezer, local(23, 51))
    assert setpoint(hass, "climate.salon") == 21.0
    assert hass.states.get("switch.chauffe_eau").state == "on"
    assert _status(hass).attributes["pending_restore"] == {}
    assert _status(hass).state == "scheduled"


async def _run_day(hass, freezer, **extra):
    await hass.config.async_set_time_zone(TZ)
    freezer.move_to(local(3, 0))
    hass.states.async_set("sensor.defi_hilo", "off", {"next_events": []})
    hass.states.async_set("climate.salon", "heat", {"temperature": 21.0, "target_temp_step": 0.5})
    hass.states.async_set("climate.chambre", "heat", {"temperature": 19.0, "target_temp_step": 0.5})

    async def set_temp(call: ServiceCall):
        st = hass.states.get(call.data["entity_id"])
        hass.states.async_set(call.data["entity_id"], st.state, {**st.attributes, "temperature": call.data["temperature"]})

    hass.services.async_register("climate", "set_temperature", set_temp)
    entry = MockConfigEntry(domain=DOMAIN, title="Mini défis Hilo", data={**CONFIG, **extra})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    seen = {}
    for name, when in (("am_pre", local(5, 30)), ("am_red", local(7, 0)), ("am_after", local(11, 0)),
                       ("pm_pre", local(15, 30)), ("pm_red", local(17, 0)), ("pm_after", local(21, 0))):
        await _goto(hass, freezer, when)
        seen[name] = (setpoint(hass, "climate.salon"), setpoint(hass, "climate.chambre"))
    return seen


async def test_evening_uses_its_own_temperatures(hass, freezer) -> None:
    seen = await _run_day(hass, freezer, pm_separate_temperatures=True, pm_preheat_offset=0.5,
                          pm_reduction_offset=2.0, pm_min_temperature=17.5)
    # Morning: +1 / -3 / floor 15
    assert seen["am_pre"] == (22.0, 20.0)
    assert seen["am_red"] == (18.0, 16.0)
    assert seen["am_after"] == (21.0, 19.0)
    # Evening: +0.5 / -2 / floor 17.5
    assert seen["pm_pre"] == (21.5, 19.5)
    assert seen["pm_red"] == (19.0, 17.5)
    assert seen["pm_after"] == (21.0, 19.0)


async def test_evening_same_as_morning_when_unchecked(hass, freezer) -> None:
    seen = await _run_day(hass, freezer, pm_separate_temperatures=False, pm_reduction_offset=2.0)
    assert seen["pm_red"] == seen["am_red"] == (18.0, 16.0)
