#!/bin/bash
# Check that the generated HVAC files are current, and validate them and the
# blueprint with Home Assistant's own config check. Then replay the scenarios in
# tests/sim.py (motion lights, against relay-like test lights) and
# tests/hvac_sim.py (run time and cost, for the units in tests/hvac_units.yaml).
# Usage: tests/run.sh [lights|hvac]   (default: both)
#        Set HA_VENV to reuse a venv elsewhere.
set -euo pipefail

HA_VERSION="2026.12.1"
HERE="$(cd "$(dirname "$0")" && pwd)"
BLUEPRINT="$HERE/../motion_light_min_on.yaml"
CONF="$HERE/haconf"
ONLY="${1:-all}"
VENV="${HA_VENV:-${TMPDIR:-/tmp}/ha-blueprint-test-venv}"

if ! "$VENV/bin/hass" --version 2>/dev/null | grep -qx "$HA_VERSION"; then
  echo "Installing Home Assistant $HA_VERSION into $VENV ..."
  rm -rf "$VENV"
  uv venv --python 3.14 "$VENV" >/dev/null
  uv pip install --python "$VENV/bin/python" "homeassistant==$HA_VERSION" >/dev/null
fi

# Fresh state every run: copy the blueprint in, plus a variant whose sunrise
# trigger is a test event the simulation can fire.
fresh_state() { rm -rf "$CONF/.storage" "$CONF"/home-assistant.log*; }
fresh_state
rm -rf "$CONF/blueprints" "$CONF/packages"
mkdir -p "$CONF/blueprints/automation/ckelley" "$CONF/packages"
cp "$BLUEPRINT" "$CONF/blueprints/automation/ckelley/motion_light_min_on.yaml"
"$VENV/bin/python" -I - "$CONF/blueprints/automation/ckelley" <<'EOF'
import pathlib, sys
d = pathlib.Path(sys.argv[1])
src = (d / "motion_light_min_on.yaml").read_text()
old = "  - trigger: sun\n    event: sunrise\n    id: resume\n"
assert src.count(old) == 1, "sunrise trigger not found"
(d / "motion_light_testsunrise.yaml").write_text(
    src.replace(old, "  - trigger: event\n    event_type: test_sunrise\n    id: resume\n"))
EOF
cp "$HERE/../packages/hvac_runtime.yaml" "$CONF/packages/"

echo "== Generated HVAC files"
"$VENV/bin/python" -I "$HERE/../hvac/generate.py" --check

echo "== HA config check"
check=$("$VENV/bin/hass" --script check_config -c "$CONF" 2>&1 | sed 's/\x1b\[[0-9;]*m//g' | grep -v '^INFO')
echo "$check" | tail -3
if echo "$check" | grep -qiE "failed config|invalid config|error"; then exit 1; fi

failed=0
scenarios() {  # title, script, extra arguments
  local title="$1" script="$2"; shift 2
  echo "== $title"
  fresh_state
  "$VENV/bin/python" -I "$HERE/$script" "$CONF" "$@" 2>&1 \
    | grep -vE "^(INFO|DEBUG)|custom integration|Python 3.14|Skipping pip|not been tested|invalid new state .*: unknown" || failed=1
  echo "== Unexpected warnings/errors in the HA log"
  # A daily meter warns once if it loads before its thermostat's first-ever report.
  grep -hE "WARNING|ERROR" "$CONF"/home-assistant.log* \
    | grep -vE "Skipping pip|custom integration fakelight|hours today received an invalid new state .*: unknown" \
    || echo "none"
}

[ "$ONLY" = hvac ] || scenarios "Motion light scenarios" sim.py
if [ "$ONLY" != lights ]; then
  echo "== Mistakes in the units list"
  "$VENV/bin/python" -I "$HERE/generate_test.py" "$HERE/../hvac/generate.py" || failed=1
  # The test units, with totals that move every second and have enough decimals
  # to measure a few seconds of run time.
  "$VENV/bin/python" -I "$HERE/../hvac/generate.py" --units "$HERE/hvac_units.yaml" --out "$CONF/generated" >/dev/null
  sed -e 's/max_sub_interval: "00:01:00"/max_sub_interval: "00:00:01"/' -e 's/^    round: 2$/    round: 8/' \
    "$CONF/generated/packages/hvac_runtime.yaml" > "$CONF/packages/hvac_runtime.yaml"
  scenarios "HVAC run time scenarios" hvac_sim.py "$CONF/generated/dashboards/hvac_runtime.yaml"
fi
exit "$failed"
