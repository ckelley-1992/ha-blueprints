"""Mistakes in units.yaml should stop the generator with a message that says what to fix."""

import copy
import importlib.util
import pathlib
import sys
import tempfile

import yaml

spec = importlib.util.spec_from_file_location("generate", sys.argv[1])
generate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generate)

GOOD = {"fuels": {"oil": {"priced_per": "gal"}},
        "units": [{"name": "Boiler", "thermostat": "climate.hall", "counts": ["heating"],
                   "fuel": "oil", "uses": "0.95 gal/h"}]}
CASES = [  # what is wrong, how to break it, text the message must contain
    ("usage unit of another fuel", lambda d: d["units"][0].update(uses="7 kW"), "use gal/h, BTU/h"),
    ("pricing unit of another fuel", lambda d: d["fuels"]["oil"].update(priced_per="ton"), "use gal"),
    ("fuel not in the list", lambda d: d["units"][0].update(fuel="propane"), "'propane' isn't an option"),
    ("unknown kind of fuel", lambda d: d["fuels"].update(wood={"priced_per": "cord"}), "use electricity, oil"),
    ("misspelled setting", lambda d: d["units"][0].update(themostat="climate.hall"), "unknown setting themostat"),
    ("missing setting", lambda d: d["units"][0].pop("counts"), "missing counts"),
    ("unknown action", lambda d: d["units"][0].update(counts=["heat"]), "'heat' isn't an option"),
    ("not a climate entity", lambda d: d["units"][0].update(thermostat="sensor.hall"), "climate.hallway"),
    ("two units with one name", lambda d: d["units"].append(dict(d["units"][0])), "two units have this name"),
    ("price of zero", lambda d: d["fuels"]["oil"].update(price=0), "above 0"),
    ("after_call without minutes", lambda d: d["units"][0].update(after_call={"uses": "1 gal/h"}), "missing minutes"),
    ("after_call of zero minutes", lambda d: d["units"][0].update(after_call={"minutes": 0, "uses": "1 gal/h"}),
     "after_call minutes: '0' should be a number above 0"),
    ("after_call in the wrong unit", lambda d: d["units"][0].update(after_call={"minutes": 5, "uses": "1 lb/h"}),
     "after_call uses: 'lb/h' isn't an option"),
    ("garbled usage", lambda d: d["units"][0].update(uses="about one"), "write it like '0.95 gal/h'"),
]


def load(data):
    with tempfile.NamedTemporaryFile("w", suffix=".yaml") as f:
        yaml.safe_dump(data, f)
        f.flush()
        return generate.load(pathlib.Path(f.name))


failed = 0
load(GOOD)
for label, spoil, expected in CASES:
    data = copy.deepcopy(GOOD)
    spoil(data)
    try:
        load(data)
        message = "no error"
    except generate.BadList as err:
        message = str(err)
    ok = expected in message
    failed += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {label}  [{message}]")
print(f"\n{len(CASES) - failed}/{len(CASES)} checks passed")
sys.exit(bool(failed))
