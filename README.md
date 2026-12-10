# ha-blueprints

Home Assistant blueprints.

## Motion light with minimum on-time and manual override

[![Open your Home Assistant instance and show the blueprint import dialog with this blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fckelley-1992%2Fha-blueprints%2Fblob%2Fmain%2Fmotion_light_min_on.yaml)

[`motion_light_min_on.yaml`](motion_light_min_on.yaml) turns lights on with motion or occupancy. It never turns off a light someone else turned on.

- **Minimum on-time.** The light stays on at least this long, then until the sensor has been clear for a delay.
- **Manual turn-ons are left alone.** A light turned on at the switch, in an app or with Apple Home/Siri is never turned off. To claim a light that motion turned on, flick the switch off and back on.
- **Other HA automations are optionally adopted.** A light turned on by another automation can be turned off once the room is empty.
- **Fail-on.** An unavailable sensor never counts as clear, and a restart or automation reload never turns a light off. Turn-on conditions (such as *Sun is set*) only gate turning on.
- **Optional pause.** Flip the switch quickly several times (6 by default) to stop motion turning the light on. Flip it again to resume. It also resumes at sunrise.
- **Optional "triggered by" status.** A dropdown helper shows whether the last on/off came from an automation, software (app, Apple Home) or the wall switch. With a Shelly in Edge mode, its switch input tells a wall flip apart from Apple Home.

**Per room, it needs:**
- an `input_boolean`, which tracks whether the automation owns the light;
- a `timer` with *Restore* enabled.

The pause adds an `input_boolean` and a `counter`. The status needs an `input_select` with the options `Automation`, `Software`, `Wall switch`.

**Updating:** HA records where a blueprint came from. Push a new version here, then in Home Assistant use **⋮ → Re-import blueprint** on it. Automations made from it keep their settings.

## Heating and cooling run time and cost

Turns thermostats into hours run and dollars spent per unit, for equipment that can't report its own use. Each unit is a few lines in [`hvac/units.yaml`](hvac/units.yaml):

```yaml
- name: Boiler
  thermostat: climate.hallway
  counts: [heating]
  fuel: propane
  uses: 120,000 BTU/h
  icon: mdi:water-boiler
```

- **Real run time.** It counts while the thermostat reports heating or cooling, not while it is merely set to heat.
- **Cost.** Hours × usage per hour × price. Prices and usage are editable in HA, and a change never rewrites past cost.
- **Any period.** [`dashboards/hvac_runtime.yaml`](dashboards/hvac_runtime.yaml) has a date picker for a day, month, year or custom range. Its **Totals** section has a second one, so it can show the year while the top stays on today.
- **Burning after a call.** For a pellet stove that idles down before it shuts off, `after_call: {minutes: 30, uses: 1.85 lb/h}` adds that fuel to the cost, unless the next call comes first.

| Fuel | Priced per | Usage in |
|---|---|---|
| `electricity` | kWh | kW, W |
| `oil` | gal | gal/h, BTU/h |
| `propane` | gal | gal/h, BTU/h |
| `natural_gas` | therm, CCF | BTU/h, therm/h |
| `pellets` | lb, bag (40 lb), ton (2,000 lb) | lb/h |

To reuse it, put your own equipment in `hvac/units.yaml` and run `hvac/generate.py` (it needs [uv](https://docs.astral.sh/uv/)). That writes [`packages/hvac_runtime.yaml`](packages/hvac_runtime.yaml) and the dashboard. Commit them too, since HA loads those and never runs the generator. A new fuel is one entry in the `FUELS` table in [`hvac/generate.py`](hvac/generate.py), plus a limit for any new unit.

[`packages/ha_blueprints_sync.yaml`](packages/ha_blueprints_sync.yaml) adds the dashboard and an **Update from GitHub** script, for an HA that has this repo cloned to `/config/ha-blueprints`.

## Testing

- **`tests/run.sh`** installs Home Assistant (version pinned in the script) into a temporary venv and runs HA's config check. It then replays the scenarios in [`tests/sim.py`](tests/sim.py), against relay-like test lights that behave like a Shelly, and [`tests/hvac_sim.py`](tests/hvac_sim.py), which uses its own list of units covering every fuel. It fails if the generated files don't match `hvac/units.yaml`. Run one set with `tests/run.sh lights` or `tests/run.sh hvac`. It needs [uv](https://docs.astral.sh/uv/).
- **`tests/docker.sh up`** starts a throwaway Home Assistant of the same version in Docker, with this repo mounted, fake thermostats and two weeks of made-up data. Use it to see dashboards before they reach the house. `tests/docker.sh down` deletes it.

[SETUP.md](SETUP.md) has the notes for my own install.
