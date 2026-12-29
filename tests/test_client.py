import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components" / "korvet_online")
)
from api import Auth, Client, Error


class TestClient(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.gate = str(uuid4())
        self.c = Client(
            None, {"username": "demo", "password": "demo", "gates": {self.gate: "Gate"}}
        )
        self.c.token = "demo"
        self.ok = [
            {"key": "active", "value": True},
            {"key": "Relay1_Name", "value": "Gate"},
        ]

    async def test_refresh(self):
        self.c.refresh = "old"
        self.c.request = AsyncMock(side_effect=[Auth(), {"token": "new"}, self.ok])
        self.assertEqual(await self.c.status(self.gate), (True, "Gate"))
        self.assertEqual(self.c.token, "new")

    async def test_offline_or_renamed(self):
        for attrs in [
            [],
            self.ok + [{"key": "active", "value": False}],
            self.ok + [{"key": "Relay1_Name", "value": "Other"}],
        ]:
            self.c.until = 0
            self.c.request = AsyncMock(return_value=attrs)
            with self.assertRaises(Error):
                await self.c.open_gate(self.gate)
            self.assertEqual(self.c.request.call_count, 1)

    async def test_no_retry(self):
        for result in [None, Error()]:
            self.c.until = 0
            self.c.request = AsyncMock(side_effect=[self.ok, result])
            if result:
                with self.assertRaises(Error):
                    await self.c.open_gate(self.gate)
            else:
                await self.c.open_gate(self.gate)
            with self.assertRaises(Error):
                await self.c.open_gate(self.gate)
            self.assertEqual(self.c.request.call_count, 2)
            self.assertEqual(
                self.c.request.call_args.args[2]["body"], {"Relay1": "true"}
            )

    async def test_unconfigured_gate(self):
        self.c.request = AsyncMock()
        with self.assertRaises(Error):
            await self.c.open_gate(str(uuid4()))
        self.c.request.assert_not_called()
