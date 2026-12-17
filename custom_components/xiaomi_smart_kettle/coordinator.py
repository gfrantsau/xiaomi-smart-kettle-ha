from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_TOKEN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from miio import Device
from miio.exceptions import DeviceException

from .const import DOMAIN, UPDATE_INTERVAL_SECONDS
from .protocol import Kettle, KettleError, KettleRejectedError, KettleStateError
from .storage import (
    DEVICE_SETTINGS,
    HEAT_TARGET,
    KettleSettingsStore,
    extract_persistent_settings,
)

_LOGGER = logging.getLogger(__name__)

type KettleConfigEntry = ConfigEntry[KettleCoordinator]


class KettleCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinate device polling and the kettle's persistent desired state."""

    config_entry: KettleConfigEntry

    def __init__(self, hass: HomeAssistant, entry: KettleConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=UPDATE_INTERVAL_SECONDS),
            config_entry=entry,
        )
        self.host = entry.data[CONF_HOST]
        self.kettle = Kettle(Device(self.host, entry.data[CONF_TOKEN]).send)
        self._settings_store = KettleSettingsStore(hass, entry)
        self._persistent_settings: dict[str, Any] = {}
        self._authoritative_settings: set[str] = set()
        self._restore_complete = False

    async def async_setup(self) -> None:
        """Load persistent settings before the first device refresh."""
        self._persistent_settings = await self._settings_store.async_load()
        self._authoritative_settings.update(
            name for name in DEVICE_SETTINGS if name in self._persistent_settings
        )
        if (heat_target := self._persistent_settings.get(HEAT_TARGET)) is not None:
            self.kettle.restore_heat_target(heat_target)

        await self.async_config_entry_first_refresh()

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            data = await self.hass.async_add_executor_job(self.kettle.read)
        except DeviceException as err:
            raise UpdateFailed(
                f"No response from kettle at {self.host}: {err}"
            ) from err

        if not self._persistent_settings:
            await self._async_adopt_device_settings(data)
        elif not self._restore_complete:
            data = await self._async_restore_settings(data)
        else:
            data = await self._async_sync_persistent_settings(data)

        return data

    async def _async_restore_settings(self, data: dict[str, Any]) -> dict[str, Any]:
        """Restore HA-owned settings and reconcile safe device properties."""
        if (heat_target := self._persistent_settings.get(HEAT_TARGET)) is not None:
            self.kettle.restore_heat_target(heat_target)

        # Writing target_temperature starts Heat, so the persisted Heat target
        # stays inside HA and is deliberately excluded from startup writes.
        desired_device = {
            name: self._persistent_settings[name]
            for name in DEVICE_SETTINGS
            if name in self._persistent_settings
        }
        to_write = {
            name: value
            for name, value in desired_device.items()
            if data.get(name) != value
        }

        if to_write:
            try:
                await self.hass.async_add_executor_job(self.kettle.write, to_write)
            except DeviceException as err:
                _LOGGER.warning(
                    "Could not restore kettle settings on %s: %s",
                    self.host,
                    err,
                )
                return {**data, **desired_device}
            except KettleError as err:
                _LOGGER.warning(
                    "Kettle rejected restored settings on %s: %s",
                    self.host,
                    err,
                )
                return {**data, **desired_device}

        self._restore_complete = True
        return {**data, **desired_device}

    async def _async_adopt_device_settings(self, data: Mapping[str, Any]) -> None:
        """Create the persistent baseline on first use of the integration."""
        settings = extract_persistent_settings(data, self.kettle.heat_target)
        self._persistent_settings = settings
        self._authoritative_settings.clear()
        if settings:
            await self._settings_store.async_save(settings)
        self._restore_complete = True

    async def _async_sync_persistent_settings(
        self, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Sync device changes without overwriting pending HA-owned values."""
        changed = False

        heat_target = self.kettle.heat_target
        if (
            heat_target is not None
            and self._persistent_settings.get(HEAT_TARGET) != heat_target
        ):
            self._persistent_settings[HEAT_TARGET] = heat_target
            changed = True

        for name in tuple(self._authoritative_settings):
            desired = self._persistent_settings.get(name)
            if desired is None:
                self._authoritative_settings.discard(name)
                continue
            if data.get(name) == desired:
                self._authoritative_settings.discard(name)

        for name in DEVICE_SETTINGS:
            if name in self._authoritative_settings:
                continue
            reported = data.get(name)
            if reported is None or self._persistent_settings.get(name) == reported:
                continue
            self._persistent_settings[name] = reported
            changed = True

        if changed:
            await self._settings_store.async_save(self._persistent_settings)

        authoritative = {
            name: self._persistent_settings[name]
            for name in self._authoritative_settings
            if name in self._persistent_settings
        }
        return {**data, **authoritative}

    async def async_set_properties(self, values: Mapping[str, Any]) -> None:
        """Set kettle properties and persist any HA-owned settings."""
        changed = {
            name: value for name, value in values.items() if name in DEVICE_SETTINGS
        }
        await self._async_run(
            self.kettle.write,
            values,
            written=values,
            persistent=changed,
        )

    @property
    def heat_target(self) -> int | None:
        return self.kettle.heat_target

    async def async_set_heat_target(self, value: int) -> None:
        """Set the Heat target without starting the kettle."""
        self.kettle.set_heat_target(value)
        self._persistent_settings[HEAT_TARGET] = value
        await self._settings_store.async_save(self._persistent_settings)
        self.async_update_listeners()

    async def async_change_heat_target(self, value: int) -> None:
        """Change the target of a running Heat without restarting it."""
        await self._async_run(
            self.kettle.change_heat_target,
            value,
            written={"target_temperature": value},
            persistent={HEAT_TARGET: value},
        )

    async def async_start_heat(self) -> None:
        await self._async_run(self.kettle.start_heat)

    async def async_start_boil(self) -> None:
        await self._async_run(self.kettle.start_boil)

    async def async_stop(self) -> None:
        await self._async_run(self.kettle.stop)

    async def _async_run(
        self,
        command: Callable[..., None],
        *args: Any,
        written: Mapping[str, Any] | None = None,
        persistent: Mapping[str, Any] | None = None,
    ) -> None:
        """Run a kettle command, persist desired state, then refresh."""
        try:
            await self.hass.async_add_executor_job(command, *args)
        except DeviceException as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="cannot_communicate",
                translation_placeholders={"host": self.host, "error": str(err)},
            ) from err
        except KettleRejectedError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_rejected",
                translation_placeholders={"result": str(err.result)},
            ) from err
        except KettleStateError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="state_unknown",
                translation_placeholders={"properties": ", ".join(err.missing)},
            ) from err
        if persistent:
            self._persistent_settings.update(persistent)
            self._authoritative_settings.update(persistent)
            await self._settings_store.async_save(self._persistent_settings)
        if written:
            self.data = {**self.data, **written}
        self.async_update_listeners()
        await self.async_request_refresh()
