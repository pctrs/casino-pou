import asyncio
import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from urllib.parse import urlencode

from aiohttp.test_utils import TestClient, TestServer

from casino.db import Database
from casino.web import create_app

TOKEN = "123456:TEST"


def init_data(user_id=1, name="tester", token=TOKEN, age=0):
    fields = {
        "auth_date": str(int(time.time()) - age),
        "user": json.dumps({"id": user_id, "first_name": name}),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


class AppTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "data", "test.db")
        self.client = TestClient(TestServer(create_app(Database(self.path), TOKEN)))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.dir.cleanup()

    async def call(self, method, path, data=None):
        headers = {"Authorization": f"tma {data or init_data()}"}
        response = await self.client.request(method, path, headers=headers)
        return response.status, await response.json()

    async def test_rejects_bad_auth(self):
        response = await self.client.get("/api/state")
        self.assertEqual(response.status, 401)
        for data in (init_data(token="1:OTHER"), init_data(age=90_000), init_data() + "x"):
            status, _ = await self.call("GET", "/api/state", data)
            self.assertEqual(status, 401)

    async def test_daily_once_even_in_parallel(self):
        await self.call("GET", "/api/state")
        results = await asyncio.gather(*(self.call("POST", "/api/daily") for _ in range(10)))
        self.assertEqual(sorted(s for s, _ in results), [200] + [409] * 9)
        _, state = await self.call("GET", "/api/state")
        self.assertEqual(state["points"], 25)

    async def test_wheel_once_and_progress_survives_restart(self):
        status, first = await self.call("POST", "/api/wheel")
        self.assertEqual(status, 200)
        self.assertEqual((await self.call("POST", "/api/wheel"))[0], 409)
        self.assertEqual(Database(self.path).profile(1)["points"], first["prize"])

    async def test_top_is_ten_and_hides_ids(self):
        for user_id in range(1, 13):
            await self.call("GET", "/api/state", init_data(user_id, f"p{user_id}"))
        _, body = await self.call("GET", "/api/top")
        self.assertEqual(len(body["players"]), 10)
        self.assertEqual(set(body["players"][0]), {"name", "points", "me"})

    def test_parallel_threads_claim_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from casino.db import Cooldown

        db = Database(self.path)
        db.register(5, "x")

        def claim(_):
            try:
                return db.claim_daily(5)
            except Cooldown:
                return 0

        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(sum(pool.map(claim, range(16))), 25)


if __name__ == "__main__":
    unittest.main()
