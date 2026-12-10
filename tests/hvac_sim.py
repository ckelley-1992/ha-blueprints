"""Run packages/hvac_runtime.yaml inside a headless Home Assistant and check the
hours and cost it adds up. run.sh speeds the test copy up: totals move every
second instead of every minute, with enough decimals to measure seconds."""

import asyncio
import pathlib
import re
import sys

import homeassistant.bootstrap as b
from homeassistant import block_async_io, runner

# Only load what the test config asks for (no frontend, network, discovery).
b.DEFAULT_INTEGRATIONS = set()
b.CRITICAL_INTEGRATIONS = set()
b.FRONTEND_INTEGRATIONS = set()
b.STAGE_0_INTEGRATIONS = []
b.STAGE_1_INTEGRATIONS = set()
b.DISCOVERY_INTEGRATIONS = ()

HEATER = "climate.garage_garage_thermostat"
PELLET = "climate.basement_basement_thermostat"
MAIN = "climate.hallway_hallway_thermostat"
SHED = "climate.150633093852703_climate"
UNITS = ["space_heater", "pellet_stove", "boiler", "central_ac", "shed_ac"]
TOTAL = "heating_and_cooling"

VALUES = {
    "hvac_price_electricity": 0.30,
    "hvac_price_oil": 4.00,
    "hvac_price_pellets": 8.00,
    "hvac_rate_space_heater": 7,
    "hvac_rate_pellet_stove": 2,
    "hvac_rate_boiler": 0.5,
    "hvac_rate_central_ac": 4,
    "hvac_rate_shed_ac": 1,
}
# USD per hour while running, worked out by hand from the values above.
PER_HOUR = {
    "space_heater": 2.10,  # 7 kW x 0.30
    "pellet_stove": 0.40,  # 2 lb/h is 1/20 of a bag, x 8.00
    "boiler": 2.00,        # 0.5 gal/h x 4.00
    "central_ac": 1.20,    # 4 kW x 0.30
    "shed_ac": 0.30,       # 1 kW x 0.30
}
TOLERANCE = 0.4  # seconds

results = []


async def main(config_dir, dashboard):
    hass = None

    async def settle(sec=0.0):
        if sec:
            await asyncio.sleep(sec)
        await hass.async_block_till_done()

    async def start():
        nonlocal hass
        hass = await b.async_setup_hass(runner.RuntimeConfig(config_dir=config_dir, skip_pip=True))
        await hass.async_start()
        await settle()
        # This can only be switched on once per process; the restart test starts HA twice.
        block_async_io.enable = lambda: None

    def st(entity):
        state = hass.states.get(entity)
        return state.state if state else None

    def num(entity):
        try:
            return float(st(entity))
        except (TypeError, ValueError):
            return 0.0

    def climate(entity, mode, action=None):
        hass.states.async_set(entity, mode, {"hvac_action": action} if action else {})

    async def all_idle():
        climate(HEATER, "heat", "idle")
        climate(PELLET, "heat", "idle")
        climate(MAIN, "heat", "idle")
        climate(SHED, "off", "off")
        await settle(0.3)

    def seconds():
        return {u: num(f"sensor.{u}_hours") * 3600 for u in UNITS}

    def cost():
        return {u: num(f"sensor.{u}_cost") for u in [*UNITS, TOTAL]}

    def gained(before, now):
        return {u: now[u] - before[u] for u in before}

    def near(value, expected, tolerance=TOLERANCE):
        return abs(value - expected) <= tolerance

    def check(label, cond, detail=""):
        results.append((label, cond))
        print(f"  {'PASS' if cond else 'FAIL'}  {label}{f'  [{detail}]' if detail else ''}")

    def show(gains):
        return " ".join(f"{u}={v:.2f}s" for u, v in gains.items())

    async def run_for(sec, *calls):
        """Start the given calls, hold them, go idle; return seconds gained per unit."""
        before = seconds()
        for call in calls:
            climate(*call)
        await settle(sec)
        await all_idle()
        return gained(before, seconds())

    def only(gains, expected):
        return all(near(v, expected.get(u, 0)) for u, v in gains.items())

    await start()

    print("H0 before any thermostat has reported")
    check("nothing is calling", all(st(f"binary_sensor.{u}_calling") == "unknown" for u in UNITS),
          str({u: st(f"binary_sensor.{u}_calling") for u in UNITS}))
    check("prices and rates start at 0", all(num(f"input_number.{k}") == 0 for k in VALUES))

    print("H1 idle never counts, even with the thermostat set to heat")
    await all_idle()
    gains = await run_for(3)
    check("no hours added", only(gains, {}), show(gains))
    check("all read off", all(st(f"binary_sensor.{u}_calling") == "off" for u in UNITS))

    print("H2 hours count before any price is set, and cost stays 0")
    gains = await run_for(4, (HEATER, "heat", "heating"))
    check("only the space heater ran, 4 s", only(gains, {"space_heater": 4}), show(gains))
    check("cost is 0", cost()["space_heater"] == 0 and cost()[TOTAL] == 0)

    for key, value in VALUES.items():
        await hass.services.async_call("input_number", "set_value",
                                       {"entity_id": f"input_number.{key}", "value": value}, blocking=True)
    await settle(0.3)

    print("H3 each thermostat drives the right unit")
    gains = await run_for(4, (PELLET, "heat", "heating"))
    check("basement heating: only the pellet stove", only(gains, {"pellet_stove": 4}), show(gains))
    gains = await run_for(4, (MAIN, "heat", "heating"))
    check("hallway heating: only the boiler", only(gains, {"boiler": 4}), show(gains))
    gains = await run_for(4, (MAIN, "cool", "cooling"))
    check("hallway cooling: only the central AC", only(gains, {"central_ac": 4}), show(gains))

    print("H4 shed AC follows the compressor when it is reported")
    gains = await run_for(3, (SHED, "cool", "cooling"))
    check("cooling counts", only(gains, {"shed_ac": 3}), show(gains))
    gains = await run_for(3, (SHED, "cool", "idle"))
    check("set to cool with the compressor off doesn't count", only(gains, {}), show(gains))
    gains = await run_for(3, (SHED, "fan_only", "fan"))
    check("fan only doesn't count", only(gains, {}), show(gains))
    gains = await run_for(3, (SHED, "auto"))
    check("auto with no action reported counts", only(gains, {"shed_ac": 3}), show(gains))
    gains = await run_for(3, (SHED, "fan_only"))
    check("fan only with no action reported doesn't count", only(gains, {}), show(gains))

    print("H5 cost = hours x rate x price, all five at once except central AC")
    before = cost()
    gains = await run_for(5, (HEATER, "heat", "heating"), (PELLET, "heat", "heating"),
                          (MAIN, "heat", "heating"), (SHED, "cool", "cooling"))
    spent = gained(before, cost())
    for unit in UNITS:
        expected = gains[unit] / 3600 * PER_HOUR[unit]
        # Hours and cost tick on separate timers, so allow 0.05 s worth of cost between them.
        check(f"{unit} cost matches its hours", near(spent[unit], expected, 0.05 / 3600 * PER_HOUR[unit]),
              f"{spent[unit]:.6f} expected {expected:.6f}")
    parts = sum(spent[u] for u in UNITS)
    check("total is the sum of the units", near(spent[TOTAL], parts, parts * 0.1),
          f"{spent[TOTAL]:.6f} parts {parts:.6f}")

    print("H6 a price change mid-call only affects what comes after")
    before = cost()["space_heater"]
    climate(HEATER, "heat", "heating")
    await settle(4)
    await hass.services.async_call("input_number", "set_value",
                                   {"entity_id": "input_number.hvac_price_electricity", "value": 0.60},
                                   blocking=True)
    await settle(4)
    await all_idle()
    spent = cost()["space_heater"] - before
    expected = (4 * 2.10 + 4 * 4.20) / 3600
    check("half at the old price, half at the new", near(spent, expected, expected * 0.1),
          f"{spent:.6f} expected {expected:.6f}")

    print("H7 thermostat goes offline mid-call")
    before = seconds()
    climate(HEATER, "heat", "heating")
    await settle(3)
    climate(HEATER, "unavailable")
    await settle(0.2)
    check("reads unknown, not off", st("binary_sensor.space_heater_calling") == "unknown")
    await settle(4)
    climate(HEATER, "heat", "heating")
    await settle(3)
    await all_idle()
    gains = gained(before, seconds())
    # The tail since the last tick (1 s here, 1 min for real) is lost on a dropout.
    check("offline time not counted, total kept, counting resumed",
          4.6 <= gains["space_heater"] <= 6.4, show({"space_heater": gains["space_heater"]}))
    climate(SHED, "unavailable")
    await settle(0.3)
    check("offline shed AC reads unknown, not running", st("binary_sensor.shed_ac_calling") == "unknown")
    await all_idle()

    print("H8 today's hours track the totals")
    today = {u: num(f"sensor.{u}_hours_today") * 3600 for u in UNITS}
    total = seconds()
    check("today matches the total on day one", all(near(today[u], total[u]) for u in UNITS), show(today))

    print("H9 entities are typed so HA keeps long-term statistics on them")
    for suffix, unit, device_class in (("hours", "h", "duration"), ("cost", "USD", "monetary")):
        for u in UNITS:
            attrs = hass.states.get(f"sensor.{u}_{suffix}").attributes
            check(f"{u}_{suffix}", attrs.get("unit_of_measurement") == unit
                  and attrs.get("device_class") == device_class and attrs.get("state_class") == "total",
                  f"{attrs.get('unit_of_measurement')} {attrs.get('device_class')} {attrs.get('state_class')}")

    print("H10 restart in the middle of a call")
    climate(HEATER, "heat", "heating")
    await settle(2.2)
    before_hours, before_cost = seconds(), cost()
    before_today = num("sensor.space_heater_hours_today") * 3600
    await hass.async_stop()
    await asyncio.sleep(3)
    await start()
    await all_idle()
    check("hours restored, downtime not counted",
          all(near(seconds()[u], before_hours[u]) for u in UNITS), show(seconds()))
    check("costs restored", all(near(cost()[u], before_cost[u], 0.0005) for u in before_cost))
    check("today's hours restored", near(num("sensor.space_heater_hours_today") * 3600, before_today))
    check("prices and rates restored", num("input_number.hvac_rate_space_heater") == 7
          and num("input_number.hvac_price_electricity") == 0.60)
    gains = await run_for(3, (HEATER, "heat", "heating"))
    check("still counts after the restart", only(gains, {"space_heater": 3}), show(gains))

    print("H11 dashboard only uses entities the package creates")
    used = set(re.findall(r"\b(?:binary_sensor|sensor|input_number|climate)\.[a-z0-9_]+",
                          re.sub(r"#.*", "", dashboard)))
    missing = sorted(e for e in used if hass.states.get(e) is None)
    check(f"all {len(used)} entities exist", bool(used) and not missing, f"missing: {missing}")

    await hass.async_stop()
    failed = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    sys.exit(1 if failed else 0)


asyncio.run(main(sys.argv[1], pathlib.Path(sys.argv[2]).read_text()))
