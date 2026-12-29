from uuid import UUID

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from . import DOMAIN
from .api import Auth, Client, Error


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                ids = [str(UUID(k.strip())) for k in user_input["devices"].split(",")]
                if not 1 <= len(ids) <= 10 or len(set(ids)) != len(ids):
                    raise ValueError
            except ValueError:
                errors["devices"] = "invalid_devices"
            else:
                data = dict(user_input)
                del data["devices"]
                data["gates"] = dict.fromkeys(ids, "")
                client = Client(async_get_clientsession(self.hass), data)
                try:
                    for gate in ids:
                        _, name = await client.status(gate)
                        data["gates"][gate] = name
                except Auth:
                    errors["base"] = "invalid_auth"
                except Error:
                    errors["base"] = "cannot_connect"
                else:
                    self.pending = data
                    return await self.async_step_confirm()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("username"): str,
                    vol.Required("password"): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                    vol.Required("devices"): str,
                }
            ),
            errors=errors,
        )

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="Korvet Online", data=self.pending)
        names = "\n\n".join(
            f"{key[:8]} — {name}" for key, name in self.pending["gates"].items()
        )
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders={"gates": names},
        )
