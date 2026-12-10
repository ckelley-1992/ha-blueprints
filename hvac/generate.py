#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["jinja2", "pyyaml"]
# ///
"""Write the HVAC package and dashboard from hvac/units.yaml.

    hvac/generate.py            write both files
    hvac/generate.py --check    only say whether they are up to date
"""

import argparse
import pathlib
import re
import sys

import jinja2
import yaml

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent

# Every fuel is worked out in one base unit. "priced_per" and "uses" say how many
# base units are in each unit you can choose. Heat content figures are US averages.
OIL_BTU, PROPANE_BTU, THERM_BTU = 138_500, 91_500, 100_000
FUELS = {
    "electricity": {"icon": "mdi:flash", "priced_per": {"kWh": 1}, "uses": {"kW": 1, "W": 0.001}},
    "oil": {"icon": "mdi:barrel", "priced_per": {"gal": 1}, "uses": {"gal/h": 1, "BTU/h": 1 / OIL_BTU}},
    "propane": {"icon": "mdi:propane-tank", "priced_per": {"gal": 1},
                "uses": {"gal/h": 1, "BTU/h": 1 / PROPANE_BTU}},
    "natural_gas": {"icon": "mdi:gas-burner", "priced_per": {"therm": 1, "CCF": 1.036},
                    "uses": {"BTU/h": 1 / THERM_BTU, "therm/h": 1}},
    "pellets": {"icon": "mdi:sack", "priced_per": {"lb": 1, "bag": 40, "ton": 2000}, "uses": {"lb/h": 1}},
}
# Largest value and step for each number box on the dashboard.
PRICE_BOX = {"kWh": (5, 0.0001), "gal": (20, 0.001), "therm": (20, 0.0001), "CCF": (20, 0.0001),
             "lb": (5, 0.0001), "bag": (50, 0.01), "ton": (2000, 0.01)}
USES_BOX = {"kW": (50, 0.01), "W": (50_000, 1), "gal/h": (20, 0.001), "BTU/h": (1_000_000, 1),
            "therm/h": (10, 0.001), "lb/h": (20, 0.01)}
ACTIONS = ["heating", "preheating", "cooling", "drying", "defrosting", "fan"]


class BadList(Exception):
    """Something in units.yaml needs fixing."""


def slug(text):
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def need(where, data, required, optional=()):
    if not isinstance(data, dict):
        raise BadList(f"{where}: expected settings like 'name: value'")
    if missing := [k for k in required if k not in data]:
        raise BadList(f"{where}: missing {', '.join(missing)}")
    if unknown := [k for k in data if k not in (*required, *optional)]:
        raise BadList(f"{where}: unknown setting {', '.join(map(str, unknown))}")


def choice(where, value, options):
    if value not in options:
        raise BadList(f"{where}: '{value}' isn't an option; use {', '.join(options)}")
    return value


def number(where, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise BadList(f"{where}: '{value}' should be a number above 0")
    return value


def plain(value):
    """A number as HA and people would write it: 2000, not 2000.0 or 2e3."""
    return f"{value:.10f}".rstrip("0").rstrip(".")


def usage(where, text, fuel, box_id):
    """Read something like '0.95 gal/h' and describe its number box."""
    options = FUELS[fuel["kind"]]["uses"]
    match = re.fullmatch(r"(?:([\d.,_]+)\s*)?([A-Za-z]\S*)", str(text).strip())
    if not match:
        raise BadList(f"{where}: write it like '0.95 gal/h' or just 'gal/h'")
    amount, unit = match.groups()
    choice(where, unit, options)
    try:
        start = number(where, float(re.sub("[,_]", "", amount))) if amount else None
    except ValueError:
        raise BadList(f"{where}: '{amount}' isn't a number") from None
    top, step = USES_BOX[unit]
    # Base units burned per hour, over base units in what the price is for.
    factor = options[unit] / fuel["size"]
    return {
        "unit": unit, "max": top, "step": plain(step), "uses_id": f"{box_id}_{slug(unit)}", "start": start,
        "factor": factor, "factor_text": None if factor == 1 else
        f"/ {plain(1 / factor)}" if factor < 1 else f"* {plain(factor)}",
    }


def load(path):
    data = yaml.safe_load(path.read_text())
    need(path.name, data, ["fuels", "units"], ["currency"])

    fuels = {}
    for key, raw in data["fuels"].items():
        where = f"fuel '{key}'"
        need(where, raw, ["priced_per"], ["type", "price"])
        kind = choice(where, raw.get("type", key), FUELS)
        per = choice(f"{where}, priced_per", raw["priced_per"], FUELS[kind]["priced_per"])
        top, step = PRICE_BOX[per]
        # The unit is part of the ID, so changing it starts from an empty box
        # instead of reading, say, an old price per ton as a price per bag.
        fuels[key] = {
            "kind": kind, "label": key.replace("_", " ").capitalize(), "icon": FUELS[kind]["icon"],
            "per": per, "size": FUELS[kind]["priced_per"][per], "max": top, "step": plain(step),
            "price_id": f"hvac_price_{slug(key)}_per_{slug(per)}",
            "start": number(f"{where}, price", raw["price"]) if "price" in raw else None,
        }

    units, seen = [], set()
    for raw in data["units"]:
        where = f"unit '{raw.get('name', '?')}'" if isinstance(raw, dict) else "units"
        need(where, raw, ["name", "thermostat", "counts", "fuel", "uses"], ["icon", "if_no_action", "after_call"])
        uid = slug(raw["name"])
        if not uid or not raw["name"].isascii():
            raise BadList(f"{where}: use plain letters and numbers in the name")
        if uid in seen:
            raise BadList(f"{where}: two units have this name")
        seen.add(uid)
        if not re.fullmatch(r"climate\.[a-z0-9_]+", str(raw["thermostat"])):
            raise BadList(f"{where}: thermostat should be an entity like climate.hallway")
        if not isinstance(raw["counts"], list) or not raw["counts"]:
            raise BadList(f"{where}: counts should be a list like [heating]")
        for action in raw["counts"]:
            choice(f"{where}, counts", action, ACTIONS)
        fuel = fuels[choice(f"{where}, fuel", raw["fuel"], fuels)]
        after = None
        if "after_call" in raw:
            need(f"{where}, after_call", raw["after_call"], ["minutes", "uses"])
            after = {
                "minutes": number(f"{where}, after_call minutes", raw["after_call"]["minutes"]),
                **usage(f"{where}, after_call uses", raw["after_call"]["uses"], fuel, f"hvac_uses_{uid}_after_call"),
            }
        units.append({
            "id": uid, "name": raw["name"], "thermostat": raw["thermostat"], "counts": raw["counts"],
            "assume": choice(f"{where}, if_no_action", raw.get("if_no_action", "unknown"),
                             ["unknown", "running"]) == "running",
            "icon": raw.get("icon", "mdi:hvac"), "fuel": fuel, "after": after,
            **usage(f"{where}, uses", raw["uses"], fuel, f"hvac_uses_{uid}"),
        })
    if not units:
        raise BadList("units: the list is empty")
    used = [f for f in fuels.values() if any(u["fuel"] is f for u in units)]
    starts = [(f["price_id"], plain(f["start"])) for f in used if f["start"]]
    boxes = [box for u in units for box in (u, u["after"]) if box]
    starts += [(box["uses_id"], plain(box["start"])) for box in boxes if box["start"]]
    return {"currency": data.get("currency", "USD"), "fuels": used, "units": units, "starts": starts}


def render(template, values):
    # Square brackets for our tags, so HA's own {{ }} templates pass through.
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(HERE), undefined=jinja2.StrictUndefined, autoescape=False,
        variable_start_string="[[", variable_end_string="]]", block_start_string="[%", block_end_string="%]",
        comment_start_string="[#", comment_end_string="#]", trim_blocks=True, lstrip_blocks=True,
        keep_trailing_newline=True)
    text = env.get_template(template).render(values)
    yaml.compose(text)  # catch broken YAML here, not in HA
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="don't write; fail if the files are out of date")
    parser.add_argument("--units", type=pathlib.Path, default=HERE / "units.yaml")
    parser.add_argument("--out", type=pathlib.Path, default=REPO, help="folder holding packages/ and dashboards/")
    args = parser.parse_args()
    try:
        values = load(args.units)
    except (BadList, yaml.YAMLError) as err:
        sys.exit(f"{args.units}: {err}")
    stale = False
    for template, target in (("package.yaml.j2", "packages/hvac_runtime.yaml"),
                             ("dashboard.yaml.j2", "dashboards/hvac_runtime.yaml")):
        text, path = render(template, values), args.out / target
        if path.exists() and path.read_text() == text:
            print(f"{target}: up to date")
        elif args.check:
            stale = True
            print(f"{target}: out of date, run hvac/generate.py")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            print(f"{target}: written")
    sys.exit(stale)


if __name__ == "__main__":
    main()
