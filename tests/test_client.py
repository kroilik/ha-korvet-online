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
            [{"key": "active", "value": False}, self.ok[1]],
            [self.ok[0], {"key": "Relay1_Name", "value": "Other"}],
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

    async def test_invalid_attributes(self):
        for extra in (
            {"key": "Relay1_Name", "value": 123},
            {"key": [], "value": "broken"},
            {"key": "active", "value": False},
        ):
            self.c.gates[self.gate] = ""
            self.c.request = AsyncMock(
                return_value=[self.ok[0], extra]
                if extra["key"] == "Relay1_Name"
                else self.ok + [extra]
            )
            with self.assertRaises(Error):
                await self.c.status(self.gate)

    async def test_bad_token(self):
        self.c.request = AsyncMock(return_value={"token": ["wrong"]})
        with self.assertRaises(Auth):
            await self.c.login()

    async def test_response_body(self):
        from unittest.mock import MagicMock

        self.c.session = MagicMock()
        response = self.c.session.request.return_value.__aenter__.return_value
        response.status = 200
        response.read = AsyncMock(return_value=b"")
        with self.assertRaises(Error):
            await self.c.request("POST", "/test")
        response.read.return_value = b"null"
        self.assertIsNone(await self.c.request("POST", "/test"))

    async def test_concurrent_commands(self):
        import asyncio

        entered = asyncio.Event()
        release = asyncio.Event()

        async def respond(method, *args):
            if method == "GET":
                entered.set()
                await release.wait()
                return self.ok
            return None

        self.c.request = AsyncMock(side_effect=respond)
        task = asyncio.create_task(self.c.open_gate(self.gate))
        await asyncio.wait_for(entered.wait(), 1)
        try:
            with self.assertRaises(Error):
                await self.c.open_gate(self.gate)
        finally:
            release.set()
            await task
        self.assertEqual(self.c.request.call_count, 2)
