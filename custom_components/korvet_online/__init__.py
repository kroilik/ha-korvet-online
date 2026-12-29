import logging
from datetime import timedelta

from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import Auth, Client, Error

DOMAIN = "korvet_online"
PLATFORMS = ["button", "binary_sensor"]


async def async_setup_entry(hass, entry):
    if not entry.data.get("gates"):
        return False
    client = Client(async_get_clientsession(hass), entry.data)

    async def update():
        results = {}
        for gate in client.gates:
            try:
                results[gate] = await client.status(gate)
            except Auth as exc:
                raise UpdateFailed(str(exc)) from exc
            except Error:
                continue
        if not results:
            raise UpdateFailed("No gate status available")
        return results

    coordinator = DataUpdateCoordinator(
        hass,
        logging.getLogger(__name__),
        name=DOMAIN,
        config_entry=entry,
        update_method=update,
        update_interval=timedelta(seconds=60),
    )
    await coordinator.async_config_entry_first_refresh()
    coordinator.client = client
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


class GateEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, gate):
        super().__init__(coordinator)
        self.gate = gate
        self._attr_unique_id = f"{gate}_{type(self).__name__}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, gate)},
            "name": coordinator.client.gates[gate],
            "manufacturer": "Корвет",
        }

    @property
    def available(self):
        return super().available and self.gate in self.coordinator.data
