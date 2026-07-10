#!/bin/bash
# Flash splitflap firmware to a pico using mpremote.
#
#   ./flash.sh primary [port]      pico w with wifi, http server and providers
#   ./flash.sh secondary [port]    downstream panel driven over uart
#
# port defaults to the first connected board (mpremote auto-detect),
# e.g. ./flash.sh primary /dev/cu.usbmodem2101
#
# note: runtime files (calibration.json, timezone_cache.json) are never
# touched, so calibration survives reflashing.

set -euo pipefail
cd "$(dirname "$0")"

ROLE="${1:-}"
PORT="${2:-auto}"

if [ "$ROLE" != "primary" ] && [ "$ROLE" != "secondary" ]; then
    echo "usage: $0 primary|secondary [port]" >&2
    exit 1
fi

if ! command -v mpremote >/dev/null; then
    echo "mpremote not found: pip install mpremote" >&2
    exit 1
fi

MP="mpremote connect $PORT"

# core files needed by every panel
CORE_FILES="
main.py
Element.py
ElementGpio.py
ElementUart.py
InvertedNeoPixel.py
Message.py
Panel.py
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

$MP fs cp $CORE_FILES :

if [ "$ROLE" = "primary" ]; then
    if [ ! -f secret.py ]; then
        echo "secret.py not found: create it with WIFI = {'SSID': '...', 'PASSWORD': '...'}" >&2
        exit 1
    fi

    $MP fs cp $PRIMARY_FILES :

    for dir in $PRIMARY_DIRS; do
        $MP fs mkdir ":$dir" 2>/dev/null || true
        $MP fs cp "$dir"/*.py ":$dir/" 2>/dev/null || $MP fs cp "$dir"/* ":$dir/"
    done
fi

echo "resetting board"
$MP reset

echo "done: $ROLE panel flashed"
