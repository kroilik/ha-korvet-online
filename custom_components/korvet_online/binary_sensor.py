from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)

from . import GateEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        Online(entry.runtime_data, gate) for gate in entry.runtime_data.client.gates
    )


class Online(GateEntity, BinarySensorEntity):
    _attr_name = "Связь"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def is_on(self):
        return self.coordinator.data.get(self.gate, (None, ""))[0]
