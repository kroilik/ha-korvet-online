from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

from . import GateEntity
from .api import Error


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        Open(entry.runtime_data, gate) for gate in entry.runtime_data.client.gates
    )


class Open(GateEntity, ButtonEntity):
    _attr_name = "Открыть"
    _attr_icon = "mdi:boom-gate-up"

    @property
    def available(self):
        if not super().available:
            return False
        return self.coordinator.data[self.gate][0]

    async def async_press(self):
        try:
            await self.coordinator.client.open_gate(self.gate)
        except Error as exc:
            raise HomeAssistantError(str(exc)) from exc
