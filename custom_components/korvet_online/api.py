import asyncio
import json
import time
import uuid

import aiohttp

BASE = "https://lk.detectorsiren.ru"


class Error(Exception):
    pass


class Auth(Error):
    pass


class Client:
    def __init__(self, session, data):
        self.session = session
        self.gates = {str(uuid.UUID(k)): v for k, v in data["gates"].items()}
        self.credentials = {k: data[k] for k in ("username", "password")}
        self.token = self.refresh = None
        self.lock = asyncio.Lock()
        self.until = 0

    async def request(self, method, path, body=None, auth=True):
        headers = {"X-Authorization": f"Bearer {self.token}"} if auth else {}
        try:
            async with self.session.request(
                method,
                BASE + path,
                json=body,
                headers=headers,
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=8),
            ) as response:
                if response.status == 401 or (
                    not auth and response.status in (400, 403)
                ):
                    raise Auth("Нужно проверить вход в Корвет")
                if response.status != 200:
                    raise Error(f"Корвет вернул HTTP {response.status}")
                return json.loads(await response.read())
        except (aiohttp.ClientError, TimeoutError, ValueError):
            raise Error("Нет достоверного ответа Корвета") from None

    async def login(self):
        result = None
        if self.refresh:
            try:
                result = await self.request(
                    "POST", "/api/auth/token", {"refreshToken": self.refresh}, False
                )
            except Auth:
                self.refresh = None
        if result is None:
            result = await self.request(
                "POST", "/api/auth/login", self.credentials, False
            )
        if (
            not isinstance(result, dict)
            or not isinstance(result.get("token"), str)
            or not result["token"].strip()
            or not isinstance(result.get("refreshToken") or "", str)
            or result.get("scope") == "PRE_VERIFICATION_TOKEN"
        ):
            raise Auth("Проверьте вход или второй фактор")
        self.token, self.refresh = result["token"], result.get("refreshToken")

    async def discover(self):
        """Read the resident's catalog without changing the configured gates."""
        async with self.lock:
            if not self.token:
                await self.login()
            result = await self.request("POST", "/korvet-api/v2/resident/catalog", {})
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise Error("Catalog unavailable")
        devices = result.get("devices")
        if not isinstance(devices, list):
            raise Error("Invalid device list")
        choices = {}
        for device in devices:
            if not isinstance(device, dict) or device.get("relay1") is not True:
                continue
            try:
                gate = str(uuid.UUID(str(device.get("id"))))
            except ValueError:
                continue
            for key in ("label", "name"):
                label = device.get(key)
                if isinstance(label, str) and label.strip():
                    choices.setdefault(gate, label.strip())
                    break
        return choices

    async def status(self, gate):
        if gate not in self.gates:
            raise Error("Неизвестное устройство")
        path = f"/api/plugins/telemetry/DEVICE/{gate}/values/attributes/SERVER_SCOPE?keys=active,Relay1_Name,Relay2_Name,Relay1_Kind,Relay2_Kind"
        async with self.lock:
            if not self.token:
                await self.login()
            try:
                items = await self.request("GET", path)
            except Auth:
                await self.login()
                items = await self.request("GET", path)
        if not isinstance(items, list):
            raise Error("Неожиданный формат атрибутов")
        attrs = {}
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("key"), str):
                raise Error("Некорректный атрибут устройства")
            key = item["key"]
            if key in attrs:
                raise Error("Повторяющийся атрибут устройства")
            attrs[key] = item.get("value")
        active = str(attrs.get("active")).lower()
        if active not in ("true", "false"):
            raise Error("Нет признака связи")
        raw_name = attrs.get("Relay1_Name")
        name = raw_name.strip() if isinstance(raw_name, str) else ""
        if not name or (self.gates[gate] and name != self.gates[gate]):
            raise Error("Relay1 missing or renamed")
        return active == "true", name

    async def open_gate(self, gate):
        if time.monotonic() < self.until:
            raise Error("Подождите 20 секунд перед следующей командой")
        self.until = float("inf")
        try:
            online, _ = await self.status(gate)
            if not self.gates[gate] or not online:
                raise Error("Нет связи с воротами")
            result = await self.request(
                "POST",
                "/korvet-api/v2/operations/execute",
                {
                    "requestId": str(uuid.uuid4()),
                    "method": "POST",
                    "path": f"/api/plugins/telemetry/DEVICE/{gate}/SHARED_SCOPE",
                    "body": {"Relay1": "true"},
                },
            )
            if result is not None:
                raise Error("Неожиданный ответ, проверьте ворота")
        finally:
            self.until = time.monotonic() + 20
