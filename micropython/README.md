# Split flap firmware

MicroPython firmware for a chain of split flap panels, driven by Raspberry Pi Pico boards. One *primary* panel (Pico W) connects to wifi, runs a small HTTP server and decides what to display; up to five *secondary* panels (plain Pico) are daisy-chained over UART. Each panel drives four flap elements with 28BYJ-48 stepper motors and a hall effect sensor per element for homing.

## Architecture

The same `main.py` runs on every board and detects its role at boot: if the `network` module imports it is a Pico W and becomes the primary, otherwise it is a secondary driven over UART.

Every board runs the same real-time loop: ask the message source for a new message, then step all motors at the configured rpm.

```
primary (Pico W)                      secondary (Pico)
┌────────────────────────┐            ┌────────────────────────┐
│ SourceHttpd            │            │ SourceUart             │
│  wifi + http + crontab │            │  receives messages     │
│  providers (clock etc) │            │  from upstream uart    │
│          │             │            │          │             │
│        Panel           │   uart     │        Panel           │
│  4x ElementGpio        ├───────────►│  4x ElementGpio        ├──► next panel
│  1x ElementUart ───────┤            │  1x ElementUart ───────┤
└────────────────────────┘            └────────────────────────┘
```

Key modules:

| Module | Role |
| --- | --- |
| `main.py` | Board setup, role detection, real-time stepper loop |
| `Panel.py` / `Element.py` | Step generation, homing, stall detection (panic) |
| `ElementGpio.py` | One local flap element (stepper + hall sensor) |
| `ElementUart.py` | Proxy for all downstream elements, simulates their motion between acks |
| `Message.py` | A display message: rpm, per-element delay and target position; word animations (sweep, random, end-in-sync, ...) |
| `UartFrame.py` / `UartMessage.py` | Framed UART protocol with escaping and CRC16 |
| `Source*.py` | Message sources: HTTP/crontab (primary), UART (secondary) |
| `primary/` | Wifi, HTTP server, display mapping, calibration, crontab |
| `provider/` | Content providers: clock, weather, word clock, dad jokes, art, ... |

## Flashing

Install [mpremote](https://docs.micropython.org/en/latest/reference/mpremote.html) (`pip install mpremote`), flash MicroPython onto each Pico, then:

```sh
./flash.sh primary [port]        # Pico W: core + primary/, provider/, www/, Config, secret, crontab
./flash.sh secondary [port]      # plain Pico: core files only
```

The port defaults to auto-detect, so with one board plugged in at a time you can just run the command per board.

When run interactively, the script guides you through anything that's missing: if there's no `secret.py` it prompts for the wifi credentials and creates it (primary only), and if the board has no `panel_config.json` it asks per motor whether it's wired reversed and writes the config to the board. Non-interactive runs skip the prompts (defaults apply, and a missing `secret.py` is an error for the primary).

Note: all panels in a chain must run the same protocol version — after changes to `UartFrame.py`/`UartMessage.py`, reflash every board in the same session.

## Per-unit hardware config

Hardware traits that vary between units live on the board in `panel_config.json`, not in the code, so reflashing common code cannot lose them. `flash.sh primary`/`secondary` never touch this file (nor `calibration.json` / `timezone_cache.json`).

```json
{
  "reverse_direction": [false, false, true, false],
  "hall_sensor_active": [0, 0, 0, 0],
  "hall_sensor_pin": [null, null, null, null]
}
```

One entry per element, in board order. `hall_sensor_pin` is optional, for a board where a sensor has been rewired to another GPIO; `null` uses the PCB's normal pin. If a sensor is on GP0, that board's NeoPixels are turned off, as they share the pin. `flash.sh primary`/`secondary` offer to create it interactively when the board doesn't have one; to (re)program it explicitly:

```sh
./flash.sh config my_config.json [port]
```

A missing or invalid file falls back to safe defaults (no reversal). See `panel_config.example.json`.

## Motor drivers

Every panel has two ways to drive its motors. The primary picks one with the type of message it sends, so all panels always use the same one:

- **Original** (`ElementGpio.py`): Python times each step. All flaps turn at the same speed. This is the default.
- **PIO** (`ElementPio.py`, `PioMotor.py`, `LetterStop.py`): the RP2040's PIO hardware times each step, so the flaps don't stutter when Python is busy. Each flap has its own speed, which can change evenly while it turns.

Switch between them on the Motors tab of the web UI; the choice is stored in `settings.json` on the primary and is used from the next message. The PIO driver is only used once every panel has confirmed that its firmware supports it, which takes about five messages after a restart. Until then the original driver is used, so the panels can be flashed in any order.

To check the PIO driver on one panel without installing anything:

```sh
mpremote mount . run piotest.py
mpremote reset
```

## HTTP API and web UI

The primary serves a web UI on port 80 (hostname `splitflap`) with tabs for sending text, editing the crontab and calibrating flap offsets. Underneath:

| Endpoint | Description |
| --- | --- |
| `POST /display` | Show a message for 30s, form-encoded: `text`, `format` (provider), `order`, `rpm`, provider args |
| `GET /status` | JSON: current text, source, uptime, memory, wifi, per-element health (`element_errors` in display order, `healthy` is `null` until a full reading exists), chosen motor `driver`, and `pio_ready` once all panels support PIO |
| `POST /driver` | Choose the motor driver, form-encoded: `driver` is `gpio` (original) or `pio` |
| `GET/POST /crontab` | Read/replace the crontab |
| `GET/POST /calibrate...` | Flap offset calibration, persisted to `calibration.json` |

After a restart the display shows `CLOCK LOADING` until it knows the time. Scheduled content uses a crontab (`crontab.txt`) where each command is a JSON display message; see the comments in that file for the format. Providers are selected with `format`: `CLOCK` (with `%H:%M` style codes plus `%t`/`%w` for temperature/weather), `WORD_CLOCK` (`lang`: `en`/`sv`), `DAD_JOKE`, `NEW_YEAR`, `ART`, `MOTION`, `ALL_LETTERS`.

### Calibration

Each flap has an offset, so that it stops in the middle of a letter. Letters are not evenly spaced on the drum, so the Calibrate tab checks four of them (`A`, `F`, `S` and `1`) and uses the offset that leaves the most room on both sides. The flaps go round and stop at each of these letters, a little further along each round. Every time they stop, tap the flaps that show the letter, until all are green for all four letters. (The motors lose steps in very small moves, so stepping slowly over a letter doesn't show where a flap really changes.)

Flaps that aren't marked for every letter keep their old offset, so a single flap can be calibrated on its own. If a flap already shows a letter in the first round, press Start earlier.

### New Year

`NEW_YEAR` counts down to midnight on 31 December in the given `timezone`. In the last minute it shows the time in seconds (the last digit skips 7, 8 and 9, as it needs over 3 s to get back to 0), then in the last 10 seconds the flaps join in one by one and spin faster and faster, until they all land on the greeting at midnight. For the next 30 minutes the greeting takes turns with bands of color, and then stays for the rest of the day.

Add `rehearse=1` to play the last two minutes and the start of the party at any time, or use the Rehearse link on the web page.

### Art and motion

`ART` shows slanted bands of color, with uneven widths, that flow across the display. It uses the solid color flaps `$`, `&` and `#`, and blank for black. They are next to each other on the drum, so most changes are a single flip. With the PIO driver, flaps that go most of the way round slow down as they arrive. New bands are made after they have moved a few times. Optional: `hold` (seconds between moves, default 40) and `rpm`.

`MOTION` sounds like a stream: a few flaps are always turning, and the number swells and fades over time. With the PIO driver it comes in waves of about 15 to 30 s: flaps speed up and more join in, then they slow down until two are left, and it never stops between waves. With the original driver the speed only varies a little between runs. Optional: `flaps` (average number turning at once, default 3) and `rpm` (average speed, default 10). A web message interrupts it straight away; a crontab change waits for the current run or wave to end (up to 2 minutes, or 30 s with PIO).

When sent from the web, both run for 10 minutes before the schedule returns. Set `minutes` to change this; it also works for other messages, which otherwise show for 30 s.

```
* 9-11 * * * {"format": "ART"}
* 12-13 * * * {"format": "MOTION", "flaps": 2, "rpm": 8}
```

## Self test

After flashing a panel, verify the hardware from the command line:

```sh
mpremote run selftest.py
mpremote reset            # resume normal operation
```

It turns each element for about three revolutions (around 15 s each) and reports how often the hall sensor fired, the pulse width and the measured steps per revolution. Faults come with a list of things to check:

| Result | Meaning |
| --- | --- |
| `missed home` | Sensor didn't fire within 1.2 revolutions. The element is retried slowly, to tell a stalling motor from a dead one |
| `dwell home` | Sensor active for more than 0.2 revolutions |
| `stray home` | Sensor fired more than once per revolution, so letters will be wrong |
| `lost steps` | A revolution took too many steps: friction, a loose drum or weak power |

The elements that pass are then turned together with the PIO driver, each at its own speed, and should all stop on or close to an `A`. A fault only seen here is reported as `pio ...`; that element still works with the original driver.

It also warns about a flickering sensor or a home position that varies, and lists the calibration offsets for which the last letter can't be reached.

With the updated `selftest.py` on the board, test a single element (0-3, board order), or watch a sensor with the motors off while turning the drum by hand:

```sh
mpremote exec "import selftest; selftest.run(2)"
mpremote exec "import selftest; selftest.watch(2)"
```

Watch the drums while the test runs: the sensor can't tell direction, so a motor wired in reverse but not configured as such in `panel_config.json` can pass while turning the wrong way.

## Element health

Each element panics if the hall sensor misbehaves (`missed home`: no magnet seen within 1.2 revolutions; `dwell home`: sensor active too long). A panicked element stops and reports motor position `-1`, which propagates up the UART chain and appears in `GET /status` and as a red flap in the web UI. The panic reason is printed on the console of the panel it happened on. Panic state clears on reboot/machine reset.

## Development and tests

The code runs unmodified on CPython for testing: `conftest.py` and shims in `test/` stand in for MicroPython modules (`machine`, `micropython`, `time.ticks_*`).

```sh
pip install pytest
cd micropython
pytest test/
```
