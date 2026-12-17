/* Works out what has power from the wire list alone. Shared by the page and by test_wiring.mjs.
   A node is "PART.pin". Wires, fixed links and closed contacts join nodes; everything else follows. */
const CAP = { 12: 30, 14: 20, 16: 15, 18: 10, 20: 5, 22: 5, 24: 2, 26: 1, USB: 2 };
function makeEngine(D) {
  const idx = new Map(); const id = n => { let i = idx.get(n); if (i === undefined) { i = idx.size; idx.set(n, i); } return i; };
  for (const p of D.parts) for (const k of Object.keys(p.pins)) id(p.id + "." + k);
  for (const l of D.links) { id(l[0]); id(l[1]); }
  const has = (o, v) => !o.only || o.only === v;
  const fresh = () => ({ stop: false, key: true, left: false, right: false, charger: false, board: "agx", blown: new Set(), cut: new Set(), fault: new Set(), join: [] });
  function solve(st) {
    const blown = new Set(st.blown), popped = [];
    let k1 = false, k2 = false, up, find, nofuse = false;
    const build = () => {
      up = new Int32Array(idx.size); for (let i = 0; i < up.length; i++) up[i] = i;
      find = n => { let i = typeof n === "number" ? n : id(n); while (up[i] !== i) { up[i] = up[up[i]]; i = up[i]; } return i; };
      const j = (a, b) => { const x = find(a), y = find(b); if (x !== y) up[x] = y; };
      for (const w of D.wires) if (has(w, st.board) && !st.cut.has(w.id) && w.job !== "usb") j(w.a, w.b);
      for (const l of D.links) if (has({ only: l[2] }, st.board)) j(l[0], l[1]);
      for (const f of D.fuses) if (!blown.has(f.id) && has(f, st.board)) j(f.a, f.b);
      if (st.board === "agx" && D.wires.some(w => w.a === "HUB.UP" && !st.cut.has(w.id))) j("HUB.V-", "JET.DC-"); /* a USB cable joins grounds too */
      if (st.key) j("KEY.IN", "KEY.OUT");
      if (st.charger) { j("P1.1+", "J2.1+"); j("P1.1-", "J2.1-"); }
      if (!st.stop || st.fault.has("S1A")) j("S1.A1", "S1.A2");
      if (!st.stop || st.fault.has("S1B")) j("S1.B1", "S1.B2");
      if (k1 || st.fault.has("K1")) j("K1.30", "K1.87");
      if (st.fault.has("D1")) j("D1.A", "D1.K");
      if (st.fault.has("D2")) j("D2.A", "D2.K");
      if (st.fault.has("D3")) j("D3.A", "D3.K");
      if (st.fault.has("D4")) j("D4.A", "D4.K");
      const pulled = k2 || st.fault.has("K2");
      for (const [c, no, nc] of [["9", "5", "1"], ["10", "6", "2"], ["11", "7", "3"], ["12", "8", "4"]]) j("KS2." + c, "KS2." + (pulled ? no : nc));
      if (!st.left) j("SWL.COM", "SWL.NC"); else j("SWL.COM", "SWL.NO");
      if (!st.right) j("SWR.COM", "SWR.NC"); else j("SWR.COM", "SWR.NO");
      for (const [a, b] of st.join) j(a, b);
    };
    const P = "BAT.+", N = "BAT.-";
    const live = n => find(n) === find(P), gnd = n => find(n) === find(N);
    for (let it = 0; it < 24; it++) {
      build();
      if (live(N)) { /* dead short: the smallest fuse that clears it opens */
        const c = D.fuses.filter(f => !blown.has(f.id)).sort((x, y) => x.amps - y.amps); let ok = null;
        for (const f of c) { blown.add(f.id); build(); if (!live(N)) { ok = f; break; } blown.delete(f.id); }
        if (!ok) { nofuse = true; break; }
        popped.push(ok.id); k1 = k2 = false; continue;
      }
      const a = live("K1.86") && gnd("K1.85"), b = live("KS2.13") && gnd("KS2.14");
      if (a === k1 && b === k2) break; k1 = a; k2 = b;
    }
    const same = (a, b) => find(a) === find(b);
    const on = {};
    on.jet = !nofuse && live("JET.DC+") && gnd("JET.DC-");
    on.rcMain = !nofuse && live("RC1.B+") && gnd("RC1.B-");
    on.rc = !nofuse && gnd("RC1.B-") && (on.rcMain || live("RC1.LB+"));
    on.bec = !nofuse && live("BEC.IN+") && gnd("BEC.IN-");
    on.hub = st.board === "agx" && live("HUB.V+") && gnd("HUB.V-");
    const sup = [["BEC.OUT+", on.bec, 7.4], ["RC1.S1+", on.rc, 5], ["JET.2", on.jet, 5], ["JET.1", on.jet, 3.3]];
    const volts = n => { if (live(n)) return 12.8; for (const [s, o, v] of sup) if (o && same(n, s)) return v; return 0; };
    const s3low = same("RC1.S3", "RC1.S3-");
    const serial = same("JET.8", "RC1.S1") && same("JET.6", "RC1.S1-");
    const mot = {};
    for (const [m, a, b, r] of [["MOTL", "RC1.M1A", "RC1.M1B", "RB1"], ["MOTR", "RC1.M2A", "RC1.M2B", "RB2"]]) {
      const wired = same(m + ".M+", a) && same(m + ".M-", b);
      const res = same(m + ".M+", r + ".1") && same(m + ".M-", r + ".2");
      const canDrive = wired && on.rcMain && !s3low;
      mot[m] = { canDrive, res, state: canDrive && on.jet && serial ? "drive" : res ? "brake" : wired && on.rcMain ? "hold" : "free" };
    }
    const bus = same("JET.3", "PCA.SDA") && same("JET.5", "PCA.SCL") && on.jet && volts("PCA.VCC") === 3.3 && gnd("PCA.GND");
    const srv = {};
    for (const [s, c, i, o] of [["SRVL", "PCA.0", "SB.IN0", "SB.OUTL"], ["SRVR", "PCA.1", "SB.IN1", "SB.OUTR"]]) {
      const pw = on.bec && volts(s + ".+") === 7.4 && gnd(s + ".-");
      const sg = bus && same(c, i) && volts("SB.5V") === 5 && gnd("SB.GND") && same(o, s + ".SIG");
      srv[s] = !pw ? "limp" : sg ? "steer" : "nosignal";
    }
    const bump = {};
    for (const [b, p, r] of [["SWL", "JET.13", "R2P.13"], ["SWR", "JET.15", "R2P.15"]]) bump[b] = !on.jet ? "none" : gnd(p) ? "clear" : same(p, r) && same("R2P.17", "JET.17") ? "hit" : "unknown";
    const cam = {}; const cable = (a, b) => D.wires.some(w => w.job === "usb" && has(w, st.board) && !st.cut.has(w.id) && w.a === a && w.b === b);
    const uplink = cable("HUB.UP", "JET.USBC");
    for (const c of ["CAM1", "CAM2", "CAM3", "CAM4"]) cam[c] = on.jet && (st.board === "nx" ? cable(c + ".USB", "JET.A" + c[3]) : on.hub && uplink && cable(c + ".USB", "HUB.P" + c[3]));
    const fan = on.jet && volts("FAN.5V") === 5 && gnd("FAN.GND");
    const imu = on.jet && volts("IMU.VIN") === 3.3 && gnd("IMU.GND") && same("IMU.SDA", "JET.3") && same("IMU.SCL", "JET.5");
    const out = { board: st.board, k1: k1 || st.fault.has("K1"), k2: k2 || st.fault.has("K2"), on, mot, srv, bump, cam, fan, imu, s3low, serial, bus, uplink, popped, blown, nofuse, volts, same, live, gnd };
    out.wire = w => wireState(w, st, out); out.thin = () => thin(st, out);
    return out;
  }
  function wireState(w, st, r) {
    if (st.cut.has(w.id)) return { s: "cut", t: "Cut" };
    if (w.job === "gnd") return r.gnd(w.a) || r.gnd(w.b) ? { s: "on", t: "Ground, 0 V, doing its job" } : { s: "off", t: "Not joined to the battery any more" };
    if (w.job === "mot") {
      if (r.live(w.a)) return { s: "on", t: "12.8 V" };
      for (const [m, a, b, rb, c, nc] of [["MOTL", "RC1.M1A", "RC1.M1B", "RB1", "KS2.11", "KS2.3"], ["MOTR", "RC1.M2A", "RC1.M2B", "RB2", "KS2.12", "KS2.4"]]) {
        const x = r.mot[m], mine = [m + ".M+", m + ".M-", c, nc, rb + ".1", rb + ".2"];
        if (!mine.includes(w.a) && !mine.includes(w.b)) continue;
        if (x.state === "drive") return r.same(w.a, a) || r.same(w.a, b) ? { s: "on", t: "Driven by the controller" } : { s: "off", t: "Resting, the brake is not in use" };
        if (x.state === "brake") return { s: "brake", t: "Braking: the motor is joined to its resistor" };
        if (x.state === "hold" && (w.b === m + ".M+" || w.b === m + ".M-")) return { s: "brake", t: "Held by the controller" };
        return { s: "off", t: "Nothing flowing" };
      }
      return { s: "off", t: "No power" };
    }
    if (w.job === "usb") {
      const ok = w.a === "HUB.UP" ? r.on.hub && r.on.jet : r.cam[w.a.slice(0, 4)];
      return ok ? { s: "on", t: "Working" } : { s: "off", t: "Not working" };
    }
    if (w.job === "sig") {
      if (w.a === "RC1.S3" || w.b === "RC1.S3" || w.b === "RC1.S3-" || w.a === "RC1.S3-") return !r.on.rc ? { s: "off", t: "Controller is off" } : r.s3low ? { s: "brake", t: "Pulled to 0 V: this tells the controller to stop" } : { s: "on", t: "Sitting at 5 V: no stop asked for" };
      const ok = (w.needs || []).every(k => k === "pca" ? r.volts("PCA.VCC") === 3.3 : k === "sb" ? r.volts("SB.5V") === 5 : r.on[k]);
      return ok ? { s: "on", t: "Working" } : { s: "off", t: "Not working" };
    }
    const v = Math.max(r.volts(w.a), r.volts(w.b));
    return v ? { s: "on", t: v + " V" } : { s: "off", t: "0 V" };
  }
  /* If a ground comes loose, current finds another way home. This finds the fattest path left and says when it is too thin. */
  function thin(st, r) {
    const E = []; const add = (a, b, c, w) => { E.push([id(a), id(b), c, w]); };
    for (const w of D.wires) if (has(w, st.board) && !st.cut.has(w.id)) { if (w.job === "usb") { if (w.a === "HUB.UP") add("HUB.V-", "JET.DC-", 2, w); } else add(w.a, w.b, CAP[w.awg] || 2, w); }
    for (const l of D.links) if (has({ only: l[2] }, st.board)) add(l[0], l[1], 999, null);
    const adj = new Map(); for (const e of E) for (const [p, q] of [[e[0], e[1]], [e[1], e[0]]]) { if (!adj.has(p)) adj.set(p, []); adj.get(p).push([q, e[2], e[3]]); }
    const res = [];
    for (const [name, node, amps, isOn] of [["motor controller", "RC1.B-", 15, r.on.rcMain], ["Jetson", "JET.DC-", 5, r.on.jet], ["servo supply", "BEC.IN-", 10, r.on.bec], ["USB hub", "HUB.V-", 5, r.on.hub]]) {
      if (!isOn) continue;
      const best = new Map([[id(node), 1e9]]), from = new Map(), q = [id(node)], done = new Set();
      while (q.length) { q.sort((a, b) => best.get(a) - best.get(b)); const u = q.pop(); if (done.has(u)) continue; done.add(u);
        for (const [v, c, w] of adj.get(u) || []) { const b = Math.min(best.get(u), c); if (b > (best.get(v) || 0)) { best.set(v, b); from.set(v, [u, w]); q.push(v); } } }
      const b = best.get(id("BAT.-")) || 0; if (b && b < amps) { const ws = []; let u = id("BAT.-"); while (from.has(u)) { const [p, w] = from.get(u); if (w && (CAP[w.awg] || 2) < amps) ws.push(w.id); u = p; } res.push({ name, amps, cap: b, wires: ws }); }
    }
    return res;
  }
  /* Press the stop button, then break one thing at a time. */
  function singleFaults(board) {
    const out = []; const go = (label, kind, f) => { const st = fresh(); st.board = board; st.stop = true; f(st); const r = solve(st); out.push({ label, kind, drive: r.mot.MOTL.canDrive || r.mot.MOTR.canDrive, servo: r.on.bec, brake: r.mot.MOTL.res && r.mot.MOTR.res, popped: r.popped, nofuse: r.nofuse }); };
    go("nothing else wrong", "none", () => {});
    for (const w of D.wires) if (has(w, board)) go("wire " + w.n + " broken", "cut", s => s.cut.add(w.id));
    for (const f of D.fuses) if (has(f, board)) go("fuse " + f.id + " blown", "fuse", s => s.blown.add(f.id));
    for (const [k, t] of Object.entries(D.faults)) go(t, "stuck", s => s.fault.add(k));
    const pos = D.wires.filter(w => has(w, board) && ["bat", "stop", "log", "mot"].includes(w.job));
    const seen = new Set(), base = solve({ ...fresh(), board });
    for (const w of pos) for (const n of [w.a, w.b]) { if (seen.has(n)) continue; seen.add(n); go(n + " touches ground", "short", s => s.join.push([n, "BAT.-"])); }
    for (const n of ["K1.86", "KS2.13", "S1.A2", "S1.B2", "RC1.S3", "KS2.10"]) go(n + " touches 12 V", "short", s => s.join.push([n, "TB1.b1"]));
    return out;
  }
  /* Touch every battery-voltage wire to ground with everything on: which fuse opens? */
  function shorts(board) {
    const base = { ...fresh(), board }, r0 = solve(base), out = [];
    for (const w of D.wires) if (has(w, board) && ["bat", "stop", "mot"].includes(w.job)) for (const n of [w.a, w.b]) if (r0.live(n)) {
      const s = { ...fresh(), board }; s.join.push([n, "BAT.-"]); const r = solve(s); out.push({ wire: w.id, n: w.n, node: n, fuse: r.popped[0] || null, nofuse: r.nofuse });
    }
    return out;
  }
  return { fresh, solve, singleFaults, shorts, has };
}
if (typeof module !== "undefined") module.exports = { makeEngine, CAP };
