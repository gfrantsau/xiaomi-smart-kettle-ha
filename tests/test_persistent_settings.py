"""Tests for persistent kettle settings."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from custom_components.xiaomi_smart_kettle.coordinator import KettleCoordinator
from custom_components.xiaomi_smart_kettle.protocol import Kettle
from custom_components.xiaomi_smart_kettle.storage import extract_persistent_settings


def test_extract_persistent_settings() -> None:
    values = {
        "auto_keep_warm": True,
        "keep_warm_temperature": 65,
        "keep_warm_time": 120,
        "lift_remember_temp": False,
        "boiling_reminder": True,
        "keep_warm_reminder": False,
        "no_disturb": True,
    }

    assert extract_persistent_settings(values, 82) == {
        "heat_target": 82,
        **values,
    }


def test_extract_persistent_settings_discards_invalid_values() -> None:
    values = {
        "auto_keep_warm": 1,
        "keep_warm_temperature": 91,
        "keep_warm_time": 61,
        "lift_remember_temp": False,
    }

    assert extract_persistent_settings(values, 120) == {"lift_remember_temp": False}


def test_restored_heat_target_remains_authoritative(device) -> None:
    device.state[(2, 4)] = 70
    device.state[(3, 11)] = 0
    kettle = Kettle(device.send)
    kettle.restore_heat_target(82)
    kettle.read()

    assert kettle.heat_target == 82

    device.state[(2, 4)] = 82
    kettle.read()

    assert kettle.heat_target == 82


async def _async_setup_integration(hass, config_entry, monkeypatch):
    coordinator_ref: dict[str, KettleCoordinator] = {}
    original_async_setup = KettleCoordinator.async_setup

    async def capture_async_setup(self: KettleCoordinator) -> None:
        coordinator_ref["coordinator"] = self
        await original_async_setup(self)

    monkeypatch.setattr(KettleCoordinator, "async_setup", capture_async_setup)

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    return coordinator_ref["coordinator"]


@pytest.mark.asyncio
async def test_coordinator_restores_persistent_settings(
    hass,
    config_entry,
    device,
    monkeypatch,
) -> None:
    restored = {
        "heat_target": 82,
        "auto_keep_warm": False,
        "keep_warm_temperature": 65,
        "keep_warm_time": 90,
        "lift_remember_temp": False,
        "boiling_reminder": True,
        "keep_warm_reminder": True,
        "no_disturb": True,
    }
    monkeypatch.setattr(
        "custom_components.xiaomi_smart_kettle.storage.KettleSettingsStore.async_load",
        AsyncMock(return_value=restored),
    )
    save = AsyncMock()
    monkeypatch.setattr(
        "custom_components.xiaomi_smart_kettle.storage.KettleSettingsStore.async_save",
        save,
    )

    coordinator = await _async_setup_integration(hass, config_entry, monkeypatch)

    assert coordinator.heat_target == 82
    assert coordinator.data["auto_keep_warm"] is False
    assert coordinator.data["keep_warm_temperature"] == 65
    assert coordinator.data["keep_warm_time"] == 90
    assert coordinator.data["lift_remember_temp"] is False
    assert coordinator.data["boiling_reminder"] is True
    assert coordinator.data["keep_warm_reminder"] is True
    assert coordinator.data["no_disturb"] is True
    assert device.state[(2, 5)] is False
    assert device.state[(2, 6)] == 65
    assert device.state[(3, 1)] == 90
    assert device.state[(3, 4)] is False
    assert device.state[(3, 5)] is True
    assert device.state[(3, 6)] is True
    assert device.state[(6, 1)] is True
    save.assert_not_awaited()


@pytest.mark.asyncio
async def test_setting_authority_survives_stale_poll_and_adopts_external_change(
    hass,
    config_entry,
    device,
    monkeypatch,
) -> None:
    restored = {
        "heat_target": 82,
        "auto_keep_warm": False,
        "keep_warm_temperature": 65,
        "keep_warm_time": 90,
        "lift_remember_temp": False,
        "boiling_reminder": True,
        "keep_warm_reminder": True,
        "no_disturb": True,
    }
    monkeypatch.setattr(
        "custom_components.xiaomi_smart_kettle.storage.KettleSettingsStore.async_load",
        AsyncMock(return_value=restored),
    )
    save = AsyncMock()
    monkeypatch.setattr(
        "custom_components.xiaomi_smart_kettle.storage.KettleSettingsStore.async_save",
        save,
    )

    coordinator = await _async_setup_integration(hass, config_entry, monkeypatch)

    # Device reports a stale value. The restored HA value remains visible.
    device.state[(2, 5)] = True
    data = await coordinator._async_update_data()
    assert data["auto_keep_warm"] is False
    assert coordinator._persistent_settings["auto_keep_warm"] is False

    # Device eventually confirms the restored value; authority is released.
    device.state[(2, 5)] = False
    await coordinator._async_update_data()

    # A later external change is now adopted and persisted.
    device.state[(2, 5)] = True
    data = await coordinator._async_update_data()
    assert data["auto_keep_warm"] is True
    assert coordinator._persistent_settings["auto_keep_warm"] is True
