// node test_wiring.mjs : checks the circuit itself, with the same solver the page uses.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
const here = dirname(fileURLToPath(import.meta.url));
const { makeEngine } = createRequire(import.meta.url)(join(here, "engine.js"));
const D = JSON.parse(readFileSync(join(here, "wiring.json"), "utf8"));
const E = makeEngine(D); let fails = 0;
const ok = (c, t, x = "") => { if (!c) fails++; console.log((c ? "ok    " : "FAIL  ") + t + (x ? "  " + x : "")); };
for (const board of ["agx", "nx"]) {
  console.log("\n" + board.toUpperCase());
  const run = f => { const s = E.fresh(); s.board = board; f && f(s); return E.solve(s); };
  let r = run();
  ok(r.on.jet && r.on.rc && r.on.bec && r.k1 && r.k2, "everything on");
  ok(r.mot.MOTL.state === "drive" && r.mot.MOTR.state === "drive" && !r.mot.MOTL.res && !r.mot.MOTR.res, "both motors can drive, brakes out");
  ok(r.srv.SRVL === "steer" && r.srv.SRVR === "steer", "both servos steer"); ok(Object.values(r.cam).every(Boolean) && r.fan && r.imu, "cameras, fan, motion sensor");
  ok(r.bump.SWL === "clear" && r.bump.SWR === "clear", "bumpers read clear"); ok(r.on.hub === (board === "agx"), "hub only on the AGX");
  ok(!r.thin().length, "no thin ground paths in normal use");
  const sup = ["BAT.+", "BEC.OUT+", "RC1.S1+", "JET.2", "JET.1", "BAT.-"]; ok(sup.every((a, i) => sup.every((b, j) => i === j || !r.same(a, b))), "12.8, 7.4, 5, 5, 3.3 V and ground never touch");
  const dead = D.wires.filter(w => E.has(w, board) && w.n && !["w"].includes(w.id) && r.wire(w).s === "off" && !["CHG.+", "CHG.-"].includes(w.a)).map(w => w.n + " " + w.a + ">" + w.b);
  ok(dead.length === 2 && dead.every(x => /RB\d\.1/.test(x)), "only the two resting brake wires are idle", dead.join(", "));
  r = run(s => s.stop = true);
  ok(r.on.jet && r.on.rc && !r.on.rcMain && !r.on.bec, "stop: Jetson and controller brain stay on, motor and servo power off");
  ok(r.mot.MOTL.state === "brake" && r.mot.MOTR.state === "brake" && r.s3low, "stop: both motors on their resistors, S3 low"); ok(r.srv.SRVL === "limp", "stop: servos limp");
  r = run(s => s.key = false); ok(!r.on.jet && !r.on.rc && !r.on.bec && r.mot.MOTL.state === "brake", "key out: all off, motors on their resistors");
  const hot = D.wires.filter(w => E.has(w, board) && w.job !== "gnd" && r.wire(w).s === "on").map(w => w.a + ">" + w.b); ok(hot.every(x => /^(BAT|F1|KEY\.IN|F7)/.test(x)), "key out: only the battery stub is live", hot.join(", "));
  r = run(s => { s.left = true; }); ok(r.bump.SWL === "hit" && r.bump.SWR === "clear" && r.mot.MOTL.state === "drive", "left bumper: Jetson told, power stays on");
  for (const [f, t] of [["F1", x => !x.on.jet], ["C1", x => !x.mot.MOTL.canDrive && x.on.jet], ["C2", x => x.srv.SRVL === "limp" && x.mot.MOTL.state === "drive"], ["C3", x => !x.on.jet && x.mot.MOTL.state !== "drive"], ["C5", x => !x.k1 && !x.k2 && x.mot.MOTL.state === "brake"]]) ok(t(run(s => s.blown.add(f))), "fuse " + f + " blown does what it should");
  const F = E.singleFaults(board), drv = F.filter(x => x.drive), nb = F.filter(x => !x.brake), sv = F.filter(x => x.servo), nf = F.filter(x => x.nofuse);
  ok(!drv.length, `${F.length} single faults with stop pressed: motors can be driven in ${drv.length}`, drv.map(x => x.label).join("; "));
  console.log("      not braked in " + nb.length + ": " + nb.map(x => x.label).join("; ")); console.log("      servos still powered in " + sv.length + ": " + sv.map(x => x.label).join("; ")); console.log("      no fuse in " + nf.length + ": " + nf.map(x => x.label).join("; "));
  const S = E.shorts(board); const un = S.filter(x => !x.fuse); ok(un.every(x => /^(BAT\.\+|F1\.1)$/.test(x.node)), `${S.length} short-to-ground tests: a fuse opens in all but the battery stub`, un.map(x => x.node).join(", "));
  const amps = Object.fromEntries(D.fuses.map(f => [f.id, f.amps])); const odd = S.filter(x => x.fuse && amps[x.fuse] > D.maxfuse[D.wires.find(w => w.id === x.wire).awg]);
  ok(!odd.length, "the fuse that opens is never too big for that wire", odd.map(x => x.n + " " + x.node + " " + x.fuse).join("; "));
  for (const w of D.wires) if (E.has(w, board) && w.job === "gnd") { const s = E.fresh(); s.board = board; s.cut.add(w.id); const t = E.solve(s).thin(); if (t.length) console.log(`      loose ground ${w.n} ${w.a}: ` + t.map(x => `${x.name} (${x.amps} A) goes home through a ${x.cap} A wire, no. ${x.wires.map(i => i.slice(1)).join(" ")}`).join("; ")); }
}
console.log(fails ? `\n${fails} FAILED` : "\nall good"); process.exit(fails ? 1 : 0);
