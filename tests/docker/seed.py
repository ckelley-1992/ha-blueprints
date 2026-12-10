"""Runs inside the test container: creates the login, sets example prices, and
backfills two weeks of made-up statistics so the dashboard has data to show."""

import asyncio
import datetime as dt
import pathlib
import random
import sys

import aiohttp

sys.path.insert(0, "/config/ha-blueprints/hvac")
import generate  # noqa: E402

URL = "http://localhost:8123"
CLIENT = f"{URL}/"
# Throwaway login for a container that only listens on this computer.
USERNAME, PASSWORD = "test", "ha-blueprints-test"

# Made-up numbers for whatever is in hvac/units.yaml.
PRICES = {"kWh": 0.30, "gal": 4.00, "therm": 1.50, "CCF": 1.50, "lb": 0.20, "bag": 8.00, "ton": 400}
USES = {"kW": 3, "W": 1500, "gal/h": 0.9, "BTU/h": 100_000, "therm/h": 1, "lb/h": 2}
DAYS = 14
EQUIPMENT = generate.load(pathlib.Path("/config/ha-blueprints/hvac/units.yaml"))
VALUES = {f["price_id"]: f["start"] or PRICES[f["per"]] for f in EQUIPMENT["fuels"]}
VALUES |= {box["uses_id"]: box["start"] or USES[box["unit"]]
           for u in EQUIPMENT["units"] for box in (u, u["after"]) if box}


async def login(http):
    async with http.get(f"{URL}/api/onboarding") as r:
        done = {s["step"] for s in await r.json() if s["done"]}
    if "user" in done:
        raise SystemExit("Already set up; run tests/docker.sh up for a fresh one.")
    body = {"name": "Test", "username": USERNAME, "password": PASSWORD, "client_id": CLIENT, "language": "en"}
    async with http.post(f"{URL}/api/onboarding/users", json=body) as r:
        r.raise_for_status()
        code = (await r.json())["auth_code"]
    form = {"grant_type": "authorization_code", "code": code, "client_id": CLIENT}
    async with http.post(f"{URL}/auth/token", data=form) as r:
        r.raise_for_status()
        token = (await r.json())["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    for step, data in (("core_config", {}), ("analytics", {}),
                       ("integration", {"client_id": CLIENT, "redirect_uri": CLIENT})):
        async with http.post(f"{URL}/api/onboarding/{step}", json=data, headers=headers) as r:
            r.raise_for_status()
    return token


async def main():
    async with aiohttp.ClientSession() as http:
        token = await login(http)
        async with http.ws_connect(f"{URL}/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": token})
            assert (await ws.receive_json())["type"] == "auth_ok"
            count = 0

            async def call(**msg):
                nonlocal count
                count += 1
                await ws.send_json({"id": count, **msg})
                while (reply := await ws.receive_json()).get("id") != count:
                    pass
                if not reply["success"]:
                    raise SystemExit(f"{msg['type']} failed: {reply['error']}")
                return reply["result"]

            for key, value in VALUES.items():
                await call(type="call_service", domain="input_number", service="set_value",
                           target={"entity_id": f"input_number.{key}"}, service_data={"value": value})

            # Counts up to 0, where the live sensors start, so history joins up.
            now = dt.datetime.now(dt.UTC).replace(minute=0, second=0, microsecond=0)
            hours = [now - dt.timedelta(hours=h) for h in range(DAYS * 24, 0, -1)]
            rng = random.Random(1)
            series = {}
            total = [0.0] * len(hours)
            for number, u in enumerate(EQUIPMENT["units"]):
                unit, share = u["id"], (0.15, 0.55, 0.30, 0.04, 0.02)[number % 5]
                price = VALUES[u["uses_id"]] * u["factor"] * VALUES[u["fuel"]["price_id"]]
                ran = [min(1.0, max(0.0, rng.gauss(share, share / 2))) for _ in hours]
                series[f"sensor.{unit}_hours"] = ("h", "duration", ran)
                series[f"sensor.{unit}_cost"] = (EQUIPMENT["currency"], None, [r * price for r in ran])
                total = [t + r * price for t, r in zip(total, ran)]
            series["sensor.heating_and_cooling_cost"] = (EQUIPMENT["currency"], None, total)
            for entity, (unit, unit_class, steps) in series.items():
                running = -sum(steps)
                # HA measures from 0 when a period starts before the first
                # reading, so put one far enough back that "this year" adds up.
                long_ago = hours[0] - dt.timedelta(days=3 * 365)
                stats = [{"start": long_ago.isoformat(), "state": running, "sum": running}]
                for start, step in zip(hours, steps):
                    running += step
                    stats.append({"start": start.isoformat(), "state": running, "sum": running})
                await call(type="recorder/import_statistics", stats=stats, metadata={
                    "has_mean": False, "mean_type": 0, "has_sum": True, "name": None, "source": "recorder",
                    "statistic_id": entity, "unit_class": unit_class, "unit_of_measurement": unit})
    print("Seeded. Log in with the username and password at the top of tests/docker/seed.py.")


asyncio.run(main())
