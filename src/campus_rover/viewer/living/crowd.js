// People who walk, talk, sit and ride (docs/LIVING_CAMPUS.md). `D.living.people` says who is on
// which walk (motion.py) and the rigs are Rocketbox avatars with a skeleton (rigs.py).
//
// A thousand skeletons would be a thousand draw calls, so each avatar's clips are played once
// into a texture, one row a frame, and a vertex looks its bones up there: every copy of an
// avatar is then one call, however many poses it is in.
const FPS = 15;                    // of the poses kept; the shader fills in between
const NEAR_M = 26, GROUND_M = 45, SEEN_M = 320;
const CLIPS = { stroll: 1.05, a: 1.55 };  // slower than this strolls, faster than that hurries
const ROUND_M = 14, SPARE_RAD = 0.12;   // nearer than that somebody out of the picture still casts a shadow into it
const WALKERS_M = 80;               // of the eye: the people that cars know about
const STOP_M = 2.4;                // from the rover, where somebody walking makes room for it
const ASIDE_M = 0.95;              // the gap they leave it

// Clothes: Rocketbox has one outfit an avatar, and with forty copies of each it shows. Shirts and
// trousers take one of these colours (an assumption: plain campus clothes), the folds stay.
const SHIRTS = [0x26406e, 0xb52a2a, 0xe8e6e0, 0x23252a, 0x1f7a54, 0xd9b43a, 0x7a5aa0, 0xd97b3a, 0x7a9cc4, 0x9a9ca0, 0x115544, 0xdf9fae];
// Three wear a long robe and one a hood drawn up: cut at the waist or the neck, another colour would show.
const OWN_CLOTHES = /^(male_adult_(18|19|21)|female_adult_10)$/;
const PANTS = [0x2a2f45, 0x3b3c40, 0x8a7757, 0x38507a, 0xbdb6a4, 0x202124];
const BAGS = [0x1d1e22, 0x27334f, 0x55585c, 0x7c2626, 0x2f4a3a, 0x6b5a3e];

const HEAD = `
attribute vec4 skinI; attribute vec4 skinW; attribute vec4 iAnim; uniform highp sampler2D uPose;
mat4 boneAt(float b, float row) {
  int x = int(b + 0.5) * 3, y = int(row + 0.5);
  return transpose(mat4(texelFetch(uPose, ivec2(x, y), 0), texelFetch(uPose, ivec2(x + 1, y), 0), texelFetch(uPose, ivec2(x + 2, y), 0), vec4(0.0, 0.0, 0.0, 1.0)));
}
mat4 poseAt(float row) {
  return skinW.x * boneAt(skinI.x, row) + skinW.y * boneAt(skinI.y, row)
  #ifndef FAR
    + skinW.z * boneAt(skinI.z, row) + skinW.w * boneAt(skinI.w, row)
  #endif
  ;
}
mat4 bones() {
  #ifdef FAR
    return poseAt(iAnim.x);
  #else
    return poseAt(iAnim.x) * (1.0 - iAnim.z) + poseAt(iAnim.y) * iAnim.z;
  #endif
}
`;
const GEAR = 'attribute float gear;\n';     // 1: a backpack, folded away unless this one has it
const FOLD = ' if (gear > 0.5 && iAnim.w < 0.5) transformed = vec3(0.0, 0.9, 0.0);';

export async function start(ctx) {
  const { THREE, D, scene, q } = ctx, L = D.living;
  if (!L || !L.rigs || !L.people || !L.people.length) return null;
  const color = (list) => list.map((c) => new THREE.Color(c));
  const shirts = color(SHIRTS), pants = color(PANTS), bags = color(BAGS);

  // ---- one avatar: its two meshes, and its clips as a texture
  function rigFrom(name, g) {
    const root = g.scene, found = {};
    root.updateMatrixWorld(true);
    root.traverse((o) => { if (o.isSkinnedMesh) found[/far/i.test(o.name) ? 'far' : 'near'] = o; });
    const near = found.near || found.far, far = found.far || near;
    const bones = near.skeleton.bones, nb = bones.length;
    const feet = ['foot_l', 'foot_r'].map((n) => bones.find((b) => b.name === n));   // a heel strikes where they are furthest apart
    const mixer = new THREE.AnimationMixer(root), clips = {};
    let rows = 0;
    for (const c of g.animations) { const n = Math.max(2, Math.round(c.duration * FPS)); clips[c.name] = { row: rows, n, s: c.duration }; rows += n; }
    const data = new Uint16Array(nb * 3 * rows * 4), half = THREE.DataUtils.toHalfFloat, m = new THREE.Matrix4();
    for (const c of g.animations) {
      const act = mixer.clipAction(c); act.play();
      const { row, n } = clips[c.name];
      let wide = -1;
      for (let f = 0; f < n; f++) {
        mixer.setTime(f / n * c.duration); root.updateMatrixWorld(true);
        const apart = feet[0] && feet[1] ? Math.abs(feet[0].matrixWorld.elements[12] - feet[1].matrixWorld.elements[12]) : 0;
        if (apart > wide) { wide = apart; clips[c.name].strike = f / n; }
        for (let b = 0; b < nb; b++) {
          const e = m.multiplyMatrices(bones[b].matrixWorld, near.skeleton.boneInverses[b]).elements;
          const at = ((row + f) * nb + b) * 12;
          for (let r = 0; r < 3; r++) for (let k = 0; k < 4; k++) data[at + r * 4 + k] = half(e[k * 4 + r]);
        }
      }
      act.stop(); mixer.uncacheAction(c);
    }
    const pose = new THREE.DataTexture(data, nb * 3, rows, THREE.RGBAFormat, THREE.HalfFloatType);
    pose.needsUpdate = true;
    const at = (n) => bones.findIndex((b) => b.name === n);
    const rest = (n) => new THREE.Vector3().setFromMatrixPosition(new THREE.Matrix4().copy(near.skeleton.boneInverses[at(n)]).invert());
    const neck = rest('neck').y, hip = rest('pelvis').y, info = (L.rigs.info.avatars || {})[name] || {};
    const cloth = clothes(near, neck, hip);
    return { name, pose, clips, info, neck, hip, cloth, sit: seatHeight(near, at('pelvis'), clips, data, nb),
      parts: [[near, false], [far, true]].map(([o, isFar]) => part(o, isFar, { name, pose, neck, hip, cloth, spine: at('spine2'), back: rest('spine2') })) };
  }
  // How high the seat of somebody's trousers is in the sitting clips: that goes on the bench.
  function seatHeight(mesh, pelvis, clips, data, nb) {
    const c = clips.sit_a; if (!c) return 0.45;
    const from = THREE.DataUtils.fromHalfFloat, at = (c.row * nb + pelvis) * 12 + 4, r = [0, 1, 2, 3].map((k) => from(data[at + k]));
    const p = mesh.geometry.attributes.position, i = mesh.geometry.attributes.skinIndex, w = mesh.geometry.attributes.skinWeight;
    const ys = [];
    for (let v = 0; v < p.count; v++) if (i.getX(v) === pelvis && w.getX(v) > 0.8) ys.push(r[0] * p.getX(v) + r[1] * p.getY(v) + r[2] * p.getZ(v) + r[3]);
    ys.sort((a, b) => a - b);
    return ys.length ? ys[Math.floor(ys.length * 0.05)] : 0.45;
  }
  // The skin photograph with what is cloth marked in its alpha, and how bright shirt and trousers
  // are on average, so that a new colour keeps the folds and seams of the old.
  function clothes(mesh, neck, hip) {
    const img = mesh.material.map.image, w = img.width, h = img.height;
    const c = new OffscreenCanvas(w, h).getContext('2d', { willReadFrequently: true });
    c.drawImage(img, 0, 0);
    const px = c.getImageData(0, 0, w, h).data;
    for (let i = 0; i < px.length; i += 4) {
      const r = px[i] / 255, g = px[i + 1] / 255, b = px[i + 2] / 255, hi = Math.max(r, g, b), lo = Math.min(r, g, b), sat = hi ? (hi - lo) / hi : 0;
      const hue = hi === lo ? 0 : hi === r ? 60 * (g - b) / (hi - lo) : hi === g ? 120 : 240;
      const skin = r > g && g > b && hue > 4 && hue < 40 && sat > 0.2 && sat < 0.72 && hi > 0.18 && hi - lo > 0.07;
      px[i + 3] = skin ? 0 : 255;
    }
    const mean = [[0, 0], [0, 0]], p = mesh.geometry.attributes.position, uv = mesh.geometry.attributes.uv;
    for (let v = 0; v < p.count; v++) {
      const y = p.getY(v); if (y > neck + 0.02 || y < 0.14) continue;
      const at = (Math.min(h - 1, Math.max(0, Math.floor(uv.getY(v) * h))) * w + Math.min(w - 1, Math.max(0, Math.floor(uv.getX(v) * w)))) * 4;
      if (!px[at + 3]) continue;
      const m = mean[y > hip + 0.03 ? 0 : 1];
      m[0] += (0.2126 * px[at] ** 2.2 + 0.7152 * px[at + 1] ** 2.2 + 0.0722 * px[at + 2] ** 2.2) / 255 ** 2.2; m[1]++;
    }
    const t = new THREE.DataTexture(new Uint8Array(px.buffer), w, h, THREE.RGBAFormat);
    t.colorSpace = THREE.SRGBColorSpace; t.generateMipmaps = true; t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.anisotropy = 4; t.needsUpdate = true;
    return { map: t, mean: mean.map(([s, n]) => Math.max(n ? s / n : 0.2, 0.02)) };
  }
  // A backpack in the rest pose, hung on the upper spine: a pack, a pocket and two straps.
  function pack(back, mesh) {
    const p = mesh.geometry.attributes.position; let rear = 0, front = 0;
    for (let v = 0; v < p.count; v++) if (Math.abs(p.getY(v) - back.y) < 0.1 && Math.abs(p.getZ(v)) < 0.09) { rear = Math.min(rear, p.getX(v)); front = Math.max(front, p.getX(v)); }
    const boxes = [[rear - 0.075, back.y - 0.06, 0, 0.16, 0.43, 0.29], [rear - 0.165, back.y - 0.14, 0, 0.05, 0.2, 0.22]];
    const V = [], N = [];
    for (const [x, y, z, a, b, c] of boxes) {          // rounded: a sphere pushed out towards a box
      const s = new THREE.SphereGeometry(1, 10, 8).toNonIndexed().attributes.position;
      const pow = (u) => Math.sign(u) * Math.abs(u) ** 0.5;
      for (let i = 0; i < s.count; i++) {
        V.push(x + pow(s.getX(i)) * a / 2, y + pow(s.getY(i)) * b / 2, z + pow(s.getZ(i)) * c / 2);
        N.push(s.getX(i), s.getY(i), s.getZ(i));
      }
    }
    for (const side of [1, -1]) {                       // over the shoulder and down the chest
      const z = side * 0.1, w = 0.024, path = [[rear - 0.02, back.y + 0.1], [(rear + front) / 2, back.y + 0.215], [front + 0.012, back.y + 0.06], [front - 0.01, back.y - 0.12], [rear - 0.02, back.y - 0.2]];
      for (let i = 0; i + 1 < path.length; i++) {
        const [x0, y0] = path[i], [x1, y1] = path[i + 1];
        const quad = [[x0, y0, z - w], [x1, y1, z - w], [x1, y1, z + w], [x0, y0, z - w], [x1, y1, z + w], [x0, y0, z + w]];
        for (const o of [quad, [...quad].reverse()]) for (const v of o) { V.push(...v); N.push(y1 - y0 || 0.01, x0 - x1, 0); }
      }
    }
    return { V, N };
  }
  function part(mesh, isFar, rig) {
    const g0 = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry, extra = pack(rig.back, mesh);
    const n = g0.attributes.position.count, k = extra.V.length / 3, g = new THREE.InstancedBufferGeometry();
    const join = (from, size, more) => { const a = new Float32Array((n + k) * size); for (let v = 0; v < n; v++) for (let c = 0; c < size; c++) a[v * size + c] = from.getComponent(v, c); if (more) a.set(more, n * size); return new THREE.BufferAttribute(a, size); };
    g.setAttribute('position', join(g0.attributes.position, 3, extra.V));
    g.setAttribute('normal', join(g0.attributes.normal, 3, extra.N));
    g.setAttribute('uv', join(g0.attributes.uv, 2));
    g.setAttribute('skinI', join(g0.attributes.skinIndex, 4, new Array(k).fill([rig.spine, 0, 0, 0]).flat()));
    g.setAttribute('skinW', join(g0.attributes.skinWeight, 4, new Array(k).fill([1, 0, 0, 0]).flat()));
    const gear = new Float32Array(n + k).fill(1, n); g.setAttribute('gear', new THREE.BufferAttribute(gear, 1));
    return { g, isFar, rig };
  }
  const sharedUniforms = (rig) => ({ uPose: { value: rig.pose }, uBand: { value: new THREE.Vector2(rig.neck + 0.08, rig.hip + 0.03) }, uMean: { value: new THREE.Vector2(...rig.cloth.mean) } });
  function skinned(mat, rig, isFar, painted) {
    if (isFar) mat.defines = { ...mat.defines, FAR: '' };
    const uniforms = sharedUniforms(rig);
    mat.onBeforeCompile = (s) => {
      Object.assign(s.uniforms, uniforms);
      const normals = s.vertexShader.includes('#include <beginnormal_vertex>') && painted;
      s.vertexShader = HEAD + GEAR + (painted ? 'attribute vec4 iShirt; attribute vec4 iPants; attribute vec3 iBag; varying vec4 vShirt; varying vec4 vPants; varying vec3 vBag; varying float vHigh; varying float vGear;\n' : '') + s.vertexShader;
      if (normals) s.vertexShader = s.vertexShader.replace('#include <beginnormal_vertex>', 'mat4 posed = bones(); vec3 objectNormal = mat3(posed) * normal;\n#ifdef USE_TANGENT\nvec3 objectTangent = vec3(tangent.xyz);\n#endif');
      s.vertexShader = s.vertexShader.replace('#include <begin_vertex>', `${normals ? '' : 'mat4 posed = bones();'} vec3 transformed = (posed * vec4(position, 1.0)).xyz;${FOLD}
        ${painted ? 'vShirt = iShirt; vPants = iPants; vBag = iBag; vHigh = position.y; vGear = gear;' : ''}`);
      if (painted) {
        s.fragmentShader = 'uniform vec2 uBand; uniform vec2 uMean; varying vec4 vShirt; varying vec4 vPants; varying vec3 vBag; varying float vHigh; varying float vGear;\n' + s.fragmentShader.replace('#include <map_fragment>', `
          vec4 skin = texture2D(map, vMapUv);
          vec3 look = skin.rgb; float lit = dot(look, vec3(0.2126, 0.7152, 0.0722));
          float cloth = skin.a * (1.0 - smoothstep(uBand.x - 0.03, uBand.x, vHigh)) * smoothstep(0.10, 0.15, vHigh);
          float up = smoothstep(uBand.y - 0.015, uBand.y + 0.015, vHigh);
          vec4 dye = mix(vPants, vShirt, up);
          look = mix(look, dye.rgb * clamp(lit / mix(uMean.y, uMean.x, up), 0.35, 1.7), cloth * dye.a);
          if (vGear > 0.5) look = vBag;
          diffuseColor.rgb *= look;`);
      }
    };
    mat.customProgramCacheKey = () => `crowd-${isFar}-${painted}`;
    return mat;
  }

  // ---- load everybody
  const rigs = {};
  await Promise.all(Object.entries(L.rigs.files).map(async ([name, spec]) => { rigs[name] = rigFrom(name, await ctx.loadGltf(spec)); }));
  const names = Object.keys(rigs); if (!names.length) return null;

  // ---- everyone's walk, and what they look like
  const rnd = (seed, k) => { const v = Math.sin(seed * 12.9898 + k * 78.233) * 43758.5453; return v - Math.floor(v); };
  const pick = (list, seed, k) => list[Math.floor(rnd(seed, k) * list.length) % list.length];
  const folk = L.people.map((p, id) => {
    const n = p.pts.length / 3, xyz = new Float32Array(p.pts.length), cum = new Float32Array(n);
    let x = 0, y = 0, z = 0;
    for (let i = 0; i < n; i++) {
      const was = [x, z]; x += p.pts[i * 3] / 100; y += p.pts[i * 3 + 1] / 100; z += p.pts[i * 3 + 2] / 100;
      xyz.set([x, y, z], i * 3); cum[i] = i ? cum[i - 1] + Math.hypot(x - was[0], z - was[1]) : 0;
    }
    const rig = rigs[p.rig] || rigs[names[id % names.length]], s = p.seed;
    const has = (list) => list.filter((c) => rig.clips[c]);
    const own = OWN_CLOTHES.test(rig.name);
    const me = { ...p, id, xyz, cum, long: cum[n - 1], rig, dodge: 0, size: 0.95 + 0.1 * rnd(s, 1),
      shirt: pick(shirts, s, 2), shirtHow: !own && rnd(s, 3) < 0.7 ? 0.92 : 0, pants: pick(pants, s, 4), pantsHow: !own && rnd(s, 5) < 0.55 ? 0.92 : 0, bagColor: pick(bags, s, 6) };
    if (p.act === 'walk') me.clip = pick(has(p.speed < CLIPS.stroll ? ['stroll'] : p.speed > CLIPS.a ? ['fast'] : ['walk_a', 'walk_b', 'walk_c']), s, 7) || 'walk_a';
    else if (p.act === 'talk') me.clip = pick(has(['talk_a', 'talk_b', 'laugh']), s, 7);
    else if (p.act === 'listen') me.clip = pick(has(['listen', 'listen', 'stand_a', 'laugh', 'text', 'talk_b']), s, 7);
    else if (p.act === 'sit') me.clip = pick(has(p.table ? ['sit_table', 'sit_table', 'sit_look'] : ['sit_a', 'sit_b', 'sit_look']), s, 7);
    else if (p.act === 'drive') me.clip = has(['sit_a'])[0];
    else if (['ride', 'skate', 'wheel'].includes(p.act)) me.clip = has([p.act, p.act === 'wheel' ? 'sit_a' : 'stand_a'])[0];
    else me.clip = pick(has(['text', 'wait', 'look', 'stand_a', 'stand_b', 'drink']), s, 7);
    const c = rig.clips[me.clip] || Object.values(rig.clips)[0], info = { ...(L.rigs.info.clips || {})[me.clip], ...(rig.info.clips || {})[me.clip] };   // an avatar's own pace over the general one
    me.frames = c;
    // Metres to one loop of the clip: the feet then stand still on the ground they step on.
    me.stride = p.act === 'walk' ? (info.m_per_s || p.speed) * c.s * me.size : 0;
    me.phase = rnd(s, 8);
    return me;
  });

  // ---- what they ride
  const rides = {};
  if (L.rides && folk.some((p) => ['ride', 'skate', 'wheel', 'drive'].includes(p.act))) {
    const root = await ctx.loadFile(L.rides); root.updateMatrixWorld(true);
    root.traverse((o) => { if (!o.isMesh) return; let n = o; while (n && !(n.name || '').includes('|')) n = n.parent; const m = /ride_([a-z]+)_(\d+)/.exec(n ? n.name : ''); if (!m) return; ((rides[m[1]] ??= [])[+m[2]] ??= []).push([o, n.name]); });
  }
  const RIDE = { ride: 'bicycle', skate: 'skateboard', wheel: 'wheelchair', drive: 'cart' };
  const rideMeshes = [];
  for (const [act, kind] of Object.entries(RIDE)) {
    const on = folk.filter((p) => p.act === act && p.long > 0); if (!on.length || !rides[kind]) continue;
    rides[kind].forEach((bits, n) => {
      const mine = on.filter((p) => p.seed % rides[kind].length === n); if (!mine.length) return;
      for (const [o, name] of bits) {
        const m = new THREE.InstancedMesh(o.geometry, o.material, mine.length);
        m.name = name; m.frustumCulled = false; rideMeshes.push({ m, mine, own: o.matrixWorld.clone() });
      }
    });
  }

  // ---- the drawing: one mesh an avatar and a level of detail
  const group = new THREE.Group(); group.name = 'crowd';
  const most = {}; for (const p of folk) most[p.rig.name] = (most[p.rig.name] || 0) + 1;
  const sets = [];
  for (const rig of Object.values(rigs)) {
    const room = most[rig.name]; if (!room) continue;
    for (const { g, isFar } of rig.parts) {
      const mat = skinned(new THREE.MeshStandardMaterial({ name: `person_${rig.name}`, map: rig.cloth.map, roughness: 0.85, metalness: 0 }), rig, isFar, true);
      const dyn = (size) => { const a = new THREE.InstancedBufferAttribute(new Float32Array(room * size), size); a.setUsage(THREE.DynamicDrawUsage); return a; };
      const mesh = new THREE.InstancedMesh(g, mat, room);
      const a = { iAnim: dyn(4), iShirt: dyn(4), iPants: dyn(4), iBag: dyn(3) };
      for (const [k, v] of Object.entries(a)) g.setAttribute(k, v);
      mesh.name = 'agents/people|person|person'; mesh.frustumCulled = false; mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      mesh.customDepthMaterial = skinned(new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking }), rig, isFar, false);
      group.add(mesh); sets.push({ mesh, a, rig, isFar });
    }
  }
  for (const { m } of rideMeshes) group.add(m);
  ctx.adopt(group);
  for (const { mesh, rig, isFar } of sets) {
    // The class and depth pictures draw with materials of their own: the same pose goes in there.
    mesh.userData.deform = { head: HEAD + GEAR, body: 'mat4 posed = bones(); P = (posed * vec4(P, 1.0)).xyz; N = mat3(posed) * N; if (gear > 0.5 && iAnim.w < 0.5) P = vec3(0.0, 0.9, 0.0);',
      uniforms: { uPose: { value: rig.pose } }, defines: isFar ? { FAR: '' } : {}, key: `crowd-${rig.name}-${isFar}` };
    if (mesh.userData.label) skinned(mesh.userData.label, rig, isFar, false);
    if (mesh.userData.trav) skinned(mesh.userData.trav, rig, isFar, false);
  }
  scene.add(group);

  // ---- where somebody is, `s` metres along their walk
  const at = { x: 0, y: 0, z: 0 };
  function along(p, s) {
    const c = p.cum; let lo = 0, hi = c.length - 1;
    while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (c[mid] <= s) lo = mid; else hi = mid; }
    const f = Math.min(1, Math.max(0, (s - c[lo]) / Math.max(c[hi] - c[lo], 1e-6))), a = lo * 3, b = hi * 3, v = p.xyz;
    at.x = v[a] + (v[b] - v[a]) * f; at.y = v[a + 1] + (v[b + 1] - v[a + 1]) * f; at.z = v[a + 2] + (v[b + 2] - v[a + 2]) * f;
    return at;
  }
  const M = new THREE.Matrix4(), Q = new THREE.Quaternion(), UP = new THREE.Vector3(0, 1, 0), P = new THREE.Vector3(), S = new THREE.Vector3(), T = new THREE.Matrix4();
  const byRig = new Map(sets.map((s) => [s.rig.name + s.isFar, s]));
  const turnBy = { skate: -Math.PI / 2 };
  // Everyone on foot near the eye, as x, z pairs: the cars look here before they drive on.
  const near = new Float32Array(folk.length * 2); let nearN = 0;
  ctx.walkers = () => near.subarray(0, nearN);
  const gaze = new THREE.Vector3();
  const steps = []; ctx.steppers = () => steps;          // walkers close by and where in the stride: sound.js

  function update(t, dt, eye) {
    for (const s of sets) s.n = 0;
    nearN = 0;
    steps.length = 0;
    const rover = ctx.rover(), about = !ctx.crowd || ctx.crowd.on, close = NEAR_M * (ctx.detail ? ctx.detail() : 1);
    // The nearest corner of the picture, as the cosine of its angle; a still draws everybody.
    const lens = ctx.lens ? ctx.lens() : null; let edge = -2;
    if (lens) {
      const up = Math.tan(lens.fov * Math.PI / 360);
      lens.getWorldDirection(gaze); edge = Math.cos(Math.min(Math.PI, Math.atan(up * Math.hypot(1, lens.aspect)) + SPARE_RAD));
    }
    for (const p of folk) {
      p.out = false;
      if (!about && p.act !== 'drive') continue;         // the crowd is switched off; the cars keep their drivers
      let yaw, phase;
      if (p.long > 0.5) {
        const trip = p.long / p.speed + p.gap, now = (((p.at / p.speed + t) % trip) + trip) % trip, s = now * p.speed;
        if (s > p.long) { p.dodge = 0; continue; }                         // through a door
        const a = along(p, Math.max(0, s - 0.35)), ax = a.x, az = a.z, b = along(p, Math.min(p.long, s + 0.55)), dx = b.x - ax, dz = b.z - az;
        yaw = Math.atan2(-dz, dx); along(p, s); P.set(at.x, at.y, at.z);
        phase = p.stride ? s / p.stride + p.phase : t / p.frames.s + p.phase;
        // Make room for the rover: the one thing here that is not a function of the clock.
        let want = 0;
        if (dt > 0 && rover.on && p.act !== 'drive') {
          const rx = rover.x - P.x, rz = rover.z - P.z, ahead = rx * Math.cos(yaw) - rz * Math.sin(yaw), left = -rx * Math.sin(yaw) - rz * Math.cos(yaw);
          if (ahead > -0.7 && ahead < STOP_M && Math.abs(left) < ASIDE_M) want = left > 0 ? left - ASIDE_M : left + ASIDE_M;
        }
        p.dodge = dt > 0 ? p.dodge + (want - p.dodge) * Math.min(1, dt * 3) : 0;
        P.x -= Math.sin(yaw) * p.dodge; P.z -= Math.cos(yaw) * p.dodge;
      } else {
        P.set(p.xyz[0], p.xyz[1], p.xyz[2]); yaw = p.yaw || 0; phase = t / p.frames.s + p.phase;
      }
      const far = Math.hypot(P.x - eye.x, P.y - eye.y, P.z - eye.z);
      if (far > SEEN_M) continue;
      if (far < GROUND_M && !(p.act === 'sit')) {
        const g = ctx.groundAt(P.x, P.z, P.y + 0.6);
        if (g && Math.abs(g.y - P.y) < 0.6 && g.cls !== 'stairs') P.y = g.y;
      }
      if (far < WALKERS_M) { near[nearN++] = P.x; near[nearN++] = P.z; }
      p.out = true; p.x = P.x; p.y = P.y; p.z = P.z; p.turn = yaw;
      if (p.act === 'walk' && p.stride && far < 12) steps.push({ id: p.id, x: P.x, y: P.y, z: P.z, cycle: phase - (p.frames.strike || 0) });
      if (p.act === 'sit') P.y += (p.seat || 0.44) - p.rig.sit * p.size;
      else if (p.act === 'drive') { P.x -= Math.sin(yaw) * 0.25; P.z -= Math.cos(yaw) * 0.25; P.y += 0.75 - p.rig.sit * p.size; }     // at the wheel, on the left
      if (far > ROUND_M && (P.x - eye.x) * gaze.x + (P.y - eye.y) * gaze.y + (P.z - eye.z) * gaze.z < edge * far) continue;     // behind one's back
      const set = byRig.get(p.rig.name + (far > close)), k = set.n++, c = p.frames;
      M.compose(P, Q.setFromAxisAngle(UP, yaw + (turnBy[p.act] || 0)), S.setScalar(p.size)); set.mesh.setMatrixAt(k, M);
      const f = (phase - Math.floor(phase)) * c.n, f0 = Math.floor(f) % c.n;
      set.a.iAnim.setXYZW(k, c.row + f0, c.row + (f0 + 1) % c.n, f - Math.floor(f), p.bag ? 1 : 0);
      set.a.iShirt.setXYZW(k, p.shirt.r, p.shirt.g, p.shirt.b, p.shirtHow); set.a.iPants.setXYZW(k, p.pants.r, p.pants.g, p.pants.b, p.pantsHow);
      set.a.iBag.setXYZ(k, p.bagColor.r, p.bagColor.g, p.bagColor.b);
    }
    for (const s of sets) {
      s.mesh.count = s.n; s.mesh.visible = s.n > 0; s.mesh.instanceMatrix.needsUpdate = true;
      for (const v of Object.values(s.a)) v.needsUpdate = true;
    }
    for (const { m, mine, own } of rideMeshes) {
      let k = 0;
      for (const p of mine) if (p.out) { M.compose(P.set(p.x, p.y, p.z), Q.setFromAxisAngle(UP, p.turn), S.setScalar(1)); m.setMatrixAt(k++, T.multiplyMatrices(M, own)); }
      m.count = k; m.visible = k > 0; m.instanceMatrix.needsUpdate = true;
    }
  }
  return { update, folk };
}
