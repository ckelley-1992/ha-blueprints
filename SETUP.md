# Motion lights: setup

One blueprint (`motion_light_min_on.yaml`) drives all four rooms. Each room needs:
- an **ownership toggle**: the `input_boolean` you already use, e.g. `input_boolean.deck_triggered_with_motion`
- a **hold timer**: new, with Restore on
- an **automation** created from the blueprint

## How it behaves
- Motion turns the light on (after dark, for the deck and yard). The light stays on for at least the **min on-time**. After that, it turns off once the sensor has been clear for the **clear delay**.
- **You turn it on, you turn it off.** A light turned on by switch, app, Siri or Apple Home is never turned off by this automation.
- **Motion turned it on but you want it to stay on** (under the car, snowblowing)? Flick the switch off and back on. It's yours now.
- Lights turned on by other Home Assistant automations are adopted. They go off once the room is empty.
- The after-dark gate only blocks turning on. A light turned on at 23:50 still turns off after midnight.
- Fail-on: an offline sensor never counts as "clear", and a restart or automation reload never turns a light off.
- Optional **pause** (deck, shed): flip the switch quickly to stop motion turning the light on, e.g. for a fire-pit night. See section 5.

## 0. Wall switches must switch the light directly
The blueprint can tell your flips apart from automations only if the switch drives the relay itself. If an HA automation turns the light on when the switch flips, HA records every flip as made by an automation. Then:
- the pause counter never counts, and
- a light you turned on at the wall gets taken over and turned off once the room is empty.

**How to check:** flip the switch, then look at the light's newest logbook line. If it says "triggered by automation …", fix it.

**Fix (Shelly Plus 1PM):**
1. In the Shelly web UI, open the switch's **Input/Output settings**, keep the input mode as **Switch**, and change the output type from **Detached** to **Edge**. With Edge, every flip toggles the light, like a 3-way switch. Don't pick "Toggle": on this firmware it ties one switch position to ON and the other to OFF.
2. Disable the HA automation that did the switching (for the deck, "Deck Wall Switch v2").

As a bonus, the wall switch then works even when HA or Wi-Fi is down.

## 1. Install and update the blueprint
The blueprint lives at <https://github.com/ckelley-1992/ha-blueprints>. Its `source_url` points HA back there.

**Updating:** push the change to GitHub. Then in HA, go to **Settings → Automations & scenes → Blueprints**, open the blueprint's **⋮** menu, and choose **Re-import blueprint**. It overwrites the file in place, and every automation keeps its settings.

**One-time switchover for my HA Green:** the existing file, `/config/blueprints/automation/motion_light_after_min.yaml`, has no `source_url` yet.
1. Paste the GitHub version over it with File editor one last time.
2. Reload automations.

After that, use Re-import. Don't import the GitHub URL as a new blueprint: that makes a second copy at a new path, and the existing automations keep using the old one.

## 2. Create the helpers
Go to **Settings → Devices & services → Helpers → Create helper**.
- **Timer**, one per room, e.g. "Deck motion hold" → `timer.deck_motion_hold`. Leave the duration at anything, because the automation sets it. **Turn on "Restore"**.
- **Toggle**: reuse your existing ones. Create "<Room> triggered with motion" only for rooms that don't have one.

## 3. Swap each room over (do it in this order)
1. **Disable** the old automation (⋮ → Disable). Don't delete it yet. Two automations on one light will fight.
2. Turn the room's ownership toggle **off**. A stale `on` is exactly what used to turn off manual lights.
3. Go to **Blueprints → "Motion light with minimum on-time and manual override" → Create automation**, fill it in from the table below, and save it as e.g. "Deck Motion v3".

| Setting | Deck | Yard | Garage | Eve room #2 |
|---|---|---|---|---|
| Motion / occupancy sensor | `binary_sensor.deck_motion_combined` | yard group | Eve occupancy | Eve occupancy |
| Lights | deck wafer light | yard light(s) | garage light(s) | room light(s) |
| Ownership toggle | `input_boolean.deck_triggered_with_motion` | existing | existing / new | existing / new |
| Minimum on-time timer | `timer.deck_motion_hold` | `timer.yard_motion_hold` | `timer.garage_motion_hold` | `timer.<room>_motion_hold` |
| Minimum on-time | 5 min | 5 min | 10 min | 5 min |
| Clear delay | 1 min | 1 min | 10 min | 2 min |
| Adopt lights turned on by other HA automations | on | on | on | on |
| Turn-on conditions | Sun is set | Sun is set | none | whatever the old one had |

To add the deck/yard turn-on condition, go to **Add condition** and choose **Sun is set**, which is true from sunset to sunrise. Don't choose "It is night": it only becomes true once the sky is fully dark, about 1.5 hours after sunset. In YAML:
```yaml
condition: sun.is_set
```

The garage values are starting points. The Eve sensor's own occupancy hold time adds on top of the clear delay.

## 4. Test each room
Open the automation's **Traces**, and keep the room's toggle and timer on a dashboard while you test.
1. Walk in with the light off (after dark outdoors): the light turns on, the toggle turns on and the timer starts. Leave right away: the light stays on until the timer ends, then goes off.
2. Turn the light on at the switch, walk around, then leave: the light **stays on** and the toggle stays off.
3. Let motion turn it on, then flick the switch off and back on: the toggle goes off, and the light stays on past every timer.
4. Restart HA while motion owns a light: the light stays on, then turns off normally later.

Once a room passes, delete its old automation, or keep it disabled as a fallback.

## 5. Pause (deck, shed)
**Using it**
- **Pause:** flip the switch quickly **6 times** (on, off, on, off, on, off), with no more than 3 s between flips. The light turns off to confirm. Motion won't turn it on until you resume, but you can still turn it on by hand for the fire pit.
- **Resume:** do the same 6 flips. The light blinks once to confirm.
- **Sunrise** resumes it automatically, so a pause can't be forgotten for days.
- The pause is an ordinary toggle, so you can also flip it from a dashboard, or by voice if you expose it to Apple Home.

**Setting it up**
1. **Update the blueprint.** In File editor, open `blueprints/automation/ckelley/motion_light_min_on.yaml`, replace everything with the new version, and save. Then go to Developer tools → YAML and reload **Automations**. All four room automations pick up the change. The pause settings are optional and start empty, so nothing else changes.
2. **Retire the old override.** Disable "Deck light motion override", the old press-counting/timer setup, and "Deck Wall Switch v2". Set the Shelly to Edge first (section 0). Otherwise the old override can still switch the new automation off, and wall flips won't count.
3. **Make sure the deck motion automation is enabled.** The old override may have left it off.
4. Create a **Toggle** helper, "Deck motion paused" → `input_boolean.deck_motion_paused`.
5. **Check the counter.** Reuse `counter.deck_toggle_counter`. In its helper settings, confirm initial value 0, step 1, and no maximum below 6.
6. Open the deck motion automation, expand **Pause (optional)**, and set **Pause toggle** and **Switch press counter**. The defaults are 6 presses (the same as your old `above: 5`), at most 3 s between presses, and resume at sunrise.
7. **Shed:** do the same with its own toggle and counter, e.g. `input_boolean.shed_motion_paused` and `counter.shed_toggle_counter`.

**Test it:**
1. Do 6 quick flips: the light ends off and the pause toggle turns on.
2. Walk around: the light stays off.
3. Turn the light on by hand: it stays on.
4. Do 6 quick flips again: one blink, and the pause toggle turns off.
5. Walk around: motion works again.

## 6. "Triggered by" status (Shelly lights)
Each light gets a dropdown that shows what made its last on or off:
- **Automation:** motion, or another HA automation.
- **Software:** the HA app, a dashboard, Apple Home or Siri.
- **Wall switch:** someone flipped the switch.

**Setting it up, per light:**
1. Create a **Dropdown** helper, e.g. "Deck light triggered by", with exactly these options: `Automation`, `Software`, `Wall switch`.
2. Open the room's motion automation and expand **Dashboard status (optional)**:
   - **Triggered by:** the dropdown.
   - **Wall switch sensor:** the Shelly's switch input, e.g. `binary_sensor.decklight_input_0_input`. Only use the input that the wall switch is wired to, with the Shelly in Edge mode, and not the driveway's RAB motion input.

With a wall switch sensor set, pause counts only wall flips, so the HA app and Apple Home never count toward pausing. Without one, HA can't tell Apple Home from the wall switch, and both show as **Wall switch**.

## 7. Motion Lights dashboard
[`dashboards/motion_lights.yaml`](dashboards/motion_lights.yaml) shows one section per room:
- the light, and what triggered its last on/off;
- the wall switch;
- the motion sensors;
- "Held by motion" and the minimum on-time countdown, shown only while active;
- the pause toggle;
- a 24-hour history graph for the deck and driveway.

Badges at the top appear only while a room's motion is paused.

**1. Create the four dropdowns.** Use exactly these names, so the entity IDs match the dashboard. Each needs the options `Automation`, `Software` and `Wall switch`.

| Helper name | Entity ID it creates |
|---|---|
| Deck Light Triggered By | `input_select.deck_light_triggered_by` |
| Driveway Light Triggered By | `input_select.driveway_light_triggered_by` |
| Garage Lights Triggered By | `input_select.garage_lights_triggered_by` |
| Shed Light Triggered By | `input_select.shed_light_triggered_by` |

**2. Set them in each room's motion automation** under **Dashboard status (optional)**:

| Room | Triggered by | Wall switch sensor |
|---|---|---|
| Deck | Deck Light Triggered By | `binary_sensor.decklight_input_0_input` |
| Garage | Garage Lights Triggered By | `binary_sensor.garagelights_input_0_input` (only once the garage Shelly is in Edge mode, see section 0) |
| Driveway | Driveway Light Triggered By | leave empty (`binary_sensor.driveway_light_occupancy` is the RAB motion sensor, not a switch) |
| Shed | Shed Light Triggered By | leave empty (no switch input exposed) |

Without a wall switch sensor, Apple Home changes show as **Wall switch**.

**3. Create the dashboard.**
1. Go to Settings → Dashboards → **Add dashboard** → *New dashboard from scratch*, name it "Motion Lights", and show it in the sidebar.
2. Open it, then go to **✎ → ⋮ → Raw configuration editor**.
3. Replace everything with the file's contents and save. This editor is in the browser, so pasting works normally.

**Not in the dashboard yet:** the driveway's ownership toggle and the garage's Eve occupancy sensor. Their entity IDs didn't come up in the search, and they can be added from the dashboard editor.

## 8. Heating & Cooling: run time and cost
Counts how long each unit is really calling and what that costs. The equipment is listed in [`hvac/units.yaml`](hvac/units.yaml), and `hvac/generate.py` turns that list into the [package](packages/hvac_runtime.yaml) and [dashboard](dashboards/hvac_runtime.yaml). HA reads those two straight from this repo, so there is nothing to paste.

| Unit | Follows | Counts while it reports |
|---|---|---|
| Garage Heater | `climate.nestlocal_09aa01aj202404qc_thermostat` | heating |
| Pellet stove | `climate.nestlocal_09aa01ac291703xu_thermostat` | heating |
| Boiler | `climate.nestlocal_09aa01af212009sm_thermostat` | heating |
| Central AC | `climate.nestlocal_09aa01af212009sm_thermostat` | cooling |
| Shed AC | `climate.150633093852703_climate` | cooling, drying, heating or defrosting |

"Idle" never counts, even with the thermostat set to heat.

**1. Install it (once).**
1. Install the **Terminal & SSH** app (Settings → Apps), open it, and run:
   ```bash
   git clone https://github.com/ckelley-1992/ha-blueprints.git /config/ha-blueprints
   ```
   If it can't find `git`, run `apk add git` first.
2. In File editor, open `configuration.yaml` and add the `packages` line. If there is already a `homeassistant:` block, put the line inside it instead of adding a second block.
   ```yaml
   homeassistant:
     packages: !include_dir_named ha-blueprints/packages
   ```
3. Go to Developer tools → YAML → **Check configuration**. If it passes, restart HA.

**Heating & Cooling** then shows up in the sidebar. Counting starts now; earlier run time can't be recovered.

**2. Enter your prices and usage** at the bottom of the dashboard. Hours count without them, but cost stays 0. A change applies from then on and never rewrites past cost, so enter them early. The usage numbers in `units.yaml` are filled in when HA starts, but only where the box is 0.

| Setting | Start with |
|---|---|
| Electricity | The bill's electric subtotal ÷ kWh used, which includes the connection fee. Leave out water, trash and storm water |
| Oil | Price per gallon on the last delivery |
| Pellets | Price per ton, delivered. To enter a price per bag or lb instead, change `priced_per` in `units.yaml` |
| Garage Heater | 7 kW |
| Boiler | 0.95 gal/h. Weil-McLain's rating for a Gold size 3 (115,000 BTU/h) with a Beckett AFG, 0.85 × 45° B nozzle and 140 PSI. My replacement gun has the same nozzle and pressure |
| Pellet stove | 2.38 lb/h for my Enviro EF5 on heat level 2 (see below). Change it when you change the level; cost so far stays put |
| Pellet stove, after a call | 1.85 lb/h, its low setting |
| Central AC | 2.1 kW, for the condenser and the attic air handler together. The spec sheet for my 4AC13L24P-10 gives 22,800 BTU/h at 11 EER, and 22,800 ÷ 11 ÷ 1000 = 2.07. The plate's amps give 2.6, which is too high: they are for sizing the wiring |
| Shed AC | 0.92 kW. My Toshiba PX0611CWRU's label gives 6,000 BTU/h (SACC) at 6.5 CEER, and 6,000 ÷ 6.5 ÷ 1000 = 0.92 |

**Pick the periods.** The date picker at the top sets the charts and each unit's large **Hours** and **Cost**. **Totals**, further down, has its own. Set it to **This month** or **This year** once and that browser or phone remembers it.

**3. Check that it works.** Raise one thermostat until it calls. Its **Calling** tile turns on right away, and **Hours today** moves within a couple of minutes. Lower it again and both stop. Do the same for the shed AC next time you cool it: with the compressor off, its action should read `idle`. If the action is missing instead, HA can't see the compressor, and the whole time it's switched on counts.

**4. Correct the usage with real fuel.**
- **Boiler:** at each fill, gallons delivered ÷ boiler hours since the last fill. The burner cycles off during long calls, so expect a number below 0.95. The most this nozzle can burn is about 1.01 gal/h, so anything above that means oil is going somewhere else, such as hot water.
- **Pellet stove:** run it on one heat level with the thermostat calling the whole time. Fill the hopper to a mark, and later time how long one 40 lb bag takes to bring it back there. 40 ÷ hours is the lb/h: 20 hours is 2, 16 hours is 2.5.

  The starting numbers come from this chart:

  | Heat level | Estimated lb/h | Estimated BTU/h input |
  |---|---|---|
  | 1 (low) | 1.85 (published) | 15,170 |
  | 2 | 2.38 | 19,500 |
  | 3 | 2.90 | 23,780 |
  | 4 | 3.43 | 28,125 |
  | 5 (high) | 3.95 (published) | 32,390 |

  Levels 2 to 4 are evenly spaced between the two published figures, so they are the ones to check. Enviro's [service manual](https://enviro.com/custom_content/docs/manuals/C-12145%20Instruction%20PELLET%20Service%20Manual.pdf) (table 3) times the auger at uneven steps, which would put level 2 nearer 2.2. A timed bag settles it.
- **Central AC:** on a hot day with other big loads off, read the electric meter before and after 30 minutes of steady cooling, then again for 30 minutes with the AC off. The difference in kWh, doubled, is the kW, attic blower included.
- **Shed AC:** an energy-monitoring plug rated for at least 15 A shows the real kW.
- **Hot water:** the tankless coil's oil isn't counted, because no thermostat calls for it. To check that it's small, compare two fills in summer: every gallon then is hot water and keeping the boiler warm. If it isn't small, subtract that many gallons per day before working out the boiler's usage.

**Changing the equipment.** Edit `hvac/units.yaml`, run `hvac/generate.py`, commit all three files and push, then update HA as below and restart.
- **Different fuel, unit or thermostat:** hours and cost carry on. If the fuel or unit is new, its box on the dashboard starts from the number in `units.yaml`, or 0.
- **Renamed unit:** it counts as a new one and starts from 0, so pick names you'll keep.

**Getting updates from GitHub.** After a change is pushed, run the **Update from GitHub** script (Settings → Automations & scenes → Scripts, or add it to a dashboard). It tells you whether anything changed. Dashboards update on a page refresh; anything under `packages/` needs a restart. Make edits in the repo, not in `/config/ha-blueprints`: if both changed the same file, the update stops and leaves your copy alone.

**Optional: load the Motion Lights dashboard the same way.** First delete the pasted one, since they share an address. Then add this to `configuration.yaml` and restart:
```yaml
lovelace:
  dashboards:
    motion-lights:
      mode: yaml
      title: Motion Lights
      icon: mdi:motion-sensor
      show_in_sidebar: true
      filename: ha-blueprints/dashboards/motion_lights.yaml
```

**Good to know**
- Time while HA is restarting, or while a thermostat is offline, isn't counted.
- If Google stops sending updates during a call, a unit can look stuck on. **Calling** shows how long it has been running.
- The pellet stove's thermostat switch is on Auto/Off, so after a call it burns on low for 30 minutes and then shuts down. That adds to its cost but not its hours. If heat is called again sooner, only the minutes spent on low are added, and it goes back to the full rate. If you move the switch to High/Low, this no longer fits: it then stays on low until the next call.

## Garage door (Apple Home): recommendation
HA can't tell your Apple Home door automation apart from you pressing the switch. If Apple Home turns the garage light on before HA's motion does, HA treats it as manual and leaves it on. Motion already fires as the door opens, so **removing the light from the Apple Home door automation** lets HA handle it consistently.

## Rollback
Disable the v3 automation and re-enable the old one.

## 9. Hallway thermostat in Apple Home
[`packages/hallway_thermostat.yaml`](packages/hallway_thermostat.yaml) replaces the fan that HomeKit Bridge adds to the thermostat. That one shows as on whenever the thermostat isn't off, and as running whenever the boiler does.

| Entity | What it does |
|---|---|
| `fan.house_fan` | On while the AC or the fan timer runs the blower. Turn it on to run the blower for the set time |
| `select.nestlocal_09aa01af212009sm_fan_timer_duration` | That time, 15 minutes to 12 hours. Stays in HA |
| `select.hallway_temperature_sensor` | Which sensor the thermostat goes by: Living Room, Bedroom or Backplate (its own) |

1. Update HA from GitHub and restart it.
2. Settings → Devices & services → HomeKit Bridge → Configure: include `fan.house_fan`, `select.hallway_temperature_sensor`, and the **Temperature** entity of each Nest sensor.

In Apple Home the picker is one tile with three switches, and turning one on turns the others off. The thermostat card in HA no longer has a fan setting, so use House fan there too.

The sensor names and serial numbers are written into the package. If a sensor is renamed or replaced, change them there.
