# Split flap

Split flap display driver designed for https://www.printables.com/model/69464-split-flap-display

**WARNING: These files are provided as a reference only, without liability and without any guarantees regarding functionality. This is untested work in progress, really don't assume anything here will work.**

https://user-images.githubusercontent.com/890714/215321878-f9f15342-425b-4259-aaf5-0f672f7ed2bf.mov

A display is built from split flap panels of four elements each, driven by Raspberry Pi Pico boards. The first panel (a Pico W) connects to wifi and serves a web UI; further panels are daisy-chained over UART.

| Directory | Contents |
| --- | --- |
| [micropython/](micropython/) | Firmware for the Pico boards: architecture, flashing, per-unit config, HTTP API — see its [README](micropython/README.md) |
| [pcb/](pcb/) | KiCad design for the panel driver board |
| [OpenSCAD/](OpenSCAD/) | Generator for the printable flap models |
| [stl/](stl/), [remixed stl/](remixed%20stl/) | Printable models for drum and flaps |
