"""Persistent user settings for the Xiaomi Smart Kettle integration."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .protocol import (
    HEAT_TEMPERATURE_MAX,
    HEAT_TEMPERATURE_MIN,
    KEEP_WARM_TEMPERATURE_MAX,
    KEEP_WARM_TEMPERATURE_MIN,
)

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
STORAGE_KEY_PREFIX = f"{DOMAIN}.settings"

HEAT_TARGET = "heat_target"
DEVICE_SETTINGS = (
    "auto_keep_warm",
    "keep_warm_temperature",
    "keep_warm_time",
    "lift_remember_temp",
    "boiling_reminder",
    "keep_warm_reminder",
    "no_disturb",
)
_BOOLEAN_SETTINGS = frozenset(
    {
        "auto_keep_warm",
        "lift_remember_temp",
        "boiling_reminder",
        "keep_warm_reminder",
        "no_disturb",
    }
)


class KettleSettingsStore:
    """Persist the settings owned by Home Assistant for one kettle."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        key = f"{STORAGE_KEY_PREFIX}.{entry.entry_id}"
        self._store: Store[dict[str, Any]] = Store(
            hass,
            STORAGE_VERSION,
            key,
        )

    async def async_load(self) -> dict[str, Any]:
        """Load and validate the previously persisted settings."""
        try:
            stored = await self._store.async_load()
        except HomeAssistantError as err:
            _LOGGER.error("Failed to load kettle settings: %s", err)
            return {}

        if not isinstance(stored, dict):
            return {}

        settings = stored.get("settings", stored)
        if not isinstance(settings, dict):
            _LOGGER.warning("Ignoring invalid persisted kettle settings")
            return {}

        return _validate_settings(settings)

    async def async_save(self, settings: Mapping[str, Any]) -> None:
        """Persist validated settings."""
        await self._store.async_save({"settings": dict(settings)})


def extract_persistent_settings(
    values: Mapping[str, Any],
    heat_target: int | None,
) -> dict[str, Any]:
    """Extract persistent settings from a successful kettle read."""
    settings = {
        name: values[name]
        for name in DEVICE_SETTINGS
        if values.get(name) is not None
    }
    if heat_target is not None:
        settings[HEAT_TARGET] = heat_target
    return _validate_settings(settings)


def _validate_settings(settings: Mapping[str, Any]) -> dict[str, Any]:
    """Keep only settings with values accepted by the integration."""
    validated: dict[str, Any] = {}

    for name in _BOOLEAN_SETTINGS:
        value = settings.get(name)
        if isinstance(value, bool):
            validated[name] = value

    for name in ("heat_target", "keep_warm_temperature", "keep_warm_time"):
        value = settings.get(name)
        if isinstance(value, bool) or not isinstance(value, int):
            continue
        if name == HEAT_TARGET and not (
            HEAT_TEMPERATURE_MIN <= value <= HEAT_TEMPERATURE_MAX
        ):
            continue
        if name == "keep_warm_temperature" and not (
            KEEP_WARM_TEMPERATURE_MIN <= value <= KEEP_WARM_TEMPERATURE_MAX
        ):
            continue
        if name == "keep_warm_time" and not (60 <= value <= 1440 and value % 30 == 0):
            continue
        validated[name] = value

    return validated
