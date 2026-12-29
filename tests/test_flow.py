"""Run with Home Assistant installed. All Korvet requests are simulated."""

import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import homeassistant  # noqa: F401
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("Install Home Assistant to test config flow") from exc

from custom_components.korvet_online import config_flow as cf


class TestFlow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.flow = cf.Flow()
        self.flow.hass = object()
        self.flow.context = {"source": "user"}
        self.a, self.b = str(uuid4()), str(uuid4())
        self.user = {"username": "demo", "password": "demo"}
        self.login = {"token": "demo"}
        self.catalog = {
            "ok": True,
            "devices": [
                {"id": key, "label": name, "relay1": True}
                for key, name in [(self.a, "West"), (self.b, "East")]
            ],
        }
        self.attrs = [
            {"key": "active", "value": True},
            {"key": "Relay1_Name", "value": "East gate"},
        ]
        session = patch.object(cf, "async_get_clientsession", return_value=None)
        session.start()
        self.addCleanup(session.stop)
        request = patch.object(cf.Client, "request", new_callable=AsyncMock)
        self.req = request.start()
        self.addCleanup(request.stop)

    async def test_only_selected_saved(self):
        self.req.side_effect = [self.login, self.catalog, self.attrs]
        form = await self.flow.async_step_user(self.user)
        self.assertEqual(form["step_id"], "select")
        selected = form["data_schema"]({"devices": [self.b]})
        check = await self.flow.async_step_select(selected)
        self.assertEqual(check["step_id"], "confirm")
        entry = await self.flow.async_step_confirm({})
        self.assertEqual(entry["data"], {**self.user, "gates": {self.b: "East gate"}})
        self.assertEqual(self.req.await_count, 3)
        self.assertEqual(self.req.call_args.args[0], "GET")
        self.assertIn(self.b, self.req.call_args.args[1])

    async def test_manual_fallback(self):
        for catalog in [cf.Error(), {"ok": True, "devices": []}]:
            self.req.side_effect = [self.login, catalog, self.attrs]
            form = await self.flow.async_step_user(self.user)
            self.assertEqual(form["step_id"], "manual")
            result = await self.flow.async_step_manual({"devices": self.b})
            self.assertEqual(result["step_id"], "confirm")

    async def test_invalid_selection(self):
        self.req.side_effect = [self.login, self.catalog]
        form = await self.flow.async_step_user(self.user)
        for selection in [[], [self.a, self.a], [str(uuid4())]]:
            result = await self.flow.async_step_select({"devices": selection})
            self.assertEqual(result["errors"]["base"], "invalid_devices")
        result = await self.flow.async_step_select(
            form["data_schema"]({"manual": True})
        )
        self.assertEqual(result["step_id"], "manual")
        self.assertEqual(self.req.await_count, 2)

    async def test_invalid_login(self):
        self.req.side_effect = cf.Auth()
        result = await self.flow.async_step_user(self.user)
        self.assertEqual(result["errors"]["base"], "invalid_auth")
        self.assertEqual(self.req.await_count, 1)

    async def test_checkbox_schema(self):
        from probatio import to_field_list

        self.req.side_effect = [self.login, self.catalog]
        form = await self.flow.async_step_user(self.user)
        controls = to_field_list(
            form["data_schema"], custom_serializer=cf.cv.custom_serializer
        )
        self.assertEqual(controls[0]["type"], "multi_select")
        self.assertEqual(controls[0]["default"], [])
        self.assertEqual(set(controls[0]["options"]), {self.a, self.b})

    async def test_mismatch_and_limits(self):
        self.req.side_effect = [self.login, self.catalog, cf.Error()]
        await self.flow.async_step_user(self.user)
        for value in ["invalid", ",".join(str(uuid4()) for _ in range(11))]:
            result = await self.flow.async_step_manual({"devices": value})
            self.assertEqual(result["errors"]["base"], "invalid_devices")
        result = await self.flow.async_step_select({"devices": [self.a]})
        self.assertEqual(result["errors"]["base"], "device_error")
        self.assertFalse(hasattr(self.flow, "pending"))
