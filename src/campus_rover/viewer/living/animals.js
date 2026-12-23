// Birds, chickens and cats (`wildlife.py` says who they are and where). Everything follows from the
// clock; the one thing remembered is how far a bird has got from the rover, and `dt` 0 forgets it.
// How they move (paces, wingbeats, how often they peck) is assumed.
const SEE_M = 80, SKY_M = 260;           // past these a bird is a fraction of a pixel
const SCARE_M = 3.0, FLUSH_M = 1.8;      // hurry away, or take off
const HURRY = 1.8, FLEE_MAX = 6.0;       // m/s, m
const PACE = { myna: 0.45, zebra_dove: 0.22, spotted_dove: 0.22, bulbul: 0.3, cardinal: 0.3,
  kolea: 1.1, hen: 0.25, rooster: 0.25 };
const BEAT = { chicken: 4.0 };           // s between decisions: a chicken is slower than a dove

const hash = (a, b, c = 0) => {
  let h = Math.imul(a ^ Math.imul(b + 1, 0x27d4eb2d) ^ Math.imul(c + 7, 0x165667b1), 0x2c1b3c6d);
  h = Math.imul(h ^ (h >>> 15), 0x297a2d39);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
};
const smooth = (s) => s * s * (3 - 2 * s);
const turn = (a, b, s) => a + Math.atan2(Math.sin(b - a), Math.cos(b - a)) * s;
const headingOf = (dx, dz) => Math.atan2(-dz, dx);       // 0 = +x, turning left

export async function start(ctx) {
  const list = ctx.D.living && ctx.D.living.animals, kit = ctx.D.living && ctx.D.living.animal_models;
  if (!list || !list.length || !kit) return null;
  const { THREE } = ctx;
  const root = await ctx.loadFile(kit.file);
  root.updateMatrixWorld(true);
  const count = {};
  for (const a of list) count[a.sp] = (count[a.sp] || 0) + 1;
  const group = new THREE.Group(), parts = {};
  root.traverse((o) => {
    if (!o.isMesh) return;
    let named = o;
    while (named && !(named.name || '').includes('|')) named = named.parent;
    if (!named) return;
    const [, cls, name] = named.name.split('|');
    const m = /^(.+)-(body|head|legs|wing_l|wing_r|tail)/.exec(name);
    if (!m || !count[m[1]]) return;
    const geo = o.geometry.clone().applyMatrix4(o.matrixWorld);
    const mesh = new THREE.InstancedMesh(geo, o.material, count[m[1]]);
    mesh.name = `agents/animals|${cls}|${name}`; mesh.frustumCulled = false; mesh.count = 0;
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    (parts[m[1]] ||= {})[m[2]] = mesh;
    group.add(mesh);
  });
  ctx.scene.add(ctx.adopt(group));
  const flee = list.map(() => ({ x: 0, z: 0, up: 0 }));

  // the ground as drawn, not as the lidar has it; only worth asking for near the eye
  let eyeAt = null;
  function stand(s) {
    if (!s.perched && Math.hypot(s.x - eyeAt.x, s.z - eyeAt.z) < SEE_M) {
      const g = ctx.groundAt(s.x, s.z, s.y + 0.6);
      if (g && s.y - g.y < 0.6) s.y = g.y;
    }
    return s;
  }
  // Where one bird is while it stays at one stop: walking to its next spot, then busy there.
  function onGround(a, stop, t) {
    const [sx, sy, sz, r, perched] = stop;
    const beat = BEAT[kit.species[a.sp].cls] || 2.6;
    const u = t / beat + hash(a.seed, 3) * 7, k = Math.floor(u), f = u - k;
    const spot = (i) => {
      const q = hash(a.seed, i, 1) * 6.2832, d = Math.sqrt(hash(a.seed, i, 2)) * r;
      return [sx + Math.cos(q) * d, sz + Math.sin(q) * d];
    };
    const s = { x: sx, y: sy, z: sz, heading: hash(a.seed, 5) * 6.2832, pitch: 0, nod: 0, look: 0, roll: 0, perched };
    if (!perched) {
      const p = spot(k - 1), q = spot(k), before = spot(k - 2);
      const dx = q[0] - p[0], dz = q[1] - p[1], len = Math.hypot(dx, dz);
      // not every beat is a walk, but the spot reached is where the next one starts
      const go = Math.min(len / ((PACE[a.sp] || 0.3) * beat), 0.85);
      const w = go > 0.02 ? Math.min(f / go, 1) : 1;
      s.x = p[0] + dx * w; s.z = p[1] + dz * w;
      s.heading = turn(headingOf(p[0] - before[0], p[1] - before[1]), headingOf(dx, dz), Math.min(1, f * 8));
      stand(s);
      if (w < 1) {
        const step = t * (PACE[a.sp] || 0.3) / (kit.species[a.sp].length * 0.22) * 6.2832;
        if (/dove|hen|rooster/.test(a.sp)) s.nod = 0.22 * Math.sin(step);      // the head bob
        if (a.sp === 'myna') { s.roll = 0.1 * Math.sin(step / 2); s.pitch = -0.08; }   // the strut
        s.y += Math.abs(Math.sin(step / 2)) * 0.008;
        return s;
      }
    }
    const what = hash(a.seed, k, 4), g = perched ? f : f * beat;
    const act = smooth(Math.min(1, Math.sin(Math.PI * f) * 3));
    if (!perched && what < 0.5) {                        // peck, a few times
      s.pitch = act * (0.45 + 0.4 * Math.max(0, Math.sin(g * 11)));
      s.nod = act * (0.35 + 0.35 * Math.max(0, Math.sin(g * 11)));
    } else if (what < 0.82) {                            // look up and about
      s.look = act * (hash(a.seed, k, 6) - 0.5) * 2.2; s.nod = -0.2 * act;
    } else if (!perched && what < 0.9 && f > 0.7) {      // hop
      s.y += Math.sin(Math.PI * (f - 0.7) / 0.3) * 0.12; s.flap = 0.8 * Math.sin(g * 40);
    }
    return s;
  }

  // A flock stays `period` at a stop; near the end each bird leaves for the next in its own time.
  function bird(a, t) {
    const n = a.stops.length;
    if (n < 2) return onGround(a, a.stops[0], t);
    const u = (t + a.phase) / a.period, i = Math.floor(u);
    const A = a.stops[((i % n) + n) % n], B = a.stops[(((i + 1) % n) + n) % n];
    const end = (i + 1) * a.period - a.phase;
    const dist = Math.hypot(B[0] - A[0], B[1] - A[1], B[2] - A[2]);
    const took = dist / 8 + 1.2, delay = hash(a.seed, i, 9) * 1.2;
    const leave = end - took - delay;
    if (t < leave) return onGround(a, A, t);
    if (t >= end - delay) return onGround(a, B, end);
    const from = onGround(a, A, leave), to = onGround(a, B, end), s = (t - leave) / took;
    const e = smooth(s), arc = Math.min(6, 1 + dist * 0.12);
    const x = from.x + (to.x - from.x) * e, z = from.z + (to.z - from.z) * e;
    const y = from.y + (to.y - from.y) * e + arc * 4 * e * (1 - e);
    const heading = headingOf(to.x - from.x, to.z - from.z);
    const hz = kit.species[a.sp].flap_hz;
    // beating hard on the way up, short glides on the way down
    const beat = s < 0.6 || Math.sin(s * took * 7) > 0 ? 1 : 0.2;
    return { x, y, z, heading: turn(from.heading, heading, Math.min(1, s * 6)), pitch: s < 0.2 ? -0.3 : s > 0.85 ? -0.45 : 0,
      nod: 0, look: 0, roll: 0, fly: 1, flap: beat * Math.sin((t - leave) * hz * 6.2832) };
  }

  function circle(a, t) {
    const q = hash(a.seed, 1) * 6.2832 + a.dir * t * a.speed / a.r;
    const x = a.at[0] + Math.cos(q) * a.r, z = a.at[2] + Math.sin(q) * a.r;
    const beats = Math.max(0, Math.sin(t * 0.9 + a.seed % 7));      // flap, then glide
    return { x, y: a.at[1] + 1.5 * Math.sin(t * 0.23 + a.seed % 11), z,
      heading: headingOf(-Math.sin(q) * a.dir, Math.cos(q) * a.dir), pitch: 0, nod: 0, look: 0,
      roll: 0.3 * a.dir, fly: 1, flap: 0.15 + beats * Math.sin(t * kit.species[a.sp].flap_hz * 6.2832) };
  }

  function cross(a, t) {
    const dx = a.b[0] - a.a[0], dz = a.b[2] - a.a[2], len = Math.hypot(dx, dz);
    const span = len + a.gap, d = (((t * a.speed + hash(a.seed, 2) * span) % span) + span) % span;
    if (d > len) return null;
    const w = d / len;
    return { x: a.a[0] + dx * w, y: a.a[1] + Math.sin(d * 0.02) * 2, z: a.a[2] + dz * w, heading: headingOf(dx, dz),
      pitch: 0, nod: 0, look: 0, roll: 0, fly: 1, flap: 0.1 + 0.8 * Math.sin(t * kit.species[a.sp].flap_hz * 6.2832) };
  }

  function rest(a, t) {
    const k = Math.floor(t / 5 + hash(a.seed, 1) * 3), f = t / 5 + hash(a.seed, 1) * 3 - k;
    const look = (hash(a.seed, k, 2) - 0.5) * 1.8, was = (hash(a.seed, k - 1, 2) - 0.5) * 1.8;
    const flick = hash(a.seed, k, 3) < 0.4 ? Math.sin(Math.PI * f) * Math.sin(f * 30) * 0.3 : 0;
    return { x: a.at[0], y: a.at[1], z: a.at[2], heading: a.yaw, pitch: 0, roll: 0,
      nod: 0, look: was + (look - was) * smooth(Math.min(1, f * 4)), tail: flick };
  }

  const M = new THREE.Matrix4(), body = new THREE.Matrix4(), R = new THREE.Matrix4();
  const E = new THREE.Euler(0, 0, 0, 'YZX'), P = new THREE.Vector3();
  // turn a part about its hinge
  function hinge(base, at, rx, ry, rz) {
    R.makeRotationFromEuler(E.set(rx, ry, rz));
    P.set(at[0], at[1], at[2]).applyMatrix4(R);
    R.setPosition(at[0] - P.x, at[1] - P.y, at[2] - P.z);
    return M.multiplyMatrices(base, R);
  }
  const put = (mesh, m) => { if (mesh) mesh.setMatrixAt(mesh.count++, m); };

  function update(t, dt, eye) {
    const rover = ctx.rover();
    eyeAt = eye;
    for (const sp of Object.values(parts)) for (const mesh of Object.values(sp)) mesh.count = 0;
    list.forEach((a, i) => {
      const p = parts[a.sp];
      if (!p) return;
      const s = a.act === 'forage' ? bird(a, t) : a.act === 'circle' ? circle(a, t)
        : a.act === 'cross' ? cross(a, t) : rest(a, t);
      if (!s) return;
      const away = flee[i];
      if (!dt) { away.x = away.z = away.up = 0; }
      const high = a.act === 'circle' || a.act === 'cross';
      if (Math.hypot(s.x - eye.x, s.y - eye.y, s.z - eye.z) > (high || s.fly ? SKY_M : SEE_M)) return;
      if (dt && a.act === 'forage' && !s.perched) {
        const dx = s.x + away.x - rover.x, dz = s.z + away.z - rover.z, d = Math.hypot(dx, dz);
        const near = rover.on && d < SCARE_M && Math.abs(s.y - rover.y) < 2.5;
        const flies = !/hen|rooster/.test(a.sp);
        if (near) {
          const step = HURRY * dt / (d || 1);
          away.x += dx * step; away.z += dz * step;
          const len = Math.hypot(away.x, away.z);
          if (len > FLEE_MAX) { away.x *= FLEE_MAX / len; away.z *= FLEE_MAX / len; }
          if (flies && d < FLUSH_M) away.up = Math.max(away.up, 0.1);
          s.heading = headingOf(dx, dz); s.pitch = -0.1; s.look = 0; s.nod = 0;
        } else if (!rover.on || d > SCARE_M + 2) {       // and drift back once it has gone
          away.x -= away.x * 0.15 * dt; away.z -= away.z * 0.15 * dt;
        }
        if (away.up > 0) {
          away.up = near ? Math.min(3, away.up + 3 * dt) : Math.max(0, away.up - 1.2 * dt);
          if (away.up > 0.05) { s.fly = 1; s.flap = Math.sin(t * kit.species[a.sp].flap_hz * 6.2832); }
        }
      }
      const info = kit.species[a.sp];
      body.makeRotationFromEuler(E.set(s.roll, s.heading, 0));
      body.setPosition(s.x + away.x, s.y + away.up, s.z + away.z);
      put(s.fly ? null : p.legs, body);
      body.copy(hinge(body, info.hip, 0, 0, -s.pitch));
      put(p.body, body);
      // a chicken's neck is skinned as one with its hackles: turned far, it parts from the body
      const stiff = info.cls === 'chicken' ? 0.35 : 1;
      put(p.head, hinge(body, info.head, 0, s.look * stiff, -s.nod * stiff));
      if (p.tail) put(p.tail, hinge(body, info.tail, 0, s.tail || 0, 0));
      if (p.wing_l && (s.fly || s.flap !== undefined)) {    // the scanned chickens have none
        const lift = (s.flap || 0) * 0.95;
        put(p.wing_l, hinge(body, info.wing_l, lift, 0, 0));
        put(p.wing_r, hinge(body, info.wing_r, -lift, 0, 0));
      }
    });
    for (const sp of Object.values(parts)) for (const mesh of Object.values(sp)) mesh.instanceMatrix.needsUpdate = true;
  }
  return { update };
}
