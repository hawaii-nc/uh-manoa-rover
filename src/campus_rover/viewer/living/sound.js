// What the campus sounds like, all of it made here with WebAudio: nothing is recorded or
// downloaded. Silent until somebody presses "Sound", and whenever the clock is held.
import { WIND_MS, WIND_TO } from './wind.js';

// Levels, ranges and rates below are assumptions, set by the numbers and not yet by ear.
export const MASTER = 0.6;
export const CEILING = 0.45;             // nothing comes out above this (-7 dB of full scale)
export const VOICES = 24;                 // at most, counting the ones that never stop
const CAR_VOICES = 4, TALK_VOICES = 3;
const HELD = 1 + CAR_VOICES + 1 + TALK_VOICES;    // wind, cars, a bus, groups talking
const STEPS_M = 12, TALK_M = 16, CAR_M = 70, BIRD_M = 45, TREES_M = 18;
const STEP_M = 0.72;                      // the viewer's own step
const AHEAD_S = 0.03;                     // one-shots are set just ahead of the clock
const SOUND_MS = 343;                     // for the Doppler shift

// ---------------------------------------------------------------- pure helpers
const fract = (v) => v - Math.floor(v);
const hash = (x, y) => fract(Math.sin(x * 12.9898 + y * 78.233) * 43758.5453);
function noise(x, y) {
  const i = Math.floor(x), j = Math.floor(y);
  let fx = x - i, fy = y - j; fx *= fx * (3 - 2 * fx); fy *= fy * (3 - 2 * fy);
  const a = hash(i, j) + (hash(i + 1, j) - hash(i, j)) * fx;
  const b = hash(i, j + 1) + (hash(i + 1, j + 1) - hash(i, j + 1)) * fx;
  return a + (b - a) * fy;
}
// `windGust` of wind.js, the same field worked out here, so a gust is heard where it is seen.
// (The graphics card rounds differently: close, not to the last digit.)
export function gust(x, z, t) {
  const px = x - WIND_TO[0] * WIND_MS * t, pz = z - WIND_TO[1] * WIND_MS * t;
  const v = noise(px / 35, pz / 35) * 0.7 + noise(px / 11, pz / 11) * 0.3;
  const s = Math.min(1, Math.max(0, (v - 0.25) / 0.5));
  return s * s * (3 - 2 * s);
}
// Louder in a gust, among trees (`trees` 0..1) and high above the ground.
export function windLevel(g, trees, up) {
  const high = Math.min(1, Math.max(0, up - 2) / 50);
  return { leaves: (0.04 + 0.3 * trees) * (0.35 + 0.65 * g), air: 0.05 * (0.4 + g) + 0.22 * high };
}
export const fade = (d, ref, far) => (d >= far ? 0 : (ref / (ref + d)) * (1 - d / far));
export function pan(dx, dz, right) {
  const d = Math.hypot(dx, dz);
  return d < 0.01 ? 0 : Math.max(-1, Math.min(1, (dx * right[0] + dz * right[1]) / Math.max(d, 1.5)));
}
// `away` m/s: how fast the distance grows.
export const doppler = (away) => SOUND_MS / (SOUND_MS + Math.max(-40, Math.min(40, away)));
// A walker's clip is two steps: a foot lands each time `cycle` passes a half. More than one at
// once is a jump (round the loop, back into sight), not a step.
export function landed(was, cycle) {
  return was !== undefined && Math.floor(cycle * 2) - Math.floor(was * 2) === 1;
}
// Where a bird of animals.js is while it stays at a stop (flights between stops are left out).
export function birdAt(a, t) {
  if (!a.stops) return a.at || null;
  const n = a.stops.length;
  const i = n < 2 ? 0 : Math.floor((t + a.phase) / a.period);
  return a.stops[((i % n) + n) % n];
}
// A vehicle of roadmotion.py at `t`, by the clock alone (traffic.js may hold it up to wait).
export function carAt(v, t) {
  const phase = (((t + v.at) % v.loop) + v.loop) % v.loop, n = v.t.length;
  if (phase > v.t[n - 1]) return null;
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (v.t[mid] <= phase) lo = mid; else hi = mid; }
  const span = v.t[hi] - v.t[lo] || 1, f = Math.min(1, Math.max(0, (phase - v.t[lo]) / span));
  const a = v.pts[lo], b = v.pts[hi];
  return { who: v, model: v.model, x: a[0] + (b[0] - a[0]) * f, y: a[1] + (b[1] - a[1]) * f,
    z: a[2] + (b[2] - a[2]) * f, speed: Math.hypot(b[0] - a[0], b[2] - a[2]) / span };
}
// People standing and talking, one place to each knot of them.
export function talkGroups(people) {
  const groups = new Map();
  for (const p of people || []) {
    if (p.act !== 'talk' && p.act !== 'listen') continue;
    const x = p.pts[0] / 100, y = p.pts[1] / 100, z = p.pts[2] / 100;
    const key = p.group ?? `${Math.round(x / 2.5)},${Math.round(z / 2.5)}`;
    const g = groups.get(key) || { x: 0, y: 0, z: 0, n: 0, seed: p.seed };
    g.x += x; g.y += y; g.z += z; g.n++;
    groups.set(key, g);
  }
  return [...groups.values()].map((g) => ({ x: g.x / g.n, y: g.y / g.n + 1.55, z: g.z / g.n, n: g.n, seed: g.seed }));
}

// ---------------------------------------------------------------- the birds
// What was read (search summaries; the pages themselves could not all be opened from here):
//  zebra dove: "a series of soft, staccato cooing notes" (en.wikipedia.org/wiki/Zebra_dove);
//    coos about 1-1.5 kHz (peerj.com/articles/3761), 0.7-1.4 kHz (nature.com/articles/srep32519).
//  common myna: "croaks, squawks, chirps, clicks, whistles and 'growls'"
//    (en.wikipedia.org/wiki/Common_myna); 1-8 kHz (peerj.com/articles/3761).
//  red-vented bulbul: the call is written "ginger beer", also sharp single "pick" notes
//    (en.wikipedia.org/wiki/Red-vented_bulbul); phrases mostly 1.5-4.5 kHz, calls 1.0-6.4 kHz
//    (Kumar 2004, pubmed.ncbi.nlm.nih.gov/15258649).
//  rooster: three or four syllables, the last drawn out, a strong formant near 1.2 kHz
//    (doi.org/10.1098/rstb.2024.0199); 0.9-2.7 kHz by breed
//    (talenta.usu.ac.id/jpi/article/download/2751/2097).
// No source read gave note lengths or gaps: those, and how often each calls, are assumed.
export const BANDS = { zebra_dove: [700, 1500], myna: [1000, 8000], bulbul: [1000, 4500], rooster: [600, 2750] };
// every: seconds between chances to call; odds: how often one is taken.
export const CALLS = { zebra_dove: { every: 6, odds: 0.7, gain: 0.22 }, myna: { every: 4, odds: 0.6, gain: 0.3 },
  bulbul: { every: 9, odds: 0.6, gain: 0.25 }, rooster: { every: 40, odds: 0.5, gain: 0.45 } };
// One call as notes: at, dur (s), f0 to f1 (Hz), amp. `r` gives numbers in 0..1.
export function callNotes(sp, r) {
  const notes = [];
  let at = 0;
  const note = (dur, f0, f1, amp, gap) => { notes.push({ at, dur, f0, f1, amp }); at += dur + gap; };
  if (sp === 'zebra_dove') {                      // a quick run of short coos
    const f = 900 + 200 * r(), n = 6 + Math.floor(5 * r());
    note(0.14, f * 0.9, f, 0.6, 0.1);
    for (let i = 0; i < n; i++) note(0.06 + 0.03 * r(), f * 1.08, f * 0.96, 0.8 + 0.2 * r(), 0.05 + 0.03 * r());
  } else if (sp === 'myna') {                     // a phrase said two or three times, then another
    for (let part = 0; part < 2 + Math.floor(2 * r()); part++) {
      const f = 1400 + 1500 * r(), g = f * (0.75 + 0.75 * r()), dur = 0.06 + 0.12 * r();
      for (let i = 0; i < 2 + Math.floor(2 * r()); i++) note(dur, f, g, 1, 0.05);
      at += 0.12;
    }
  } else if (sp === 'bulbul') {
    if (r() < 0.3) {                              // "pick ... pick"
      const f = 2600 + 500 * r();
      note(0.05, f, f * 0.85, 1, 0.45);
      note(0.05, f, f * 0.85, 0.9, 0);
    } else {                                      // "gin-ger beer"
      const f = 1900 + 300 * r();
      note(0.09, f, f * 1.3, 0.8, 0.04);
      note(0.08, f * 1.4, f * 1.2, 0.9, 0.05);
      note(0.2, f * 1.55, f * 1.1, 1, 0);
    }
  } else if (sp === 'rooster') {                  // cock-a-doodle-doo
    const f = 720 + 120 * r();
    note(0.18, f * 0.85, f, 0.7, 0.07);
    note(0.14, f, f * 1.1, 0.8, 0.05);
    note(0.22, f * 1.2, f * 1.25, 1, 0.04);
    note(0.85, f * 1.3, f * 0.95, 1, 0);
  }
  return notes;
}
// Overtones: a coo is nearly pure, a myna harsh, a rooster harsher.
const TIMBRE = { zebra_dove: [1, 0.12], myna: [1, 0.6, 0.35, 0.2], bulbul: [1, 0.2], rooster: [0.7, 1, 0.5, 0.2] };

// ---------------------------------------------------------------- the graph
function noiseBuffer(ac, seconds) {
  const b = ac.createBuffer(1, Math.round(ac.sampleRate * seconds), ac.sampleRate), d = b.getChannelData(0);
  let s = 22222;
  for (let i = 0; i < d.length; i++) { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; d[i] = s / 2147483648 - 1; }
  return b;
}

// Everything that sounds, on any audio context (an offline one, for checking). `ctx` as the
// page gives it; `only`, a set of 'wind' | 'steps' | 'talk' | 'cars' | 'birds', for checking.
export function makeSound(ac, ctx, only) {
  const want = (k) => !only || only.has(k);
  const L = (ctx.D && ctx.D.living) || {};
  const master = ac.createGain();
  master.gain.value = 0;
  // a soft knee that cannot be passed, however many cars are alongside
  const curve = Float32Array.from({ length: 2049 }, (_, i) => {
    const v = i / 1024 - 1, a = Math.abs(v), knee = 0.25, room = CEILING - knee;
    return Math.sign(v) * (a < knee ? a : knee + room * Math.tanh((a - knee) / room));
  });
  const guard = ac.createWaveShaper();
  guard.curve = curve;
  master.connect(guard);
  guard.connect(ac.destination);
  const hiss = noiseBuffer(ac, 4);
  const node = (make, props = {}) => {
    const n = ac[make]();
    for (const [k, v] of Object.entries(props)) { if (n[k] && n[k].value !== undefined) n[k].value = v; else n[k] = v; }
    return n;
  };
  const chain = (...nodes) => { for (let i = 0; i + 1 < nodes.length; i++) nodes[i].connect(nodes[i + 1]); return nodes[0]; };
  const source = (offset) => { const s = node('createBufferSource', { buffer: hiss, loop: true }); s.start(0, offset % 4); return s; };
  const filter = (type, frequency, Q = 0.7) => node('createBiquadFilter', { type, frequency, Q });
  const gain = (v = 0) => node('createGain', { gain: v });
  // The panner is missing on some old browsers: everything then comes from the middle.
  const panner = () => (ac.createStereoPanner ? node('createStereoPanner') : gain(1));
  const to = (param, v, now, tau = 0.08) => { if (param) param.setTargetAtTime(v, now, tau); };

  // ---- wind: leaves (high, broad) and air past the ears (low)
  const leaves = gain(), air = gain();
  chain(source(0), filter('highpass', 1800), filter('lowpass', 6500), leaves, master);
  chain(source(1.7), filter('lowpass', 380), air, master);

  // ---- cars and the bus: tyres are filtered noise, an engine a low buzz
  const vehicle = (offset) => {
    const v = { tyre: filter('lowpass', 900), tyreGain: gain(), engine: node('createOscillator', { type: 'sawtooth', frequency: 60 }),
      engineGain: gain(), out: panner(), who: null };
    chain(source(offset), v.tyre, v.tyreGain, v.out, master);
    chain(v.engine, filter('highpass', 45), filter('lowpass', 420), v.engineGain, v.out);
    v.engine.start(0);
    return v;
  };
  const cars = Array.from({ length: CAR_VOICES }, (_, i) => vehicle(0.3 + i * 0.77));
  const bus = vehicle(3.1);

  // ---- talk: noise through two formants, opened syllable by syllable; no words
  const groups = talkGroups(L.people);
  const talk = Array.from({ length: TALK_VOICES }, (_, i) => {
    const v = { f1: filter('bandpass', 500, 6), f2: filter('bandpass', 1500, 9), level: gain(), far: gain(), out: panner(), next: 0, k: 0, who: null };
    const s = source(0.9 * i);
    chain(s, v.f1, v.level, v.far, v.out, master);
    chain(s, v.f2, gain(0.6), v.level);
    return v;
  });

  // ---- one-shots, within the voice budget
  let ends = [];
  const room = (now) => { ends = ends.filter((e) => e > now); return ends.length < VOICES - HELD; };
  const out = (level, p) => { const g = gain(level), pn = panner(); if (pn.pan) pn.pan.value = p; chain(g, pn, master); return g; };
  const ran = { steps: [], calls: [] };            // what was played, for the checks

  function step(when, level, p, soft, seed) {
    if (!room(when) || level < 0.002) return;
    const s = node('createBufferSource', { buffer: hiss }), env = gain();
    const tone = filter('bandpass', (soft ? 2600 : 850) * (0.85 + 0.3 * hash(seed, 2)), soft ? 0.6 : 1.1);
    chain(s, tone, env, out(level, p));
    env.gain.setValueAtTime(0, when);
    env.gain.linearRampToValueAtTime(soft ? 0.5 : 1.4, when + 0.006);
    env.gain.setTargetAtTime(0, when + 0.008, soft ? 0.035 : 0.018);
    s.start(when, hash(seed, 1) * 3.5, 0.2);
    ends.push(when + 0.2);
    ran.steps.push(when);
  }

  const waves = {};
  function call(sp, when, level, p, seed) {
    if (!room(when) || level < 0.002) return;
    let k = 0;
    const notes = callNotes(sp, () => hash(seed, ++k));
    waves[sp] ||= ac.createPeriodicWave(new Float32Array(TIMBRE[sp].length + 1),
      Float32Array.from([0, ...TIMBRE[sp]]));
    const o = node('createOscillator'), env = gain();
    o.setPeriodicWave(waves[sp]);
    env.gain.value = 0;
    if (sp === 'rooster') chain(o, filter('peaking', 1200, 2), env, out(level, p));
    else chain(o, env, out(level, p));
    for (const n of notes) {
      const a = when + n.at, b = a + n.dur;
      o.frequency.setValueAtTime(n.f0, a);
      o.frequency.exponentialRampToValueAtTime(n.f1, b);
      env.gain.setValueAtTime(0, a);
      env.gain.linearRampToValueAtTime(n.amp, a + Math.min(0.015, n.dur / 3));
      env.gain.setValueAtTime(n.amp, b - Math.min(0.03, n.dur / 3));
      env.gain.linearRampToValueAtTime(0, b);
    }
    const last = notes[notes.length - 1], stop = when + last.at + last.dur + 0.02;
    o.start(when); o.stop(stop);
    ends.push(stop);
    ran.calls.push({ sp, when, notes });
  }

  // ---- trees, from the world as drawn: a count in every 8 m square
  let trees = null, treeList = [];
  function findTrees() {
    trees = new Map();
    const seen = new Set();
    if (!ctx.world) return;
    ctx.world.updateMatrixWorld(true);
    ctx.world.traverse((o) => {
      if (!o.isMesh || o.userData.cls !== 'tree') return;
      const m = o.matrixWorld.elements, a = o.isInstancedMesh ? o.instanceMatrix.array : null;
      for (let i = 0; i < (a ? o.count : 1); i++) {
        const [x, y, z] = a ? [a[i * 16 + 12], a[i * 16 + 13], a[i * 16 + 14]] : [0, 0, 0];
        const wx = m[0] * x + m[4] * y + m[8] * z + m[12], wz = m[2] * x + m[6] * y + m[10] * z + m[14];
        const wy = m[1] * x + m[5] * y + m[9] * z + m[13], key = `${Math.round(wx)},${Math.round(wz)}`;
        if (seen.has(key) || (!a && wx === 0 && wz === 0)) continue;
        seen.add(key);
        const cell = `${Math.floor(wx / 8)},${Math.floor(wz / 8)}`;
        if (!trees.has(cell)) trees.set(cell, []);
        trees.get(cell).push([wx, wy + 4, wz]);
      }
    });
  }
  function treesNear(x, z, reach) {
    const got = [], i = Math.floor(x / 8), j = Math.floor(z / 8), n = Math.ceil(reach / 8);
    for (let a = i - n; a <= i + n; a++) for (let b = j - n; b <= j + n; b++) {
      for (const p of trees.get(`${a},${b}`) || []) if (Math.hypot(p[0] - x, p[2] - z) < reach) got.push(p);
    }
    return got;
  }

  // ---- the frame
  const gaits = new Map(), ranges = new Map(), slots = {};
  let slow = -1, near = { talk: [], cars: [], birds: {} }, mine = null, wasT = null, foot = 0;
  const birds = (L.animals || []).filter((a) => CALLS[a.sp]);

  // What is near, looked for a few times a second.
  function look(t, eye) {
    if (!trees) findTrees();
    treeList = treesNear(eye.x, eye.z, TREES_M);
    const d = (p) => Math.hypot(p.x - eye.x, p.y - eye.y, p.z - eye.z);
    near.talk = groups.filter((g) => d(g) < TALK_M).sort((a, b) => d(a) - d(b)).slice(0, TALK_VOICES);
    const g = ctx.groundAt && ctx.groundAt(eye.x, eye.z, eye.y);
    near.up = g ? eye.y - g.y : eye.y;
  }

  function vehicles(t, eye) {
    if (ctx.cars) return ctx.cars();                        // as traffic.js draws them, if it says
    const got = [];
    for (const v of L.vehicles || []) { const c = carAt(v, t); if (c) got.push(c); }
    return got;
  }

  // One voice on one car (or the bus) this frame.
  function drive(v, c, eye, right, dt, now, big) {
    if (!c) { v.who = null; to(v.tyreGain.gain, 0, now, 0.15); to(v.engineGain.gain, 0, now, 0.15); return; }
    const dx = c.x - eye.x, dz = c.z - eye.z, d = Math.hypot(dx, c.y + 0.6 - eye.y, dz);
    const away = v.who === c.who && dt > 0 ? (d - v.d) / dt : 0;
    v.away = v.who === c.who ? v.away + (away - v.away) * Math.min(1, dt * 4) : 0;
    v.who = c.who; v.d = d;
    const shift = doppler(v.away), loud = fade(d, big ? 8 : 6, CAR_M), roll = Math.min(1, c.speed / 12);
    to(v.tyre.frequency, (500 + 1100 * roll) * shift, now);
    to(v.tyreGain.gain, loud * (roll + (big ? 0.35 : 0)), now);      // a bus rumbles standing
    to(v.engine.frequency, (big ? 34 + 2.2 * c.speed : 55 + 4 * c.speed) * shift, now);
    to(v.engineGain.gain, loud * (big ? 0.7 : 0.25) * (0.7 + 0.3 * roll), now);
    to(v.out.pan, pan(dx, dz, right), now);
  }

  function frame(t, dt, eye, now) {
    const shown = !ctx.scene || ctx.scene.visible !== false;       // "People & cars" off: none heard
    if (!(dt > 0)) { master.gain.cancelScheduledValues(now); to(master.gain, 0, now, 0.02); wasT = null; return; }
    to(master.gain, MASTER, now, 0.1);
    if (wasT === null || Math.abs(t - wasT) > 1) { gaits.clear(); ranges.clear(); for (const k in slots) delete slots[k]; slow = -1; mine = null; }
    wasT = t;
    if (slow < 0 || Math.abs(t - slow) > 0.25) { look(t, eye); slow = t; }
    const e = ctx.camera && ctx.camera.matrixWorld.elements;
    const len = e ? Math.hypot(e[0], e[2]) || 1 : 1;
    const right = e ? [e[0] / len, e[2] / len] : [1, 0];
    const where = (p, ref, far) => {
      const dx = p[0] - eye.x, dz = p[2] - eye.z;
      return [fade(Math.hypot(dx, p[1] - eye.y, dz), ref, far), pan(dx, dz, right)];
    };
    const soon = now + AHEAD_S;

    if (want('wind')) {
      const w = windLevel(gust(eye.x, eye.z, t), Math.min(1, treeList.length / 8), near.up || 0);
      to(leaves.gain, w.leaves, now, 0.3);
      to(air.gain, w.air * 1.6, now, 0.3);
    }

    if (want('steps')) {
      // the viewer's own, on foot: a person's eye is 1.7 m up, the rover's camera 0.7 m
      const me = ctx.rover && ctx.rover();
      if (me && me.on && eye.y - me.y > 1.2) {
        const moved = mine ? Math.hypot(me.x - mine[0], me.z - mine[1]) : 0;
        mine = [me.x, me.z];
        if (moved > 0 && moved < 1) foot += moved;
        if (foot >= STEP_M) {
          foot %= STEP_M;
          const g = ctx.groundAt && ctx.groundAt(me.x, me.z, me.y + 0.5);
          step(soon, 0.3, 0, !!g && /grass|dirt|turf/.test(g.cls), t);
        }
      } else mine = null;
      // and everybody walking close by, as their feet land (crowd.js says where in the stride)
      for (const w of (shown && ctx.steppers && ctx.steppers()) || []) {
        if (landed(gaits.get(w.id), w.cycle)) {
          const [loud, p] = where([w.x, w.y, w.z], 2, STEPS_M);
          step(soon, 0.3 * loud, p, false, w.id + Math.floor(w.cycle * 2));
        }
        gaits.set(w.id, w.cycle);
      }
    }

    if (want('talk')) {
      // a voice stays with its group while that group is among the nearest
      const list = shown && (!ctx.crowd || ctx.crowd.on) ? near.talk : [];
      for (const v of talk) if (v.who && !list.includes(v.who)) v.who = null;
      for (const g of list) if (!talk.some((v) => v.who === g)) { const v = talk.find((u) => !u.who); if (v) v.who = g; }
      for (const v of talk) {
        const g = v.who;
        if (!g) { to(v.level.gain, 0, now); continue; }
        const [loud, p] = where([g.x, g.y, g.z], 2.5, TALK_M);
        to(v.far.gain, loud * Math.min(1.6, 0.7 + g.n * 0.2), now);
        to(v.out.pan, p, now);
        if (v.next < now) v.next = soon;
        while (v.next < now + 0.15) {                        // the next syllable
          const k = ++v.k, r = (n) => hash(g.seed + k, n);
          const pause = r(1) < 0.12, dur = 0.09 + 0.14 * r(2), low = 0.8 + 0.5 * hash(g.seed + Math.floor(k / 14), 3);
          v.f1.frequency.setValueAtTime((320 + 480 * r(4)) * low, v.next);
          v.f2.frequency.setValueAtTime((900 + 1300 * r(5)) * low, v.next);
          v.level.gain.setTargetAtTime(pause ? 0 : 0.5 + 0.7 * r(6), v.next, 0.02);
          v.level.gain.setTargetAtTime(0.02, v.next + dur * 0.6, 0.03);
          v.next += pause ? 0.3 + 0.9 * r(7) : dur;
        }
      }
    }

    if (want('cars')) {
      const all = shown ? vehicles(t, eye) : [];
      let stop = null, best = CAR_M;
      const close = [];
      for (const c of all) {
        const d = Math.hypot(c.x - eye.x, c.y - eye.y, c.z - eye.z);
        if (d >= CAR_M) continue;
        // the bus standing at its stop gets the voice with the deeper engine
        if (c.model === 'bus' || c.model === 'shuttle') { if (d < best) { best = d; stop = c; } } else close.push([d, c]);
      }
      close.sort((a, b) => a[0] - b[0]);
      const list = close.slice(0, CAR_VOICES).map((q) => q[1]);
      const free = list.filter((c) => !cars.some((v) => v.who === c.who));
      for (const v of cars) drive(v, list.find((c) => c.who === v.who) || free.shift(), eye, right, dt, now, false);
      drive(bus, stop, eye, right, dt, now, true);
    }

    if (want('birds') && shown) {
      for (const [sp, c] of Object.entries(CALLS)) {
        const k = Math.floor(t / c.every + hash(sp.length, 5));
        if (slots[sp] === undefined) { slots[sp] = k; continue; }
        if (k === slots[sp]) continue;
        slots[sp] = k;
        const salt = k * 7.13 + sp.length;
        if (hash(salt, 1) >= c.odds) continue;
        let at = null;
        if (birds.length) {
          const mineSp = birds.filter((a) => a.sp === sp).map((a) => birdAt(a, t))
            .filter((p) => Math.hypot(p[0] - eye.x, p[2] - eye.z) < (sp === 'rooster' ? 2 : 1) * BIRD_M);
          if (mineSp.length) at = mineSp[Math.floor(hash(salt, 2) * mineSp.length)];
        } else if (treeList.length) at = treeList[Math.floor(hash(salt, 2) * treeList.length)];
        if (!at) continue;
        const [loud, p] = where(at, sp === 'rooster' ? 14 : 8, 2.2 * BIRD_M);
        call(sp, soon + hash(salt, 3) * 0.4, c.gain * loud * 2, p, salt);
      }
    }
  }

  return { frame, call, step, master, ran, voices: (now) => HELD + ends.filter((e) => e > now).length };
}

// ---------------------------------------------------------------- the page
const KEY = 'campus-sound';                 // this visit only (sessionStorage)

export async function start(ctx) {
  const Audio = globalThis.AudioContext || globalThis.webkitAudioContext;
  const button = globalThis.document && document.getElementById('sound');
  if (!Audio || !button || ctx.q.has('t')) return null;
  let on = false, ac = null, sound = null;
  const wake = () => { if (on && ac && !document.hidden) ac.resume(); };
  const set = (yes) => {
    on = yes;
    button.setAttribute('aria-pressed', on);
    try { sessionStorage.setItem(KEY, on ? '1' : '0'); } catch { /* private window: not kept */ }
    if (on && !ac) {
      try { ac = new Audio(); sound = makeSound(ac, ctx); } catch (e) { console.warn(`sound: ${e.message}`); on = false; button.hidden = true; return; }
    }
    if (ac) { if (on) wake(); else ac.suspend(); }
  };
  button.hidden = false;
  button.addEventListener('click', () => set(!on));
  document.addEventListener('visibilitychange', () => { if (ac) { if (document.hidden) ac.suspend(); else wake(); } });
  let kept = null;
  try { kept = sessionStorage.getItem(KEY); } catch { /* as above */ }
  if (kept === '1') {
    set(true);
    // a reloaded page may not make a noise until it has been touched
    for (const type of ['pointerdown', 'keydown']) addEventListener(type, wake, { once: true });
  }
  return { update(t, dt, eye) { if (on && ac && ac.state === 'running') sound.frame(t, dt, eye, ac.currentTime); } };
}
