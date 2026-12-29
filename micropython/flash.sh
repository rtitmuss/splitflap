#!/bin/bash
# Flash splitflap firmware to a pico using mpremote.
#
#   ./flash.sh primary [port]        pico w with wifi, http server and providers
#   ./flash.sh secondary [port]      downstream panel driven over uart
#   ./flash.sh config <file> [port]  write per-unit hardware config
#
# port defaults to the first connected board (mpremote auto-detect),
# e.g. ./flash.sh primary /dev/cu.usbmodem2101
#
# per-unit files (panel_config.json, calibration.json, settings.json,
# timezone_cache.json) are never overwritten by primary/secondary, so
# unit specific wiring and calibration survive reflashing. when run
# interactively, missing files are created with guided prompts:
#   - secret.py (wifi credentials, primary only)
#   - panel_config.json on the board (reversed motors etc)
#
# use the config command to (re)program a unit's panel_config.json
# explicitly, see panel_config.example.json:
#
#   ./flash.sh config my_config.json

set -euo pipefail
cd "$(dirname "$0")"

usage() {
    echo "usage: $0 primary|secondary [port]  or  $0 config <file> [port]" >&2
    exit 1
}

require_mpremote() {
    if ! command -v mpremote >/dev/null; then
        echo "mpremote not found: pip install mpremote" >&2
        exit 1
    fi
}

# create secret.py interactively if missing (primary only)
ensure_secret() {
    if [ -f secret.py ]; then
        return
    fi

    if [ ! -t 0 ]; then
        echo "secret.py not found: create it with WIFI = {'SSID': '...', 'PASSWORD': '...'}" >&2
        exit 1
    fi

    echo
    echo "secret.py not found - the primary needs wifi credentials"
    read -r -p "  wifi ssid: " ssid
    read -r -s -p "  wifi password: " password
    echo

    python3 -c '
import json, sys
with open("secret.py", "w") as f:
    f.write("WIFI = " + json.dumps({"SSID": sys.argv[1], "PASSWORD": sys.argv[2]}) + "\n")
' "$ssid" "$password"
    echo "  wrote secret.py"
    echo
}

# guided creation of a panel_config.json
prompt_panel_config() {
    local out="$1"
    local rev=()

    echo "for each motor position (1-4, board order), is the motor wired reversed?"
    for i in 1 2 3 4; do
        read -r -p "  motor $i reversed? [y/N] " answer
        case "$answer" in
            y|Y|yes|YES) rev+=("true") ;;
            *) rev+=("false") ;;
        esac
    done

    printf '{\n  "reverse_direction": [%s, %s, %s, %s],\n  "hall_sensor_active": [0, 0, 0, 0]\n}\n' \
        "${rev[@]}" > "$out"
}

# make sure the board has a panel_config.json; offer to create one
ensure_panel_config() {
    if $MP fs cat :panel_config.json >/dev/null 2>&1; then
        echo "panel_config.json already on board:"
        $MP fs cat :panel_config.json | sed 's/^/  /'
        return
    fi

    if [ ! -t 0 ]; then
        echo "warning: no panel_config.json on board, using defaults (no reversed motors)" >&2
        return
    fi

    echo
    echo "no panel_config.json on this board"
    read -r -p "create one now? [Y/n] " answer
    case "$answer" in
        n|N|no|NO)
            echo "skipping, defaults apply (no reversed motors)"
            return
            ;;
    esac

    local file
    file="$(mktemp)"
    prompt_panel_config "$file"
    $MP fs cp "$file" :panel_config.json
    rm -f "$file"
    echo "  panel_config.json written to board"
    echo
}

ROLE="${1:-}"

if [ "$ROLE" = "config" ]; then
    CONFIG_FILE="${2:-}"
    PORT="${3:-auto}"

    if [ -z "$CONFIG_FILE" ] || [ ! -f "$CONFIG_FILE" ]; then
        echo "usage: $0 config <file> [port]" >&2
        echo "see panel_config.example.json" >&2
        exit 1
    fi

    require_mpremote
    python3 -c "import json,sys; json.load(open(sys.argv[1]))" "$CONFIG_FILE" \
        || { echo "$CONFIG_FILE is not valid json" >&2; exit 1; }

    MP="mpremote connect $PORT"
    echo "writing $CONFIG_FILE to panel_config.json (port: $PORT)"
    $MP fs cp "$CONFIG_FILE" :panel_config.json
    $MP reset
    echo "done"
    exit 0
fi

PORT="${2:-auto}"

if [ "$ROLE" != "primary" ] && [ "$ROLE" != "secondary" ]; then
    usage
fi

require_mpremote
MP="mpremote connect $PORT"

# core files needed by every panel
CORE_FILES="
main.py
selftest.py
Board.py
Element.py
ElementGpio.py
ElementPio.py
ElementUart.py
InvertedNeoPixel.py
LetterStop.py
Message.py
Panel.py
PanelConfig.py
PioMotor.py
Source.py
SourceUart.py
StepperMotor.py
UartFrame.py
UartMessage.py
crc16.py
typing.py
"

# extra files for the primary (pico w) panel
PRIMARY_FILES="
Config.py
secret.py
crontab.txt
"
PRIMARY_DIRS="primary provider www"

echo "flashing $ROLE panel (port: $PORT)"

if [ "$ROLE" = "primary" ]; then
    ensure_secret
fi

$MP fs cp $CORE_FILES :

if [ "$ROLE" = "primary" ]; then
    $MP fs cp $PRIMARY_FILES :

    for dir in $PRIMARY_DIRS; do
        $MP fs mkdir ":$dir" 2>/dev/null || true
        $MP fs cp "$dir"/*.py ":$dir/" 2>/dev/null || $MP fs cp "$dir"/* ":$dir/"
    done
fi

ensure_panel_config

echo "resetting board"
$MP reset

echo "done: $ROLE panel flashed"
