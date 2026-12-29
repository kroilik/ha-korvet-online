from uuid import UUID

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import config_validation as cv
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
            self.credentials = {k: user_input[k] for k in ("username", "password")}
            self.client = Client(
                async_get_clientsession(self.hass), {**self.credentials, "gates": {}}
            )
            self.choices = {}
            try:
                await self.client.login()
            except Auth:
                errors["base"] = "invalid_auth"
            except Error:
                errors["base"] = "cannot_connect"
            else:
                try:
                    self.choices = await self.client.discover()
                except Error:
                    return await self.async_step_manual(reason="catalog_error")
                if not self.choices:
                    return await self.async_step_manual(reason="empty_catalog")
                return await self.async_step_select()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("username"): str,
                    vol.Required("password"): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_select(self, user_input=None):
        errors = {}
        if user_input is not None:
            if user_input.get("manual"):
                return await self.async_step_manual()
            ids = user_input.get("devices", [])
            if not isinstance(ids, list) or not all(
                isinstance(k, str) and k in self.choices for k in ids
            ):
                errors["base"] = "invalid_devices"
            else:
                errors = await self._validate(ids)
                if not errors:
                    return await self.async_step_confirm()
        options = {k: f"{v} · {k[:8]}" for k, v in self.choices.items()}
        return self.async_show_form(
            step_id="select",
            data_schema=vol.Schema(
                {
                    vol.Optional("devices", default=list): cv.multi_select(options),
                    vol.Optional("manual", default=False): bool,
                }
            ),
            errors=errors,
        )

    async def async_step_manual(self, user_input=None, *, reason=None):
        errors = {"base": reason} if reason else {}
        if user_input is not None:
            try:
                ids = [str(UUID(k.strip())) for k in user_input["devices"].split(",")]
            except ValueError:
                errors["base"] = "invalid_devices"
            else:
                errors = await self._validate(ids)
                if not errors:
                    return await self.async_step_confirm()
        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(
                {
                    vol.Required("devices"): str,
                }
            ),
            errors=errors,
        )

    async def _validate(self, ids):
        if not 1 <= len(ids) <= 10 or len(set(ids)) != len(ids):
            return {"base": "invalid_devices"}
        self.client.gates = dict.fromkeys(ids, "")
        names = {}
        try:
            for gate in ids:
                _, names[gate] = await self.client.status(gate)
        except Auth:
            return {"base": "invalid_auth"}
        except Error:
            return {"base": "device_error"}
        self.pending = {**self.credentials, "gates": names}
        return {}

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
