// Cars on the mapped roads: the tracks `roadmotion.py` planned, drawn as instances. Where a car is
// follows from the clock alone; the one thing remembered is how long it has waited for you.
const WHEEL_R = 0.35;         // the radius the one wheel mesh was drawn at
const BRAKE_MS2 = 2.5;        // assumption: how hard a car stops for somebody in its lane
const CLEAR_M = 1.5;          // this close to the middle of its lane is in its way

export async function start(ctx) {
  const L = ctx.D.living, { THREE } = ctx;
  if (!L || !L.vehicles || !L.vehicles.length || !L.vehicle_models) return null;
  const root = await ctx.loadFile(L.vehicle_models);
  root.updateMatrixWorld(true);

  const parts = {};                                  // model -> [{geometry, material, name}]
  root.traverse((o) => {
    if (!o.isMesh) return;
    let named = o;
    while (named && !(named.name || '').includes('|')) named = named.parent;
    const key = named && named.name.match(/cars\/?(m\d+|bus|shuttle|wl|wr)(?=\|)/);
    if (!key) return;
    const geometry = o.geometry.clone().applyMatrix4(o.matrixWorld);
    (parts[key[1]] ||= []).push({ geometry, material: o.material, name: named.name });
  });

  const tracks = L.vehicles.map((v) => {
    const s = [0];
    for (let i = 1; i < v.pts.length; i++) {
      s.push(s[i - 1] + Math.hypot(v.pts[i][0] - v.pts[i - 1][0], v.pts[i][2] - v.pts[i - 1][2]));
    }
    const fwd = v.axles.map((a) => a[0]);
    return { ...v, s, half: v.size[0] / 2, front: Math.max(...fwd),
      base: Math.max(...fwd) - Math.min(...fwd), delay: 0, rate: 1 };
  });

  const group = new THREE.Group(), count = {};
  for (const tr of tracks) count[tr.model] = (count[tr.model] || 0) + 1;
  const instances = (p, material, n) => {
    const m = new THREE.InstancedMesh(p.geometry, material, n);
    m.name = p.name; m.frustumCulled = false; m.count = 0;
    m.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    group.add(m);
    return m;
  };
  const bodies = {};
  for (const [key, n] of Object.entries(count)) {
    bodies[key] = { plain: [], tail: [], lit: [] };
    for (const p of parts[key] || []) {
      if (!/vehicle_tail/.test(p.name)) { bodies[key].plain.push(instances(p, p.material, n)); continue; }
      const lit = p.material.clone();
      lit.name = p.material.name; lit.emissive.setRGB(0.9, 0.02, 0.01);
      bodies[key].tail.push(instances(p, p.material, n));
      bodies[key].lit.push(instances(p, lit, n));
    }
  }
  const wheels = ['wl', 'wr'].map((key) => (parts[key] || []).map((p) => instances(p, p.material, tracks.length * 3)));
  ctx.adopt(group);
  ctx.scene.add(group);

  // ---- where a car is
  function at(tr, d) {                                 // the point d metres along its drive
    const { s, pts } = tr;
    let lo = 0, hi = s.length - 1;
    while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (s[mid] <= d) lo = mid; else hi = mid; }
    const f = Math.min(1, Math.max(0, (d - s[lo]) / (s[hi] - s[lo] || 1)));
    const a = pts[lo], b = pts[hi];
    return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f,
      tr.roll ? tr.roll[lo] + (tr.roll[hi] - tr.roll[lo]) * f : 0];
  }
  function along(tr, phase) {                          // metres along at seconds into the drive
    const { t, s } = tr;
    let lo = 0, hi = t.length - 1;
    while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (t[mid] <= phase) lo = mid; else hi = mid; }
    const f = Math.min(1, Math.max(0, (phase - t[lo]) / (t[hi] - t[lo] || 1)));
    return s[lo] + (s[hi] - s[lo]) * f;
  }
  function heading(tr, d) {                            // of a chord 3 m long, as the planner checks it
    const end = tr.s[tr.s.length - 1];
    const a = at(tr, Math.max(0, d - 1.5)), b = at(tr, Math.min(end, d + 1.5));
    return Math.atan2(a[2] - b[2], b[0] - a[0]);
  }
  const phaseOf = (tr, t) => (((t + tr.at) % tr.loop) + tr.loop) % tr.loop;
  const ends = (tr) => tr.t[tr.t.length - 1];

  // ---- waiting for whoever stands in the lane
  // A person on the pavement beside the road is nobody to stop for: only ground that is driven on.
  const onRoad = (x, z, y) => {
    const g = ctx.groundAt && ctx.groundAt(x, z, y + 1.5);
    return !g || /road|cross|marking/.test(g.cls);
  };
  function wait(tr, d, speed, dt, obstacles, walkers) {
    const reach = tr.half + speed * speed / (2 * BRAKE_MS2) + 5;
    let gap = Infinity, blocker = null;
    const here = at(tr, d);
    const meet = (x, z) => {                           // metres from the nose to it, along the lane
      if (Math.hypot(x - here[0], z - here[2]) > reach + 2) return Infinity;
      for (let ahead = 0.5; ahead <= reach; ahead += 1) {
        const p = at(tr, d + ahead);
        if (Math.hypot(x - p[0], z - p[2]) < CLEAR_M) return ahead - tr.half;
      }
      return Infinity;
    };
    for (const o of obstacles) {
      // two cars each waiting for the other would stand there for ever: one goes
      if (o.who === tr || (o.who && o.who.blocker === tr) || Math.abs(o.y - here[1]) > 3) continue;
      const g = meet(o.x, o.z);
      if (g < gap) { gap = g; blocker = o.who || null; }
    }
    for (let i = 0; walkers && i + 1 < walkers.length; i += 2) {
      const g = meet(walkers[i], walkers[i + 1]);
      if (g < gap && g > -tr.half && onRoad(walkers[i], walkers[i + 1], here[1])) { gap = g; blocker = null; }
    }
    tr.blocker = blocker;
    const want = gap === Infinity ? 1 : Math.min(1, Math.max(0, (gap - 1.5) / Math.max(3, speed * 1.5)));
    const slowing = want < tr.rate - 0.01 || want === 0;
    tr.rate += Math.max(-2.5 * dt, Math.min(0.5 * dt, want - tr.rate));
    if (gap < 1) tr.rate = 0;
    tr.delay += (1 - tr.rate) * dt;
    return slowing;
  }

  const car = new THREE.Matrix4(), wheel = new THREE.Matrix4(), q = new THREE.Quaternion();
  const euler = new THREE.Euler(0, 0, 0, 'YZX'), pos = new THREE.Vector3(), one = new THREE.Vector3(1, 1, 1);
  const spin = new THREE.Euler(0, 0, 0, 'YZX'), hub = new THREE.Vector3(), size = new THREE.Vector3();

  const heard = [];                                    // the cars as they really are, for `sound.js`
  ctx.cars = () => heard;

  function update(t, dt) {
    heard.length = 0;
    const obstacles = [];
    const walkers = dt > 0 && ctx.walkers ? ctx.walkers() : null;      // none while the clock is held
    if (!(dt > 0)) for (const tr of tracks) { tr.delay = 0; tr.rate = 1; }
    else {
      const me = ctx.rover && ctx.rover();
      if (me && me.on) obstacles.push({ x: me.x, y: me.y, z: me.z });
      for (const tr of tracks) if (tr.rate < 0.9 && tr.where) obstacles.push(...tr.where);
    }
    const n = {};
    for (const key in bodies) n[key] = { car: 0, tail: 0, lit: 0 };
    let turned = 0;
    for (const tr of tracks) {
      let phase = phaseOf(tr, t - tr.delay);
      if (tr.delay && phase > ends(tr) && phaseOf(tr, t) > ends(tr)) { tr.delay = 0; tr.rate = 1; phase = phaseOf(tr, t); }
      tr.where = null;
      if (phase > ends(tr)) continue;
      const d = along(tr, phase);
      const before = along(tr, phase - 0.6), after = along(tr, phase + 0.6);
      const speed = (after - before) / 1.2 * tr.rate;
      let braking = speed < 0.3 || (after - 2 * d + before) / 0.36 < -0.5;
      if (dt > 0 && (obstacles.length || (walkers && walkers.length) || tr.rate < 1)) braking = wait(tr, d, speed, dt, obstacles, walkers) || braking;

      const p = at(tr, d), h = heading(tr, d);
      heard.push({ who: tr, model: tr.model, x: p[0], y: p[1], z: p[2], speed: Math.max(0, speed) });
      const nose = at(tr, d + 1.5), tail = at(tr, d - 1.5);
      const run = Math.hypot(nose[0] - tail[0], nose[2] - tail[2]);
      euler.set(p[3], h, run > 0.5 ? Math.atan2(nose[1] - tail[1], run) : 0);
      car.compose(pos.set(p[0], p[1], p[2]), q.setFromEuler(euler), one);
      const fx = Math.cos(h), fz = -Math.sin(h);
      tr.where = [-0.7, 0, 0.7].map((k) => ({ x: p[0] + fx * tr.half * k, y: p[1], z: p[2] + fz * tr.half * k, who: tr }));

      const set = bodies[tr.model], c = n[tr.model];
      for (const m of set.plain) m.setMatrixAt(c.car, car);
      for (const m of braking ? set.lit : set.tail) m.setMatrixAt(braking ? c.lit : c.tail, car);
      c.car++; c[braking ? 'lit' : 'tail']++;

      const bend = Math.atan2(Math.sin(heading(tr, d + 1.5) - heading(tr, d - 1.5)), Math.cos(heading(tr, d + 1.5) - heading(tr, d - 1.5))) / 3;
      const steer = Math.max(-0.6, Math.min(0.6, Math.atan(tr.base * bend)));
      for (const [fwd, half, r] of tr.axles) {
        spin.set(0, fwd === tr.front ? steer : 0, -(d / r) % (2 * Math.PI));
        for (let side = 0; side < 2; side++) {
          wheel.compose(hub.set(fwd, r, side ? half : -half), q.setFromEuler(spin), size.setScalar(r / WHEEL_R)).premultiply(car);
          for (const m of wheels[side]) m.setMatrixAt(turned, wheel);
        }
        turned++;
      }
    }
    for (const [key, set] of Object.entries(bodies)) {
      for (const m of set.plain) { m.count = n[key].car; m.instanceMatrix.needsUpdate = true; }
      for (const m of set.tail) { m.count = n[key].tail; m.instanceMatrix.needsUpdate = true; }
      for (const m of set.lit) { m.count = n[key].lit; m.instanceMatrix.needsUpdate = true; }
    }
    for (const list of wheels) for (const m of list) { m.count = turned; m.instanceMatrix.needsUpdate = true; }
  }
  return { update };
}
