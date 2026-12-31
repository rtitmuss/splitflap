// Emoji flaps, uses the same flap as the letters
use <flaps.scad>

// Drum order, "" is a blank. Each flap has the top half of one emoji on the front,
// and the bottom half of the next emoji on the back.
// They are ordered by color, so that no flap needs more than two colors and black.
EMOJIS = ["",
    // Red
    "heart", "angry", "balloon", "alarm_clock", "car", "bus",
    // Red and yellow
    "love", "tongue", "gift", "fire",
    // Yellow
    "grin", "laugh", "wink", "cool", "wow", "neutral", "thumbs_up", "thumbs_down",
    "wave", "taxi", "trophy", "star", "idea", "moon", "sun",
    // Yellow and blue
    "joy", "cry",
    // Blue
    "drop", "umbrella", "train",
    // Blue and white
    "rain", "sailboat",
    // White
    "cloud", "snowflake", "snowman", "wind", "plane", "bicycle", "walk", "ghost",
    "skull", "coffee",
    // White and yellow
    "partly_sunny", "storm",
    ""];

// Set this from the generation script
//   "black", "white", "yellow", "red" or "blue": the part of the flaps in that color
//   "preview": the emojis as they look on the display
COLOR = "preview";
PRINT = 0;              // Set of flaps to print [0, 1]

// Number of flaps to print in each set
ROWS = 5;
COLS = 5;
FLAPS = ROWS * COLS;

PREVIEW_COLS = 11;

// These must match flaps.scad
FLAP_THICKNESS = 1;
COLOR_THICKNESS = 0.4;

COLORS = ["white", "yellow", "red", "blue"];

$fn = 64;

if (COLOR == "preview") {
    Preview();
} else {
    first = PRINT * FLAPS;
    for (i = [0 : min(FLAPS, len(EMOJIS) - 1 - first) - 1])
        translate([(i % COLS) * 45, floor(i / COLS) * 40, 0])
            EmojiFlap(EMOJIS[first + i], EMOJIS[first + i + 1], COLOR);
}

// The part of a flap in one color
module EmojiFlap(front, back, color) {
    if (color == "black") {
        difference() {
            Flap();
            for (c = COLORS) EmojiFaces(front, back, c, 1);
        }
    } else {
        intersection() {
            Flap();
            EmojiFaces(front, back, color, 0);
        }
    }
}

// extra extends the colors out of the flap, for a clean cut
module EmojiFaces(front, back, color, extra) {
    translate([0, 0, FLAP_THICKNESS - COLOR_THICKNESS])
        linear_extrude(height=COLOR_THICKNESS + extra, convexity=6)
            Clean() Emoji(front, color);
    translate([0, 0, -extra])
        linear_extrude(height=COLOR_THICKNESS + extra, convexity=6)
            Clean() mirror([0, 1]) Emoji(back, color);
}

// Without this OpenSCAD drops some shapes from the STL, with "mesh is not closed"
module Clean() {
    offset(delta=-0.01) offset(delta=0.01) children();
}

module Preview() {
    shown = [for (e = EMOJIS) if (e != "") e];
    for (i = [0 : len(shown) - 1])
        translate([(i % PREVIEW_COLS) * 47, -floor(i / PREVIEW_COLS) * 76]) {
        color(preview_color("black")) {
            Flap();
            mirror([0, 1, 0]) Flap();
        }
        for (c = COLORS) color(preview_color(c)) translate([0, 0, 1])
            linear_extrude(height=0.1) intersection() {
                Emoji(shown[i], c);
                projection() { Flap(); mirror([0, 1, 0]) Flap(); }
            }
    }
}

function emoji_names() = EMOJIS;

// Prusament PETG, with the colors measured by Prusa
// https://help.prusa3d.com/article/hueforge-filament-transparency-values-and-hexcodes_762314
function preview_color(c) =
    c == "black" ? "#292B2B" :      // Jet Black
    c == "white" ? "#E5E0E1" :      // Signal White
    c == "yellow" ? "#F2B706" :     // Mango Yellow
    c == "red" ? "#BB2E32" :        // Lipstick Red
    "#6F9AA9";                      // Chalky Blue

// ---- Emojis ----
//
// Centered on the split line. Stay within x +-19, the flap is narrower near the split,
// and y +-30. The colors of one emoji must not overlap.

module Emoji(name, color) {
    if (name == "heart") Heart(color);
    else if (name == "angry") Angry(color);
    else if (name == "balloon") Balloon(color);
    else if (name == "umbrella") Umbrella(color);
    else if (name == "car") Car(color);
    else if (name == "bus") Bus(color);
    else if (name == "love") Love(color);
    else if (name == "tongue") Tongue(color);
    else if (name == "gift") Gift(color);
    else if (name == "fire") Fire(color);
    else if (name == "grin") Grin(color);
    else if (name == "laugh") LaughFace(color);
    else if (name == "wink") Wink(color);
    else if (name == "cool") Cool(color);
    else if (name == "wow") Wow(color);
    else if (name == "neutral") Neutral(color);
    else if (name == "thumbs_up") ThumbsUp(color);
    else if (name == "thumbs_down") ThumbsDown(color);
    else if (name == "wave") Wave(color);
    else if (name == "taxi") Taxi(color);
    else if (name == "trophy") Trophy(color);
    else if (name == "star") Star(color);
    else if (name == "idea") Idea(color);
    else if (name == "moon") Moon(color);
    else if (name == "sun") Sun(color);
    else if (name == "joy") Joy(color);
    else if (name == "cry") Cry(color);
    else if (name == "drop") DropShape(color);
    else if (name == "alarm_clock") AlarmClock(color);
    else if (name == "train") Train(color);
    else if (name == "rain") Rain(color);
    else if (name == "sailboat") Sailboat(color);
    else if (name == "cloud") Cloud(color);
    else if (name == "snowflake") Snowflake(color);
    else if (name == "snowman") Snowman(color);
    else if (name == "wind") Wind(color);
    else if (name == "plane") Plane(color);
    else if (name == "bicycle") Bicycle(color);
    else if (name == "walk") Walk(color);
    else if (name == "ghost") Ghost(color);
    else if (name == "skull") Skull(color);
    else if (name == "coffee") Coffee(color);
    else if (name == "partly_sunny") PartlySunny(color);
    else if (name == "storm") Storm(color);
    else assert(name == "", str("Unknown emoji ", name));
}

module Joy(color) {
    if (color == "yellow") difference() {
        circle(r=19, $fn=128);
        // Eyes squeezed shut
        for (s = [-1, 1]) scale([s, 1])
            Path([for (a = [15 : 15 : 165]) [7.5 + 4.2*cos(a), 4.5 + 5*sin(a)]], 2.4);
        // Open laughing mouth
        offset(r=1) intersection() {
            translate([0, -3]) circle(r=7.5);
            translate([-15, -23]) square([30, 20]);
        }
        JoyTears(0.9);
        // No thin slivers of face outside the tears
        for (s = [-1, 1]) scale([s, 1]) hull()
            for (x = [0, 8]) translate([x, 0]) JoyTear(0.9);
    }
    if (color == "blue") intersection() {
        circle(r=19, $fn=128);
        JoyTears(0);
    }
}

module JoyTears(outline) {
    for (s = [-1, 1]) scale([s, 1]) JoyTear(outline);
}

module JoyTear(outline) {
    offset(delta=outline) translate([14.5, -5]) rotate(-6) Drop(3.8, 11);
}

module Rain(color) {
    if (color == "white") translate([0, 2]) CloudShape();
    if (color == "blue")
        for (p = [[-10.5, -11], [-0.5, -16], [9.5, -11]])
            translate(p) rotate(-15) Drop(3.2, 9.5);
}

module Bicycle(color) {
    rear = [-10.5, -5];
    front = [10.5, -5];
    pedals = [-1.5, -5];
    seat = [-5, 8];
    head = [6.5, 8];
    if (color == "white") scale(0.97) {
        for (w = [rear, front]) translate(w) difference() {
            circle(r=8.5);
            circle(r=6);
        }
        Path([rear, seat, head, pedals, rear], 2.2);
        Path([pedals, seat, seat + [-1, 4]], 2.2);
        Path([front, head, head + [-1.2, 5], head + [3.5, 6]], 2.2);
        Path([seat + [-4, 4.5], seat + [2.5, 4.5]], 2.8);
        translate(pedals) circle(r=2.4);
    }
}

module Heart(color) {
    if (color == "red") HeartShape();
}

module Angry(color) {
    if (color == "red") difference() {
        FaceShape();
        Both() {
            Path([[11, 11.8], [3.5, 8.3]], 2.4);
            translate([7, 4.4]) circle(r=2.4);
        }
        Arc([0, -14], 7, 25, 155, 2.4);
    }
}

module Balloon(color) {
    if (color == "red") {
        difference() {
            hull() {
                translate([0, 11]) circle(r=15);
                translate([0, -8]) circle(r=2);
            }
            Arc([0, 11], 10.5, 110, 165, 2.2);
        }
        polygon([[0, -8], [3.5, -13], [-3.5, -13]]);
        Path([for (i = [0 : 12]) [2 * sin(i * 30), -12 - i * 1.2]], 1.8);
    }
}

module Umbrella(color) {
    if (color == "blue") {
        difference() {
            intersection() {
                translate([0, 2]) circle(r=19, $fn=128);
                translate([-20, 2]) square([40, 30]);
            }
            for (x = [-12.67, 0, 12.67]) translate([x, 2]) scale([1, 0.6]) circle(r=6);
            Both() Path([[1.5, 22], [6.33, 2]], 1.2);
        }
        Path([[0, 18], [0, 24]], 2.4);
        Path([[0, 7], [0, -17]], 2.6);
        Arc([-4, -17], 4, 180, 360, 2.6);
    }
}

module Car(color) {
    if (color == "red") CarShape();
}

module Taxi(color) {
    if (color == "yellow") {
        difference() {
            CarShape();
            // Checkers
            for (p = [[-4, 0], [0, 0], [4, 0], [-2, -2.8], [2, -2.8]])
                translate(p + [-1, -4]) square(2);
        }
        translate([-6, 14.2]) offset(r=0.8) square([10, 3.4]);
    }
}

module CarShape() {
    difference() {
        union() {
            translate([-17.5, -8]) offset(r=1) square([35, 9]);
            offset(r=1.5) polygon([[-13.5, 0], [-9.5, 10.5], [5.5, 10.5], [11.5, 0]]);
        }
        // Windows
        offset(r=0.6) polygon([[-9.6, 3], [-7.6, 8.6], [-2.8, 8.6], [-2.8, 3]]);
        offset(r=0.6) polygon([[0.2, 3], [0.2, 8.6], [4.6, 8.6], [7.8, 3]]);
        Both() translate([10.5, -8.5]) circle(r=6);
    }
    Both() translate([10.5, -8.5]) Ring(4.8, 1.8);
}

module Bus(color) {
    if (color == "red") {
        difference() {
            translate([-16.5, -11]) offset(r=2) square([33, 27]);
            for (x = [-15.5, -7.3, 0.9]) translate([x, 3.5]) offset(r=0.6) square([5.6, 8]);
            // Door
            translate([9.7, -8]) offset(r=0.6) square([5.4, 19.5]);
            translate([-15.8, -3.4]) square([22.5, 1.4]);
            for (x = [-10.5, 3.5]) translate([x, -12.5]) circle(r=5.8);
        }
        for (x = [-10.5, 3.5]) translate([x, -12.5]) Ring(4.6, 1.7);
    }
}

module Love(color) {
    if (color == "yellow") difference() {
        FaceShape();
        Both() offset(delta=0.9) LoveEye();
        Laugh(8.5, -4);
    }
    if (color == "red") Both() LoveEye();
}

module LoveEye() {
    translate([7.2, 7.9]) scale(0.27) HeartShape();
}

module Tongue(color) {
    if (color == "yellow") difference() {
        FaceShape();
        Both() Eye();
        Laugh(8.5, -3);
        offset(delta=1) TongueShape();
    }
    if (color == "red") difference() {
        TongueShape();
        Path([[0, -6], [0, -10.5]], 1);
    }
}

module TongueShape() {
    Path([[0, -8.2], [0, -12]], 8.4);
}

module Gift(color) {
    if (color == "red") difference() {
        union() {
            translate([-14, -19]) offset(r=1) square([28, 21]);
            translate([-16.5, 5.2]) offset(r=1) square([33, 5]);
        }
        translate([-3.6, -25]) square([7.2, 40]);
    }
    if (color == "yellow") {
        translate([-2.6, -20]) square([5.2, 23]);
        translate([-2.6, 4.2]) square([5.2, 7]);
        // Bow
        Both() translate([7, 18]) rotate(22) scale([1, 0.7]) Ring(7, 3.6);
        translate([0, 14]) circle(r=3.4);
    }
}

module Fire(color) {
    if (color == "red") difference() {
        union() {
            translate([0, -9]) circle(r=15);
            translate([-1, -6]) rotate(-6) Drop(10, 32);
            translate([-8.5, -5]) rotate(6) Drop(8.5, 18);
            translate([8.5, -5]) rotate(-8) Drop(8.5, 23);
        }
        offset(delta=0.9) FireCenter();
    }
    if (color == "yellow") FireCenter();
}

module FireCenter() {
    translate([0, -13]) rotate(-4) Drop(7, 19);
}

module Grin(color) {
    if (color == "yellow") difference() {
        FaceShape();
        Both() Eye();
        Laugh(10.5, -3);
    }
}

module LaughFace(color) {
    if (color == "yellow") difference() {
        FaceShape();
        Both() Path([[11.5, 10], [4.5, 6.5], [11.5, 3]], 2.4);
        Laugh(10.5, -3);
    }
}

module Wink(color) {
    if (color == "yellow") difference() {
        FaceShape();
        translate([-14, 0]) Eye();
        Arc([7, 4], 4.2, 15, 165, 2.4);
        Smile();
    }
}

module Cool(color) {
    if (color == "yellow") difference() {
        FaceShape();
        Both() offset(r=2) polygon([[3.4, 8], [12.6, 8], [11.4, 3.4], [5, 3.4]]);
        translate([-20, 8.6]) square([40, 1.4]);
        Smile();
    }
}

module Wow(color) {
    if (color == "yellow") difference() {
        FaceShape();
        Both() {
            translate([7, 4.5]) circle(r=2.6);
            Arc([7, 7], 4.5, 40, 140, 1.8);
        }
        translate([0, -8.5]) scale([0.85, 1]) circle(r=6);
    }
}

module Neutral(color) {
    if (color == "yellow") difference() {
        FaceShape();
        Both() Eye();
        Path([[-8, -7], [8, -7]], 2.6);
    }
}

module ThumbsUp(color) {
    if (color == "yellow") translate([1, 0]) {
        difference() {
            union() {
                translate([-8, -15]) offset(r=2) square([13, 17]);
                // Thumb
                Path([[-3, 3], [2, 11], [2.5, 19]], 8);
                // Fingers
                for (i = [0 : 3]) Path([[4, 2 - i * 6], [14 - i * 0.7, 2 - i * 6]], 6);
            }
            for (i = [0 : 2]) Path([[3.5, -1 - i * 6], [20, -1 - i * 6]], 1.2);
        }
        // Cuff
        translate([-18, -17]) offset(r=1) square([4.8, 19]);
    }
}

module ThumbsDown(color) {
    mirror([0, 1]) ThumbsUp(color);
}

module Wave(color) {
    if (color == "yellow") {
        translate([0, -3]) rotate(12) {
            hull() Both() {
                translate([4, -4]) circle(r=5);
                translate([2, -12]) circle(r=6);
            }
            Path([[-6, -4], [-10.5, 11]], 4.8);
            Path([[-2.5, -3], [-3.8, 16]], 4.8);
            Path([[2.5, -3], [3.2, 16]], 4.8);
            Path([[6, -4], [9.8, 11.5]], 4.8);
            Path([[4, -12], [14.5, -4]], 5.2);
        }
        // Movement
        Arc([0, 0], 21.5, 42, 60, 2);
        Arc([0, 0], 21.5, 222, 240, 2);
    }
}

module Trophy(color) {
    if (color == "yellow") {
        difference() {
            union() {
                hull() {
                    translate([-11, 19]) square([22, 3]);
                    translate([0, 6]) circle(r=8);
                }
                Both() translate([11.5, 13]) Ring(6.8, 4.2);
            }
            translate([0, 11.5]) StarShape(5.5);
        }
        translate([-2, -12]) square([4, 12]);
        hull() Both() {
            translate([2, -10]) circle(r=1);
            translate([6, -14]) circle(r=1);
        }
        translate([-10, -22]) offset(r=1) square([20, 4.5]);
    }
}

module Star(color) {
    if (color == "yellow") offset(r=1) StarShape(18.8);
}

module Idea(color) {
    if (color == "yellow") {
        difference() {
            union() {
                translate([0, 8]) circle(r=11.5);
                hull() {
                    translate([-8, 0]) square([16, 1]);
                    translate([-5.5, -7]) square([11, 1]);
                }
            }
            Path([[-3, -8], [-4.5, 7], [0, 3], [4.5, 7], [3, -8]], 1.4);
        }
        Path([[-4.5, -10], [4.5, -10]], 2.6);
        Path([[-4.5, -14], [4.5, -14]], 2.6);
        Path([[-1.5, -17.5], [1.5, -17.5]], 2.6);
        for (a = [0 : 45 : 180]) translate([0, 8]) rotate(a) Path([[14.5, 0], [17.8, 0]], 2.4);
    }
}

module Moon(color) {
    if (color == "yellow") translate([0.5, 0]) offset(r=0.6) difference() {
        circle(r=18.4, $fn=128);
        translate([8.5, 5]) circle(r=15.5, $fn=128);
    }
}

module Sun(color) {
    if (color == "yellow") SunShape(9.5, 13, 17.4, 3);
}

module Cry(color) {
    if (color == "yellow") difference() {
        FaceShape();
        Both() {
            translate([7, 5]) circle(r=2.6);
            Path([[4, 11.5], [10.5, 9.8]], 1.8);
        }
        Arc([2.5, -13.5], 5.5, 25, 155, 2.4);
        offset(delta=0.9) CryTear();
    }
    if (color == "blue") CryTear();
}

module CryTear() {
    translate([-9, -10.3]) Drop(3.6, 9);
}

module DropShape(color) {
    if (color == "blue") difference() {
        translate([0, -9]) Drop(14, 34);
        Arc([0, -9], 9.5, 190, 250, 2.4);
    }
}

module AlarmClock(color) {
    if (color == "red") translate([0, -2]) {
        Ring(15, 11);
        Path([[0, 0], [0, 7.5]], 2.6);
        Path([[0, 0], [5, -3.5]], 2.6);
        Both() {
            // Bell
            rotate(-42) translate([0, 16.4]) intersection() {
                circle(r=6.5);
                translate([-10, 0]) square(20);
            }
            Path([[9.5, -11], [13, -17]], 3);
        }
        Path([[0, 14], [0, 19]], 2.6);
    }
}

module Train(color) {
    if (color == "blue") {
        difference() {
            hull() {
                translate([-11, -12]) offset(r=2) square([22, 20]);
                translate([-6, 14]) offset(r=6) square([12, 1]);
            }
            translate([-8.5, 3]) offset(r=1) square([17, 9]);
            Path([[-3.5, 16.5], [3.5, 16.5]], 1.8);
            Both() translate([7.5, -6]) circle(r=2.5);
            Path([[-2.5, -9], [2.5, -9]], 1.6);
        }
        // Rails
        Both() Path([[7, -17], [12, -25]], 2.4);
        Path([[-8, -18.5], [8, -18.5]], 2);
        Path([[-10.5, -22.8], [10.5, -22.8]], 2);
    }
}

module Sailboat(color) {
    if (color == "white") {
        offset(r=0.6) polygon([[1.4, -3], [1.4, 23], [16, -3]]);
        offset(r=0.6) polygon([[-1.8, -3], [-1.8, 17], [-13, -3]]);
    }
    if (color == "blue") {
        offset(r=1) polygon([[-17, -6.5], [17, -6.5], [11, -14], [-11, -14]]);
        Path([for (x = [-17 : 17]) [x, -20 + 1.3 * cos(x * 360 / 11.4)]], 2.4);
    }
}

module Cloud(color) {
    if (color == "white") translate([0, -11]) CloudShape();
}

module Snowflake(color) {
    if (color == "white") for (a = [30 : 60 : 330]) rotate(a) {
        Path([[0, 0], [20, 0]], 2.6);
        Path([[17.5, 5], [12.5, 0], [17.5, -5]], 2.4);
    }
}

module Snowman(color) {
    if (color == "white") {
        // Head
        difference() {
            translate([0, 8]) circle(r=8.5);
            Both() translate([3, 10]) circle(r=1.3);
            Arc([0, 7.5], 4, 215, 325, 1.4);
            translate([-10, 13]) square([20, 10]);
        }
        // Hat
        Path([[-8.5, 15.4], [8.5, 15.4]], 2.4);
        translate([-5.5, 15.4]) square([11, 9.5]);
        // Body
        difference() {
            translate([0, -13]) circle(r=12.5);
            translate([0, 8]) circle(r=9.8);
            for (y = [-7, -12, -17]) translate([0, y]) circle(r=1.4);
        }
        Both() {
            Path([[10, -8], [17.5, -1.8]], 2);
            Path([[14.3, -4.4], [18, -6]], 1.8);
        }
    }
}

module Wind(color) {
    if (color == "white") {
        Path([[-17, 7], [0, 7]], 2.8);
        Arc([0, 12], 5, -90, 160, 2.8);
        Path([[-17, -3.2], [12, -3.2]], 2.8);
        Arc([12, 1.8], 5, -90, 160, 2.8);
        Path([[-13, -10], [4, -10]], 2.8);
        Arc([4, -15], 5, -160, 90, 2.8);
    }
}

module Plane(color) {
    if (color == "white") {
        hull() {
            translate([0, 19]) circle(r=2);
            translate([0, 13]) circle(r=3.2);
            translate([0, -20]) circle(r=1.6);
        }
        Both() {
            offset(r=0.8) polygon([[0, 9], [17.5, -5], [17.5, -8], [0, -2]]);
            offset(r=0.8) polygon([[0, -12], [8, -18.5], [8, -21], [0, -18]]);
            Path([[9.5, 1], [9.5, 5]], 2.8);
        }
    }
}

module Walk(color) {
    if (color == "white") {
        translate([1.5, 20]) circle(r=4.4);
        Path([[0.5, 10.5], [-1, -3]], 6.5);
        Path([[-0.5, -3], [5, -11], [6.5, -23], [9.5, -23]], 4);
        Path([[-1.5, -3], [-4, -12], [-11, -21]], 4);
        Path([[1, 11.5], [7.5, 5], [13, 3]], 3.4);
        Path([[0, 11.5], [-7.5, 6], [-9, -2]], 3.4);
    }
}

module Ghost(color) {
    if (color == "white") difference() {
        union() {
            translate([0, 8]) circle(r=15);
            translate([-15, -17]) square([30, 25]);
            for (x = [-11.25, -3.75, 3.75, 11.25]) translate([x, -17]) circle(r=3.75);
        }
        Both() translate([5.5, 9]) scale([0.75, 1]) circle(r=3.8);
        translate([0, -4.5]) scale([0.8, 1]) circle(r=3.2);
    }
}

module Skull(color) {
    if (color == "white") difference() {
        union() {
            translate([0, 5]) scale([1.06, 1]) circle(r=16.5);
            translate([-8, -17]) offset(r=2) square([16, 12]);
        }
        Both() {
            translate([7, 4.5]) circle(r=4.5);
            Path([[2.4, -20], [2.4, -13.5]], 1.3);
            Path([[6.6, -20], [6.6, -13.5]], 1.3);
        }
        offset(r=0.6) polygon([[0, -2], [2, -6], [-2, -6]]);
    }
}

module Coffee(color) {
    if (color == "white") {
        difference() {
            translate([9.5, -7]) Ring(7.5, 4.5);
            translate([-15, -17]) square([24, 22]);
        }
        hull() {
            translate([-14.5, 2]) square([24, 2]);
            translate([-10.5, -14]) circle(r=2.5);
            translate([5.5, -14]) circle(r=2.5);
        }
        Path([[-16.5, -20], [13, -20]], 2.6);
        for (x = [-9.5, -2.5, 4.5])
            Path([for (i = [0 : 12]) [x + 1.5 * sin(i * 30), 8.5 + i]], 2.2);
    }
}

module PartlySunny(color) {
    if (color == "white") PartlySunnyCloud();
    if (color == "yellow") difference() {
        translate([5.5, 9]) SunShape(7.5, 10, 12.3, 2.4, 180);
        offset(delta=1.2) PartlySunnyCloud();
    }
}

module PartlySunnyCloud() {
    translate([-1.5, -16]) scale(0.93) CloudShape();
}

module Storm(color) {
    if (color == "white") translate([0, 2]) CloudShape();
    if (color == "yellow") offset(r=0.5)
        polygon([[0, -1.8], [-7, -13.5], [-1, -13.5], [-4, -25], [8, -9.5], [1.8, -9.5], [6.5, -1.8]]);
}

// ---- Shapes ----

module FaceShape() {
    circle(r=19, $fn=128);
}

module Eye() {
    translate([7, 6]) scale([0.8, 1]) circle(r=3.6);
}

// Open laughing mouth
module Laugh(r, top) {
    offset(r=1) intersection() {
        translate([0, top]) circle(r=r - 1);
        translate([-20, top - 21]) square([40, 20]);
    }
}

module Smile() {
    Arc([0, -3], 8.5, 200, 340, 2.4);
}

module HeartShape() {
    Both() hull() {
        translate([9, 8]) circle(r=10);
        translate([0, -19]) circle(r=1);
    }
}

module CloudShape() {
    translate([-11.5, 7]) circle(r=7);
    translate([-2, 12.5]) circle(r=9.5);
    translate([10, 8.5]) circle(r=8.5);
    translate([-11.5, 0]) square([21.5, 9]);
}

module SunShape(r, inner, outer, width, to=315) {
    circle(r=r);
    for (a = [0 : 45 : to]) rotate(a) Path([[inner, 0], [outer, 0]], width);
}

module StarShape(r) {
    polygon([for (i = [0 : 9]) (i % 2 == 0 ? r : r * 0.45) * [sin(i * 36), cos(i * 36)]]);
}

// The shape and its mirror image
module Both() {
    children();
    mirror([1, 0]) children();
}

module Ring(r, inner) {
    difference() {
        circle(r=r);
        circle(r=inner);
    }
}

module Arc(center, r, from, to, width) {
    Path([for (i = [0 : 16]) center + r * [cos(from + (to - from) * i / 16),
                                           sin(from + (to - from) * i / 16)]], width);
}

// A round drop with its center at the origin, and the point at the top
module Drop(r, height) {
    hull() {
        circle(r=r);
        translate([0, height - 0.6]) circle(r=0.6);
    }
}

// A line with round ends
module Path(points, width) {
    for (i = [0 : len(points) - 2]) hull() {
        translate(points[i]) circle(d=width, $fn=24);
        translate(points[i+1]) circle(d=width, $fn=24);
    }
}
