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

    device.state[(2, 4)] = 85
    kettle.read()

    assert kettle.heat_target == 85


def _create_coordinator(hass, config_entry) -> KettleCoordinator:
    """Create a coordinator without invoking the ConfigEntry lifecycle."""
    return KettleCoordinator(hass, config_entry)


@pytest.mark.asyncio
async def test_coordinator_restores_persistent_settings(
    hass,
    config_entry,
    device,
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
    coordinator = _create_coordinator(hass, config_entry)
    coordinator._persistent_settings = restored.copy()

    data = await coordinator._async_restore_settings(coordinator.kettle.read())

    assert coordinator.heat_target == 82
    assert data["auto_keep_warm"] is False
    assert data["keep_warm_temperature"] == 65
    assert data["keep_warm_time"] == 90
    assert data["lift_remember_temp"] is False
    assert data["boiling_reminder"] is True
    assert data["keep_warm_reminder"] is True
    assert data["no_disturb"] is True
    assert device.state[(2, 5)] is False
    assert device.state[(2, 6)] == 65
    assert device.state[(3, 1)] == 90
    assert device.state[(3, 4)] is False
    assert device.state[(3, 5)] is True
    assert device.state[(3, 6)] is True
    assert device.state[(6, 1)] is True
    assert coordinator._restore_complete is True


@pytest.mark.asyncio
async def test_external_setting_change_is_persisted(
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
    coordinator = _create_coordinator(hass, config_entry)
    coordinator._persistent_settings = restored.copy()

    await coordinator._async_restore_settings(coordinator.kettle.read())

    save = AsyncMock()
    monkeypatch.setattr(coordinator._settings_store, "async_save", save)

    device.state[(2, 5)] = True
    data = await coordinator._async_update_data()

    assert data["auto_keep_warm"] is True
    assert coordinator._persistent_settings["auto_keep_warm"] is True
    save.assert_awaited_once_with(coordinator._persistent_settings)
