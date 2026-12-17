"""The wires, the fixed joins inside parts, the fuses and the build order. Everything the page says comes from here."""

JOBS = [
    ("bat", "Battery plus", "12.8 V, always behind a fuse"),
    ("gnd", "Ground", "the way back to battery minus"),
    ("mot", "Motor power", "after relay K1, and the brake loop"),
    ("stop", "Stop loop and servo power", "everything the stop button switches off"),
    ("log", "5 V and 3.3 V", "low power for boards and sensors"),
    ("sig", "Signals", "messages, pulses and counts"),
    ("usb", "USB", "camera cables"),
]

# fuse: id, node in, node out, amps, only on this kit, what it feeds
FUSES = [
    ("F1", "F1.1", "F1.2", 30, None, "the whole rover"),
    ("F7", "F7.1", "F7.2", 10, None, "the charge socket"),
    ("C1", "FB1.+", "FB1.C1", 15, None, "the motors"),
    ("C2", "FB1.+", "FB1.C2", 10, None, "the servos"),
    ("C3", "FB1.+", "FB1.C3", 5, None, "the Jetson"),
    ("C4", "FB1.+", "FB1.C4", 5, "agx", "the USB hub"),
    ("C5", "FB1.+", "FB1.C5", 3, None, "the stop loop and the controller's brain"),
]

# biggest fuse we allow on each wire size. Stricter than the usual boat and car tables.
MAX_FUSE = {12: 30, 14: 20, 16: 15, 18: 10, 20: 5, 22: 5, 24: 2, 26: 1}

W = []  # job, from, to, AWG, fuse, end at from, end at to, note, only, needs


def w(step, job, a, b, awg, fuse, ca, cb, note="", only=None, needs=(), opt=False):
    W.append(dict(step=step, job=job, a=a, b=b, awg=awg, fuse=fuse, ca=ca, cb=cb, note=note, only=only, needs=list(needs), opt=opt))


RING8, RING10, RB, TAB, SKT = "no. 8 ring", "no. 10 ring", "battery ring", "6.3 mm push-on", "0.1 in socket"
SCR, SOL = "bare end under screw", "solder"

w("grounds", "gnd", "RC1.B-", "FB1.N6", 14, None, SCR, RING8, "Never put a switch or a fuse in this wire.")
w("grounds", "gnd", "TB1.b5", "FB1.N1", 16, None, RING8, RING8, "One wire brings ground to the strip.")

w("feed", "bat", "F1.2", "KEY.IN", 12, "F1", "crimp", SOL, "Use the holder's own lead if it reaches.")
w("feed", "bat", "KEY.OUT", "FB1.+", 12, "F1", SOL, RING10, "Only the plus side is ever switched.")

w("charge", "bat", "KEY.IN", "F7.1", 12, "F1", SOL, "crimp", "Use the holder's own 12 AWG lead: until it reaches F7, only the 30 A fuse protects it. If both wires will not fit in the key's cup, crimp them together just below it. It joins before the key, so you can charge with the key out.")
w("charge", "bat", "F7.2", "J2.1+", 14, "F7", "crimp", SCR)
w("charge", "gnd", "J2.1-", "FB1.N3", 14, None, SCR, RING8)
w("charge", "bat", "CHG.+", "P1.1+", 16, None, "charger's own lead", SCR, "Outside the rover. The charger limits itself to 5 A.")
w("charge", "gnd", "CHG.-", "P1.1-", 16, None, "charger's own lead", SCR, "Outside the rover.")

w("k1", "bat", "FB1.C1", "K1.30", 14, "C1", RING8, TAB)
w("k1", "mot", "K1.87", "RC1.B+", 14, "C1", TAB, SCR, "Live only while the stop button is out.")
w("k1", "bat", "D1.K", "K1.30", 16, "C1", SOL, TAB, "Striped end (and the metal tab) to 30.")
w("k1", "mot", "D1.A", "K1.87", 16, "C1", SOL, TAB, "Plain end to 87.")

w("loopa", "stop", "FB1.C5", "TB1.b1", 20, "C5", RING8, RING8, "One wire feeds posts 1 to 4.")
w("loopa", "stop", "TB1.t1", "S1.A1", 20, "C5", RING8, SCR, "Up to the lid. Leave slack so the lid can open.")
w("loopa", "stop", "S1.A2", "K1.86", 20, "C5", SCR, TAB)
w("loopa", "gnd", "K1.85", "TB1.b6", 20, None, TAB, RING8)
w("loopa", "stop", "D3.K", "K1.86", 22, "C5", SOL, SOL, "Stripe to 86.")
w("loopa", "gnd", "D3.A", "K1.85", 22, None, SOL, SOL)

w("loopb", "stop", "TB1.t2", "S1.B1", 20, "C5", RING8, SCR, "Its own wire, so one break cannot hide the other.")
w("loopb", "stop", "S1.B2", "KS2.13", 20, "C5", SCR, SCR)
w("loopb", "gnd", "KS2.14", "TB1.b7", 20, None, SCR, RING8)
w("loopb", "stop", "D4.K", "KS2.13", 22, "C5", SCR, SCR, "Stripe to 13.")
w("loopb", "gnd", "D4.A", "KS2.14", 22, None, SCR, SCR)

w("brain", "stop", "TB1.b4", "RC1.LB+", 20, "C5", RING8, SKT, "Keeps the controller awake in a stop, so it can report why it stopped.")
w("brain", "gnd", "RC1.LB-", "TB1.b8", 20, None, SKT, RING8)

w("s3", "sig", "KS2.10", "RC1.S3", 24, None, SCR, SKT, "5 V when all is well, 0 V to say stop.")
w("s3", "gnd", "KS2.2", "RC1.S3-", 24, None, SCR, SKT)
w("s3", "sig", "R3.1", "RC1.S3", 24, None, SOL, SKT, "Solder the resistor across the back of the S3 socket.")
w("s3", "log", "R3.2", "RC1.S3+", 24, None, SOL, SKT, "The controller's own 5 V, 1 A at most.")

w("brake", "mot", "KS2.11", "RC1.M1A", 16, "C1", SCR, SCR, "Shares the M1A screw with the motor's red wire.")
w("brake", "mot", "KS2.3", "RB1.1", 16, "C1", SCR, SOL)
w("brake", "mot", "RB1.2", "RC1.M1B", 16, "C1", SOL, SCR)
w("brake", "mot", "KS2.12", "RC1.M2A", 16, "C1", SCR, SCR)
w("brake", "mot", "KS2.4", "RB2.1", 16, "C1", SCR, SOL)
w("brake", "mot", "RB2.2", "RC1.M2B", 16, "C1", SOL, SCR)

w("motors", "mot", "RC1.M1A", "MOTL.M+", 16, "C1", SCR, "3.5 mm bullet", "The motor's own leads are 18 AWG and 470 mm long. Keep the bullets inside the bay.")
w("motors", "mot", "RC1.M1B", "MOTL.M-", 16, "C1", SCR, "3.5 mm bullet")
w("motors", "mot", "RC1.M2A", "MOTR.M+", 16, "C1", SCR, "3.5 mm bullet", "If this wheel turns backwards, swap these two wires.")
w("motors", "mot", "RC1.M2B", "MOTR.M-", 16, "C1", SCR, "3.5 mm bullet")

for m, e, c, s in (("MOTL", "EN1", "a", "left"), ("MOTR", "EN2", "b", "right")):
    w("encoders", "log", f"RC1.+{c}", f"{m}.VCC", 26, None, SKT, "4-pin JST-XH plug", "Red wire of the encoder cable. 5 V from the controller.")
    w("encoders", "gnd", f"RC1.-{c}", f"{m}.GND", 26, None, SKT, "4-pin JST-XH plug", "Black wire.")
    w("encoders", "sig", f"{m}.A", f"RC1.{e}A", 26, None, "4-pin JST-XH plug", SKT, "Blue wire.", needs=["rc"])
    w("encoders", "sig", f"{m}.B", f"RC1.{e}B", 26, None, "4-pin JST-XH plug", SKT, "White wire. If the count runs backwards, swap A and B.", needs=["rc"])

w("servo", "bat", "FB1.C2", "KS2.9", 16, "C2", RING8, SCR)
w("servo", "stop", "KS2.5", "BEC.IN+", 16, "C2", SCR, "supply's own lead", "Dead as soon as K2 drops out.")
w("servo", "gnd", "BEC.IN-", "FB1.N4", 16, None, "supply's own lead", RING8)
w("servo", "stop", "BEC.OUT+", "WGP.1", 16, None, "supply's own lead", "lever slot", "7.4 V. The supply shuts itself down on a short.")
w("servo", "gnd", "BEC.OUT-", "WGN.1", 16, None, "supply's own lead", "lever slot")
w("servo", "stop", "WGP.2", "SRVR.+", 16, None, "lever slot", "servo plug, middle", "The last bit is the servo's own thinner lead.")
w("servo", "stop", "WGP.3", "SRVL.+", 16, None, "lever slot", "servo plug, middle")
w("servo", "gnd", "WGN.2", "SRVR.-", 16, None, "lever slot", "servo plug")
w("servo", "gnd", "WGN.3", "SRVL.-", 16, None, "lever slot", "servo plug")

w("jetson", "bat", "FB1.C3", "J1.tip", 18, "C3", RING8, SOL, "Centre is plus.")
w("jetson", "gnd", "J1.sleeve", "FB1.N2", 18, None, SOL, RING8)
w("jetson", "bat", "D2.K", "J1.tip", 18, "C3", SOL, SOL, "Band to plus.")
w("jetson", "gnd", "D2.A", "J1.sleeve", 18, None, SOL, SOL)

w("hub", "bat", "FB1.C4", "HUB.V+", 18, "C4", RING8, SCR, "AGX kit only. On an NX leave fuse C4 out.", "agx")
w("hub", "gnd", "HUB.V-", "FB1.N5", 18, None, SCR, RING8, "", "agx")

w("i2c", "log", "JET.1", "PCA.VCC", 24, None, SKT, SKT, "3.3 V. Not 5 V.", needs=["jet"])
w("i2c", "sig", "JET.3", "PCA.SDA", 24, None, SKT, SKT, "I2C data, bus 8.", needs=["jet", "pca"])
w("i2c", "sig", "JET.5", "PCA.SCL", 24, None, SKT, SKT, "I2C clock.", needs=["jet", "pca"])
w("i2c", "gnd", "JET.9", "PCA.GND", 24, None, SKT, SKT)
w("i2c", "log", "PCA.VCCR", "IMU.VIN", 26, None, SKT, SKT, "Optional sensor, carries on from the far side of the servo board.", opt=True)
w("i2c", "sig", "PCA.SDAR", "IMU.SDA", 26, None, SKT, SKT, "", needs=["jet", "pca"], opt=True)
w("i2c", "sig", "PCA.SCLR", "IMU.SCL", 26, None, SKT, SKT, "", needs=["jet", "pca"], opt=True)
w("i2c", "gnd", "PCA.GNDR", "IMU.GND", 26, None, SKT, SKT, "", opt=True)

w("buffer", "log", "JET.2", "SB.5V", 24, None, SKT, SKT, "5 V from the Jetson.")
w("buffer", "gnd", "JET.14", "SB.GND", 24, None, SKT, SKT)
w("buffer", "sig", "PCA.0", "SB.IN0", 24, None, SKT, SKT, "Left servo pulse.", needs=["jet", "pca"])
w("buffer", "sig", "PCA.1", "SB.IN1", 24, None, SKT, SKT, "Right servo pulse.", needs=["jet", "pca"])
w("buffer", "sig", "SB.OUTL", "SRVL.SIG", 24, None, SKT, "servo plug", "5 V pulse, through a 1k resistor on the board.", needs=["jet", "pca", "sb"])
w("buffer", "sig", "SB.OUTR", "SRVR.SIG", 24, None, SKT, "servo plug", "", needs=["jet", "pca", "sb"])

w("bumpers", "sig", "R2P.L", "SWL.COM", 24, None, "solder", "solder", "0 V is clear, 3.3 V is a hit or a broken wire.", needs=["jet"])
w("bumpers", "gnd", "SWL.NC", "JET.25", 24, None, "solder", SKT)
w("bumpers", "sig", "R2P.R", "SWR.COM", 24, None, "solder", "solder", "", needs=["jet"])
w("bumpers", "gnd", "SWR.NC", "JET.30", 24, None, "solder", SKT)

w("serial", "sig", "JET.8", "RC1.S1", 24, None, SKT, SKT, "Jetson talks, controller listens.", needs=["jet", "rc"])
w("serial", "sig", "RC1.S2", "JET.10", 24, None, SKT, SKT, "Controller answers at 3.3 V. Straight wire, no resistors.", needs=["jet", "rc"])
w("serial", "gnd", "JET.6", "RC1.S1-", 24, None, SKT, SKT)

w("fan", "log", "JET.4", "FAN.5V", 26, None, SKT, "fan plug")
w("fan", "gnd", "JET.20", "FAN.GND", 26, None, SKT, "fan plug")

w("cams", "usb", "HUB.UP", "JET.USBC", "USB", None, "USB-A", "USB-C", "The short cable that comes with the hub, with a USB-C end. Not the flashing port.", "agx")
for c, n in ((1, "front"), (2, "left"), (3, "right"), (4, "rear")):
    w("cams", "usb", f"CAM{c}.USB", f"HUB.P{c}", "USB", None, "USB-C", "USB-A", f"{n.capitalize()} camera. USB 3 cable, 2 m or less.", "agx")
    w("cams", "usb", f"CAM{c}.USB", f"JET.A{c}", "USB", None, "USB-C", "USB-A", f"{n.capitalize()} camera. Any of the four ports will do.", "nx")

w("battery", "bat", "BAT.+", "F1.1", 12, "none", RB, "crimp", "Under 18 cm long. This is the only piece no fuse protects.")
w("battery", "gnd", "BAT.-", "FB1.-", 12, None, RB, RING10, "Last wire on, first wire off.")


def links():
    L = [("FB1.-", f"FB1.N{i}") for i in range(1, 7)]
    for i in range(1, 9):
        L.append((f"TB1.t{i}", f"TB1.b{i}"))
        if i not in (1, 5):
            L.append((f"TB1.t{i-1}", f"TB1.t{i}"))
    rc_g = [f"RC1.S{i}-" for i in range(1, 6)] + ["RC1.-a", "RC1.-b", "RC1.LB-"]
    L += [("RC1.B-", g) for g in rc_g]
    L += [("RC1.S1+", g) for g in [f"RC1.S{i}+" for i in range(2, 6)] + ["RC1.+a", "RC1.+b"]]
    L += [("BEC.IN-", "BEC.OUT-")]
    for k in ("WGP", "WGN"):
        L += [(f"{k}.1", f"{k}.2"), (f"{k}.1", f"{k}.3")]
    L += [(f"PCA.{n}", f"PCA.{n}R") for n in ("GND", "OE", "SCL", "SDA", "VCC", "V+")]
    L += [("JET.DC-", f"JET.{g}") for g in (6, 9, 14, 20, 25, 30, 34, 39)]
    L += [("JET.1", "JET.17"), ("JET.2", "JET.4")]
    L += [("J1.tip", "JET.DC+"), ("J1.sleeve", "JET.DC-")]
    L += [("R2P.13", "JET.13"), ("R2P.15", "JET.15"), ("R2P.17", "JET.17"), ("R2P.L", "R2P.13"), ("R2P.R", "R2P.15")]
    return L


FAULTS = {
    "K1": "relay K1 welded shut", "K2": "relay K2 stuck in", "S1A": "stop contact A stuck shut", "S1B": "stop contact B stuck shut",
    "D1": "diode D1 shorted", "D2": "diode D2 shorted", "D3": "diode D3 shorted", "D4": "diode D4 shorted",
}

STEPS = [
    dict(id="prep", title="Get ready", parts=["BAT", "FB1", "KEY"], do=[
        "Keep the battery in its box, in another room if you can. It goes in last.",
        "Pull every fuse out. Leave the main key out.",
        "Set up a multimeter. You will use three settings: DC volts, ohms, and the beep setting, which beeps when two points are joined.",
        "Put a numbered tape flag on both ends of every wire. The numbers in this page are the ones to write."],
        check="Touch the two meter tips together on the beep setting. It should beep.",
        tools="Wire stripper, crimper for ring and push-on ends, soldering iron, multimeter, heat shrink."),
    dict(id="solder", title="Solder the buffer board and the pull-up plug", parts=["SB", "R2P"], do=[
        "Buffer board: fit the 74HCT125 chip with its notch to the left. Pin 1 is bottom left, and you count anticlockwise.",
        "5V pin to chip pins 14, 10 and 13. GND pin to chip pins 7, 1, 4, 9 and 12.",
        "IN0 to chip pin 2. Chip pin 3 through a 1k resistor to OUT L. IN1 to chip pin 5. Chip pin 6 through a 1k resistor to OUT R.",
        "Put a 0.1 uF capacitor straight across chip pins 14 and 7. It keeps the chip's 5 V steady.",
        "Pull-up plug: on a 3-pin socket for Jetson pins 13, 15 and 17, solder 1k from 17 to 13 and 1k from 17 to 15. The L wire joins 13, the R wire joins 15."],
        check="Ohms, on the buffer board: 5V to GND must not read near 0. On the pull-up plug: 17 to 13 reads about 1,000 ohm, and so does 17 to 15."),
    dict(id="grounds", title="Ground wires first", parts=["FB1", "RC1", "TB1"], do=[
        "Run these two, then keep adding grounds to the same bar as you go. Ground is the shared way home to battery minus."],
        check="Ohms from the motor controller's − screw to the fuse block's ground stud: under 0.2. Tug the wire. This is the most important screw on the rover."),
    dict(id="feed", title="Main feed through the key", parts=["F1", "KEY", "FB1"], do=[
        "Solder the two thick wires into the socket half of the XT90-S. Slide heat shrink on first.",
        "Solder a short loop of 12 AWG across the other half. That is your key.",
        "Leave the battery end of fuse F1 taped over."],
        check="Beep from F1's key end to the fuse block's + stud: silent with the key out, a beep with the key in. From + stud to ground stud: never a beep."),
    dict(id="charge", title="Charge socket", parts=["F7", "J2", "P1", "CHG"], do=[
        "Put F7 and its wires in. It joins on the battery side of the key.",
        "Wire the charger's lead into the charge plug: plus to 1+, minus to 1−."],
        check="Beep from KEY IN to socket 1+ with a 10 A fuse in F7, then take the fuse out again. Socket 1− to the ground stud: beep. 1+ to 1−: silent."),
    dict(id="k1", title="Relay K1 and motor power", parts=["K1", "D1", "RC1"], do=[
        "K1 is the heavy switch between fuse C1 and the motor controller.",
        "Solder D1 to two push-on ends: stripe to 30, plain to 87. Cover the metal tab."],
        check="Ohms from K1 tab 30 to 87: open one way round. Meter on its diode setting, red tip on 87 and black on 30: about 0.3 to 0.5 V. Swap the tips: open."),
    dict(id="loopa", title="Stop loop A: button to K1", parts=["S1", "K1", "D3", "TB1"], do=[
        "Click both contact blocks onto the button. Check each says NC.",
        "Fit the links on the terminal strip: posts 1 to 4 together, posts 5 to 8 together.",
        "Solder D3 across the coil ends, stripe to 86."],
        check="Ohms from strip post 1 to post 5, button out: about 100, the coil. Press the button: open. If you read 100 with the button in, you have an NO block."),
    dict(id="loopb", title="Stop loop B: button to K2", parts=["S1", "KS2", "D4"], do=[
        "A second, separate pair of wires to the second contact.",
        "D4 goes under the socket screws with the coil wires, stripe to 13."],
        check="Pull wire " + "{S1.A2>K1.86}" + " off K1 for a moment. Ohms from post 2 to post 6, button out: some tens of ohms or more. Press: open. Put the wire back."),
    dict(id="brain", title="Power for the controller's brain", parts=["RC1", "TB1"], do=[
        "LB IN is a separate 12 V input that keeps the controller awake while the motors are cut off. Plus is the pin nearer the board edge."],
        check="Beep from LB IN − to the controller's − screw. Beep from LB IN + to strip post 4. With the stop button held in, no beep between the two."),
    dict(id="s3", title="Tell the controller about a stop", parts=["KS2", "RC1", "R3"], do=[
        "Pin S3 has three pins in a column: signal at the edge, then 5 V, then ground.",
        "When K2 drops out, its screws 10 and 2 join and pull the signal to ground."],
        check="With nothing powered, K2 is dropped out: beep from S3 signal to S3 ground. Lift K2 out of its socket: about 1,000 ohm from S3 signal to S3 5 V."),
    dict(id="brake", title="Brake resistors", parts=["KS2", "RB1", "RB2", "RC1"], do=[
        "Screw both resistors to a flat piece of aluminium if you have one.",
        "Each one waits across a motor and only joins in when K2 drops out."],
        check="K2 in its socket, nothing powered: M1A to M1B reads about 1 ohm, and so does M2A to M2B. Lift K2 out: neither reads 1 any more."),
    dict(id="motors", title="Motor wires", parts=["MOTL", "MOTR", "RC1"], do=[
        "Solder bullets on the controller's wires so they push onto the motor's own red and black.",
        "Never unplug a motor from the controller while it is running."],
        check="Beep from M1A to the left motor's red lead, and from M2A to the right motor's red lead. No beep from any motor screw to ground."),
    dict(id="encoders", title="Encoder cables", parts=["MOTL", "MOTR", "RC1"], do=[
        "Each cable has one 4-pin plug for the motor and four loose sockets for the controller.",
        "A and B go on EN1 (left) or EN2 (right), A nearer the board edge. 5 V and ground go on the two + − columns next to them."],
        check="Beep from each red wire to S1's middle pin (5 V) and from each black wire to the − screw. Red to black: no beep."),
    dict(id="servo", title="Servo power", parts=["BEC", "KS2", "WGP", "WGN", "SRVL", "SRVR"], do=[
        "Set the jumper on the servo supply to its two outer pins: 7.4 V.",
        "Make up two servo leads with a plug for each servo. Leave the servos unplugged for now."],
        check="Beep from the supply's black input to its black output: they must be joined. If they are not, stop and ask. K2 dropped out: no beep from C2 to the supply's red input."),
    dict(id="jetson", title="Jetson power plug", parts=["J1", "D2", "JET", "FB1"], do=[
        "Solder the plug: centre lug to fuse C3, outside lug to ground.",
        "Solder D2 across the lugs, band to the centre. Leave the plug hanging free, not in the Jetson."],
        check="Beep from the plug's centre hole to the C3 screw, and from its outside to ground. Centre to outside: no beep either way round."),
    dict(id="hub", title="USB hub power", parts=["HUB", "FB1"], only="agx", do=[
        "Only for the AGX kit. The two green posts are marked VIN and a ground sign."],
        check="Beep from C4 to VIN and from the ground post to the ground stud."),
    dict(id="i2c", title="Jetson to servo board", parts=["JET", "PCA", "IMU"], do=[
        "Find pin 1 on the Jetson first. On the AGX check that jumper J514 is on pins 1 and 2 (3.3 V).",
        "Four wires: 3.3 V, SDA, SCL and ground. The motion sensor is optional and carries on from the far side."],
        check="Beep from the board's VCC to Jetson pin 1 and from its GND to pin 9. No beep from VCC to GND."),
    dict(id="buffer", title="Servo signals", parts=["SB", "PCA", "SRVL", "SRVR", "JET"], do=[
        "Channel 0 is the left servo, channel 1 is the right. Use the PWM pins, the row closest to the middle of the board.",
        "Run each signal next to that servo's plus and minus."],
        check="Beep from PWM 0 to the buffer board's IN0. OUT L to the left servo's signal pin: beep."),
    dict(id="bumpers", title="Bumper switches", parts=["SWL", "SWR", "R2P", "JET"], do=[
        "Solder to COM and NC. Leave NO empty.",
        "Push the pull-up plug onto pins 13, 15 and 17."],
        check="Beep from Jetson pin 13 to pin 25: beeps, and stops when you push the left roller. Same for pin 15 to pin 30 on the right."),
    dict(id="serial", title="Jetson to motor controller", parts=["JET", "RC1"], do=[
        "Three wires: transmit to S1, receive from S2, and a ground beside them.",
        "The controller's answer is already 3.3 V, so there are no resistors here."],
        check="Beep from pin 8 to S1's edge pin, pin 10 to S2's edge pin, and pin 6 to S1's inner pin."),
    dict(id="fan", title="Fan", parts=["FAN", "JET"], do=["Yellow to pin 4, black to pin 20. The green speed wire stays empty."],
        check="No beep from pin 4 to pin 20."),
    dict(id="cams", title="Camera cables", parts=["CAM1", "CAM2", "CAM3", "CAM4", "HUB", "JET"], do=[
        "Plug in the four cameras. Use cables marked USB 3 or 5 Gbit/s."],
        check="Tug each plug. Leave slack for the lid to open."),
    dict(id="battery", title="Battery, last of all", parts=["BAT", "F1", "FB1"], do=[
        "Key out, all fuses out. Take off rings and bracelets.",
        "Plus first: battery to fuse F1. Then minus to the ground stud. Expect no spark at all.",
        "Strap the battery down and cover the plus terminal."],
        check="First, before it goes on: ohms from + stud to ground stud with the key in must not be near 0. After: volts at F1's battery end to ground, about 13. Past the fuse: 0."),
    dict(id="up1", title="Power up 1: main fuse and key", parts=["F1", "KEY", "FB1"], power=["F1", "F7"], do=[
        "Lift the back wheels off the ground and block the rover up. Keep them up until the last step.",
        "Put in fuse F1, then F7. Push the key home in one move."],
        check="Volts from the + stud to the ground stud: 12.8 to 13.4. Each circuit screw C1 to C5: 0."),
    dict(id="up2", title="Power up 2: the stop loop", parts=["S1", "K1", "KS2"], power=["F1", "F7", "C5"], do=[
        "Put in C5 (3 A). Both relays should click and the controller's lights come on.",
        "Press the button: both drop out with a click. Twist to release: both come back."],
        check="Feel each relay in turn. If only one clicks, find out why before you go on. If K2's light stays off, swap wires 13 and 14 and turn D4 around."),
    dict(id="up3", title="Power up 3: motors", parts=["K1", "RC1", "MOTL", "MOTR"], power=["F1", "F7", "C5", "C1"], do=[
        "Put in C1 (15 A).",
        "With a laptop on the controller's USB port, set: packet serial 38400, address 0x80, timeout 0.2 s, 4.5 A per motor, S3 as E-stop, idle mode to electric braking, battery limits 11 to 16 V."],
        check="Volts at the controller's + and − screws: the same as the battery. Press stop: it drops and keeps dropping. Time it and write it down, nobody has measured it yet. If it stays up, K1 or D1 is bad."),
    dict(id="up4", title="Power up 4: Jetson", parts=["J1", "JET"], power=["F1", "F7", "C5", "C1", "C3"], do=[
        "Put in C3 (5 A). Measure the plug before it goes anywhere near the Jetson.",
        "Then press stop, plug the Jetson in, and let it start."],
        check="Plug: 12 to 14 V with the red tip in the centre. A minus sign means it is backwards: stop. With the button pressed the Jetson must stay on."),
    dict(id="up5", title="Power up 5: hub", parts=["HUB", "CAM1"], only="agx", power=["F1", "F7", "C5", "C1", "C3", "C4"], do=[
        "Put in C4 (5 A). The hub's light comes on."], check="All four cameras show up on the Jetson at USB 3 speed."),
    dict(id="up6", title="Power up 6: servos", parts=["BEC", "WGP", "SRVL", "SRVR"], power=["F1", "F7", "C5", "C1", "C3", "C4", "C2"], do=[
        "Put in C2 (10 A). Measure first, then plug in one servo at a time with the steering rods off."],
        check="Volts between the two splitters: 7.4. Press stop: 0. Hands clear, servos move when they get power."),
    dict(id="daily", title="Before every drive", parts=["S1", "SWL", "SWR", "KEY"], power=["F1", "F7", "C5", "C1", "C3", "C4", "C2"], do=[
        "Press stop. The Jetson should read the controller's E-stop flag, see its battery reading fall, and refuse to drive.",
        "Push each bumper. The Jetson should name the right side.",
        "Once a month, wheels up and turning: pull the key. Both relays must click and the wheels must stop fast."],
        check="If any one of these fails, do not drive. A hidden fault in a stop system stays hidden until you test it."),
]

SETTINGS = [
    ("Motor controller", "Packet serial, 38400, address 0x80, timeout 0.2 s"),
    ("Motor current", "4.5 A per motor"),
    ("Pin S3", "E-stop, the non-latching kind"),
    ("Idle mode", "Electric braking, so the motors stop pushing power back when nothing talks to the controller"),
    ("Controller battery limits", "11.0 V lowest, 16.0 V highest"),
    ("Servo supply", "7.4 V, jumper on the two outer pins"),
    ("AGX only", "Jumper J514 on pins 1 and 2, 30 W power mode"),
    ("Battery warnings", "Warn at 12.8 V, stop driving at 12.4 V, shut down at 12.0 V (averaged over 10 s)"),
]

# what the review changed, and what it costs
REVIEW = [
    ("Bumper switches: not the common part", "The usual SS-5GL2 is wrong here. Omron says it needs at least 160 mA at 5 V. This wire carries about 3 mA. Buy two SS-01GL2 (gold contacts, made for 1 mA). Same size, about $2.51 each. They have solder lugs, not push-on tabs."),
    ("Jetson fuse on the AGX: 5 A, not 7.5 A", "The power plug is rated 5 A, so a 7.5 A fuse would not protect it. In 30 W mode the AGX needs about 3 to 4 A. Fuses to buy: 30 x1, 15 x1, 10 x2, 5 x2 (one on an NX), 3 x1, plus one spare of each."),
    ("Leave out resistor R1", "The notes put a 1k resistor across relay K1. The controller's manual only asks for it at 48 V and up. With it in, a welded K1 looks the same as a healthy one. Without it, the voltage at the controller falls after every stop and you can check that."),
    ("Leave out one ground wire", "The notes run a ground from the Jetson's pins to the servo supply. If the supply's real ground came loose, up to 10 A of servo current would try to go home through the Jetson. The two already share a ground at the fuse block."),
    ("Encoder 5 V and ground", "EN1 and EN2 have only A and B. The 5 V and ground come from the two + − columns beside them."),
    ("Add two splitters", "Two 3-way lever connectors rated 20 A, to share the servo supply between two servos. About $2 to $4."),
    ("Add one capacitor", "0.1 uF across the buffer chip's pins 14 and 7. A few cents."),
    ("The piece before F7: 12 AWG, not 14", "From the key to fuse F7 only the 30 A main fuse protects the wire, and 30 A is too much for 14 AWG. The fuse holder already comes with 12 AWG leads, so use those."),
    ("Set the idle mode to braking", "If you pull the key while rolling, the spinning motors can keep the relays held in by themselves. Electric braking plus the 0.2 s timeout stops that. Test it with the wheels off the ground."),
    ("Pull the key to charge", "The charger holds about 14.6 V. Relay K2's family is only rated to about 10 percent over 12 V."),
]

UNSURE = [
    "Where the 40-pin strip and the ports sit on either Xavier. The order of the pins is real.",
    "Which side of the Bioenno battery is plus, and its terminal size.",
    "The screw numbers on the stop button's contact blocks.",
    "Where 1+ and 1− sit on the Neutrik plug and socket. Read the print on the part.",
    "The colours of the servo supply's leads and of the servo leads. Plus is the middle wire on a servo plug.",
    "The Noctua fan's plug order (from memory).",
    "The size of the spark-killing resistor inside the XT90-S.",
    "Relay K2's coil current, its polarity, and its highest safe voltage (the 10 percent figure is from another maker's version of the same relay).",
]
CONFIRMED = [
    ("RoboClaw 2x15A", "Basicmicro data sheet and Pololu's board photo"), ("Fuse block 5025", "Blue Sea's dimension drawing"), ("Relay K1", "Panasonic CB data sheet"),
    ("Relay K2 and socket", "AutomationDirect drawings"), ("Motor and encoder plug", "moulded on goBILDA's motor cap, cable colours from their photo"), ("Servo board 815 and sensor 4754", "Adafruit's board photos"),
    ("USB hub", "Waveshare's photos"), ("Xavier 40-pin order", "JetsonHacks tables for both kits"), ("Bumper switch", "Omron SS data sheet"), ("Buffer chip", "TI's standard pin order"),
    ("Servo supply jumper", "Spektrum's manual"),
]
