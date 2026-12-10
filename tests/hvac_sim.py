"""Run the package generated from tests/hvac_units.yaml inside a headless Home
Assistant and check the hours and cost it adds up. run.sh speeds the test copy
up: totals move every second instead of every minute, with enough decimals to
measure seconds."""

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

HEATER = "climate.garage"
PELLET = "climate.basement"
MAIN = "climate.hallway"
SHED = "climate.shed"
FUELS = "climate.fuels"
AUTO_OFF = "climate.auto_off"
UNITS = ["space_heater", "pellet_stove", "boiler", "central_ac", "shed_ac"]
TOTAL = "heating_and_cooling"

VALUES = {
    "hvac_price_electricity_per_kwh": 0.30,
    "hvac_price_oil_per_gal": 4.00,
    "hvac_price_pellets_per_ton": 400,
    "hvac_uses_space_heater_kw": 7,
    "hvac_uses_pellet_stove_lb_h": 2,
    "hvac_uses_boiler_gal_h": 0.5,
    "hvac_uses_central_ac_kw": 4,
    "hvac_uses_shed_ac_kw": 1,
}
# Starting numbers given in hvac_units.yaml; the rest of VALUES starts at 0.
STARTS = {"hvac_uses_space_heater_kw": 7, "hvac_uses_boiler_gal_h": 0.95}
# USD per hour while running, worked out by hand from the values above.
PER_HOUR = {
    "space_heater": 2.10,  # 7 kW x 0.30
    "pellet_stove": 0.40,  # 2 lb/h is 1/1000 of a ton, x 400
    "boiler": 2.00,        # 0.5 gal/h x 4.00
    "central_ac": 1.20,    # 4 kW x 0.30
    "shed_ac": 0.30,       # 1 kW x 0.30
}
# The same for the units on climate.fuels.
FUEL_PER_HOUR = {
    "oil_gal": 4.00,        # 1 gal/h x 4.00
    "oil_btu": 4.00,        # 138,500 BTU/h is 1 gal/h
    "propane_gal": 6.00,    # 2 gal/h x 3.00
    "propane_btu": 3.00,    # 91,500 BTU/h is 1 gal/h
    "gas_btu_therm": 1.50,  # 100,000 BTU/h is 1 therm/h, x 1.50
    "gas_therm": 3.00,      # 2 therm/h x 1.50
    "gas_btu_ccf": 1.40,    # 103,600 BTU/h is 1 CCF/h, x 1.40
    "pellets_lb": 0.40,     # 2 lb/h x 0.20
    "pellets_bag": 0.40,    # 2 lb/h is 1/20 of a bag, x 8.00
    "pellets_ton": 0.40,    # 2 lb/h is 1/1000 of a ton, x 400
    "power_kw": 2.10,       # 7 kW x 0.30
    "power_w": 0.45,        # 1.5 kW x 0.30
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
        climate(FUELS, "heat", "idle")
        climate(AUTO_OFF, "heat", "idle")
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
    check("starting numbers are filled in, the rest are 0",
          all(num(f"input_number.{k}") == STARTS.get(k, 0) for k in VALUES))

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

    print("H5b every fuel, usage unit and pricing unit")
    climate(FUELS, "heat", "heating")
    await settle(0.5)
    for unit, expected in FUEL_PER_HOUR.items():
        check(f"{unit} costs {expected:.2f} per hour", near(num(f"sensor.{unit}_cost_rate"), expected, 0.0001),
              st(f"sensor.{unit}_cost_rate"))
    check("the total adds them all up", near(num(f"sensor.{TOTAL}_cost_rate"), sum(FUEL_PER_HOUR.values()), 0.001),
          st(f"sensor.{TOTAL}_cost_rate"))
    await all_idle()

    print("H5c a stove that burns on low for a while after a call (3 s here)")
    def stove_rate():
        return num("sensor.auto_off_stove_cost_rate")

    def stove():
        return num("sensor.auto_off_stove_hours") * 3600, num("sensor.auto_off_stove_cost") * 3600

    await settle(3)
    check("idle with no call before it costs nothing", stove_rate() == 0, st("sensor.auto_off_stove_cost_rate"))
    hours, spent = stove()
    climate(AUTO_OFF, "heat", "heating")
    await settle(4)
    check("calling: 2 lb/h at 400 a ton", near(stove_rate(), 0.40, 0.0001), st("sensor.auto_off_stove_cost_rate"))
    climate(AUTO_OFF, "heat", "idle")
    await settle(1.5)
    check("call ended: 1.6 lb/h", near(stove_rate(), 0.32, 0.0001), st("sensor.auto_off_stove_cost_rate"))
    check("the total includes it", near(num(f"sensor.{TOTAL}_cost_rate"), 0.32, 0.0001))
    await settle(2.5)
    check("shut down: nothing", stove_rate() == 0, st("sensor.auto_off_stove_cost_rate"))
    ran, paid = (now - was for now, was in zip(stove(), (hours, spent)))
    check("hours count the call only", near(ran, 4), f"{ran:.2f}s")
    expected = 4 * 0.40 + 3 * 0.32
    check("cost counts the call and the burn after it", near(paid, expected, expected * 0.1),
          f"{paid:.3f} expected {expected:.3f}")

    climate(AUTO_OFF, "heat", "heating")
    await settle(1)
    climate(AUTO_OFF, "heat", "idle")
    await settle(1.5)
    climate(AUTO_OFF, "heat", "heating")
    await settle(2.5)
    check("a new call goes back to full and cancels the countdown", near(stove_rate(), 0.40, 0.0001),
          st("sensor.auto_off_stove_cost_rate"))
    climate(AUTO_OFF, "heat", "idle")
    await settle(1)
    climate(AUTO_OFF, "unavailable")
    await settle(0.5)
    check("offline: not counted", st("sensor.auto_off_stove_cost_rate") == "unavailable",
          st("sensor.auto_off_stove_cost_rate"))
    climate(AUTO_OFF, "heat", "idle")
    await settle(0.5)
    check("back online: the same burn carries on", near(stove_rate(), 0.32, 0.0001),
          st("sensor.auto_off_stove_cost_rate"))
    await settle(1.5)
    check("and still ends on time", stove_rate() == 0, st("sensor.auto_off_stove_cost_rate"))

    print("H6 a price change mid-call only affects what comes after")
    before = cost()["space_heater"]
    climate(HEATER, "heat", "heating")
    await settle(4)
    await hass.services.async_call("input_number", "set_value",
                                   {"entity_id": "input_number.hvac_price_electricity_per_kwh", "value": 0.60},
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
    check("your numbers are restored, not reset to the starting ones",
          num("input_number.hvac_uses_boiler_gal_h") == 0.5
          and num("input_number.hvac_price_electricity_per_kwh") == 0.60)
    check("a restart starts no after-call burn", num("sensor.auto_off_stove_cost_rate") == 0)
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
