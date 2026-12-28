// Fewer triangles and calls for what is far off (`?lod=0` turns it off). Each plant, car and
// bicycle shape gets two coarser versions, made once at load. A tile of copies is drawn with the
// full or the middle shape by its distance; beyond that its copies move into one set per shape that
// covers a wide square, so the far campus costs a call a shape and not a call a tile. Meshes,
// materials and `userData` stay what they were, so the label passes draw the same shapes.

// Distances are metres at FOCAL_PX pixels of focal length, to the nearest copy's outline. All are
// assumptions, chosen by comparing pictures with and without.
export const FOCAL_PX = 700;
export const MID_M = 24, FAR_M = 85;            // in the picture: the middle shape, the far one
export const SHADOW_MID_M = 14, SHADOW_FAR_M = 45;   // in the shadow map, which blurs them
export const SMALL_R_M = 1.3;                    // a bin, a shrub, a bike:
export const SMALL_SHADOW_M = 60;                // casts no shadow past this
export const BACK_M = 180;                       // the trees of the background go rounder
const FLAT = new Set(['walkway', 'road', 'grass']), FLAT_CASTS_M = 200;     // half the shadow box
export const TINY_PX = 2.0;                      // smaller across than this is not drawn
const SPARE_DEG = 12;                            // far sets are filled this far past the picture's edge
const HYSTERESIS = 0.08;                         // a tile goes back only this much nearer
const MOVE_M = 1.0;                              // the eye moves this far before it is looked at again
const WIDE_M = 500, WIDE_TRIS = 60000;           // far sets: one for all, or by squares if heavy
const CUT_M = 150, CUT_TRIS = 40000;             // a mesh this wide and heavy is cut into tiles
const SPOKE_M = 45, PART_M = 320;                // and those are dropped past this
const CARD_TRIS = 64, CARD_MIN = 40;             // parts this small, this many: leaf cards or leaves
const WIDEN = 0.4;                               // a card in n kept grows n to this power

// ---------------------------------------------------------------- shapes, as plain arrays
// A shape here is { attrs: { name: { data, size } }, index }.

// Which connected piece each triangle belongs to (vertices in the same place count as one).
export function pieces(shape) {
  const P = shape.attrs.position.data, n = P.length / 3, parent = new Int32Array(n);
  const find = (i) => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
  const at = new Map();
  for (let i = 0; i < n; i++) {
    parent[i] = i;
    const key = `${Math.round(P[i * 3] * 2000)},${Math.round(P[i * 3 + 1] * 2000)},${Math.round(P[i * 3 + 2] * 2000)}`;
    const was = at.get(key);
    if (was === undefined) at.set(key, i); else parent[i] = find(was);
  }
  const I = shape.index;
  for (let t = 0; t < I.length; t += 3) {
    parent[find(I[t + 1])] = find(I[t]); parent[find(I[t + 2])] = find(I[t]);
  }
  const by = new Map();
  for (let t = 0; t < I.length; t += 3) {
    const r = find(I[t]);
    let list = by.get(r); if (!list) by.set(r, list = []);
    list.push(t);
  }
  return [...by.values()];
}

const spread = (v) => { let x = v & 1023; x = (x | (x << 16)) & 0x30000ff; x = (x | (x << 8)) & 0x300f00f;
  x = (x | (x << 4)) & 0x30c30c3; return (x | (x << 2)) & 0x9249249; };

// One vertex per grid cell (and facing, and colour, and patch of texture): a solid thing keeps
// its outline to within a cell and its hard edges stay hard.
// `cell` is a length or one for each axis; `loose` lets a cell run over the seams of its texture.
export function cluster(shape, cell, triangles = null, loose = false) {
  const { attrs, index } = shape, P = attrs.position.data, N = attrs.normal?.data, C = attrs.color;
  const U = loose ? null : attrs.uv?.data, [cx, cy, cz] = Array.isArray(cell) ? cell : [cell, cell, cell];
  const names = Object.keys(attrs), sums = new Map(), ids = new Map(), made = [];
  const keyOf = (i) => {
    let k = `${Math.floor(P[i * 3] / cx)},${Math.floor(P[i * 3 + 1] / cy)},${Math.floor(P[i * 3 + 2] / cz)}`;
    if (N) {
      const a = Math.abs(N[i * 3]), b = Math.abs(N[i * 3 + 1]), c = Math.abs(N[i * 3 + 2]);
      const axis = a >= b && a >= c ? 0 : b >= c ? 1 : 2;
      k += `|${axis}${N[i * 3 + axis] < 0 ? '-' : '+'}`;
    }
    if (C) for (let j = 0; j < 3; j++) k += `,${Math.round(C.data[i * C.size + j] * 6)}`;
    if (U) k += `|${Math.floor(U[i * 2] * 4)},${Math.floor(U[i * 2 + 1] * 4)}`;
    return k;
  };
  const vertex = (i) => {
    let v = ids.get(i);
    if (v !== undefined) return v;
    const key = keyOf(i);
    let s = sums.get(key);
    if (!s) {
      sums.set(key, s = { id: made.length, n: 0, v: names.map((m) => new Array(attrs[m].size).fill(0)) });
      made.push(s);
    }
    s.n++;
    names.forEach((m, a) => { for (let j = 0; j < attrs[m].size; j++) s.v[a][j] += attrs[m].data[i * attrs[m].size + j]; });
    ids.set(i, s.id);
    return s.id;
  };
  const out = [], had = new Set();
  const list = triangles || Array.from({ length: index.length / 3 }, (_, t) => t * 3);
  for (const t of list) {
    const a = vertex(index[t]), b = vertex(index[t + 1]), c = vertex(index[t + 2]);
    if (a === b || b === c || a === c) continue;
    const key = a < b && a < c ? `${a},${b},${c}` : b < c ? `${b},${c},${a}` : `${c},${a},${b}`;
    if (had.has(key)) continue;
    had.add(key); out.push(a, b, c);
  }
  const result = { attrs: {}, index: out };
  names.forEach((m, a) => {
    const { size } = attrs[m], data = new Float32Array(made.length * size);
    made.forEach((s, v) => {
      const len = m === 'normal' ? Math.hypot(...s.v[a]) || 1 : s.n;
      for (let j = 0; j < size; j++) data[v * size + j] = s.v[a][j] / len;
    });
    result.attrs[m] = { data, size };
  });
  return result;
}

// Some triangles of a shape, with each listed vertex moved by `move(vertex, axis, value)`.
function gather(shape, triangles, move) {
  const { attrs, index } = shape, names = Object.keys(attrs), ids = new Map(), from = [], out = [];
  for (const t of triangles) for (let k = 0; k < 3; k++) {
    const i = index[t + k];
    let v = ids.get(i);
    if (v === undefined) { ids.set(i, v = from.length); from.push(i); }
    out.push(v);
  }
  const result = { attrs: {}, index: out };
  for (const m of names) {
    const { data, size } = attrs[m], to = new Float32Array(from.length * size);
    from.forEach((i, v) => {
      for (let j = 0; j < size; j++) to[v * size + j] = move && m === 'position' ? move(i, j, data[i * size + j]) : data[i * size + j];
    });
    result.attrs[m] = { data: to, size };
  }
  return result;
}

const join = (a, b) => {
  if (!a.index.length) return b;
  const n = a.attrs.position.data.length / 3, out = { attrs: {}, index: a.index.concat(b.index.map((i) => i + n)) };
  for (const m of Object.keys(a.attrs)) {
    const data = new Float32Array(a.attrs[m].data.length + b.attrs[m].data.length);
    data.set(a.attrs[m].data); data.set(b.attrs[m].data, a.attrs[m].data.length);
    out.attrs[m] = { data, size: a.attrs[m].size };
  }
  return out;
};

// One card (or modelled leaf) in `keep` stays, made wider about its own middle so that the crown
// covers much as before: by a little less than sqrt(keep), and drawn in by what it grew, or the
// crown swells and darkens. Those kept are spread evenly through the crown.
// `rest` says what becomes of the large pieces (trunk and boughs): a cell to cluster them by.
export function thin(shape, keep, rest = 0, parts = null) {
  parts = parts || pieces(shape);
  const small = parts.filter((p) => p.length <= CARD_TRIS), large = parts.filter((p) => p.length > CARD_TRIS).flat();
  const P = shape.attrs.position.data, I = shape.index;
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < P.length; i++) { const j = i % 3; if (P[i] < lo[j]) lo[j] = P[i]; if (P[i] > hi[j]) hi[j] = P[i]; }
  const span = Math.max(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]) || 1;
  const middle = small.map((p) => {
    const m = [0, 0, 0];
    for (const t of p) for (let k = 0; k < 3; k++) for (let j = 0; j < 3; j++) m[j] += P[I[t + k] * 3 + j] / (p.length * 3);
    return m;
  });
  const order = middle.map((m, c) => {
    const [x, y, z] = m.map((v, j) => Math.floor((v - lo[j]) / span * 1023));
    return [(spread(x) | (spread(y) << 1) | (spread(z) << 2)) >>> 0, c];
  }).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const of = new Map(), taken = [];
  for (let i = Math.floor(keep / 2); i < order.length; i += keep) {
    const c = order[i][1];
    for (const t of small[c]) { taken.push(t); for (let k = 0; k < 3; k++) of.set(I[t + k], c); }
  }
  const wide = (order.length / Math.max(1, Math.floor((order.length - Math.floor(keep / 2) - 1) / keep) + 1)) ** WIDEN;
  const heart = [0, 1, 2].map((j) => (lo[j] + hi[j]) / 2), drawn = new Map();
  for (const [i, c] of of) {
    const m = middle[c];
    let d = drawn.get(c); if (!d) drawn.set(c, d = { r: 0, to: m });
    d.r = Math.max(d.r, Math.hypot(P[i * 3] - m[0], P[i * 3 + 1] - m[1], P[i * 3 + 2] - m[2]));
  }
  for (const d of drawn.values()) {
    const out = [0, 1, 2].map((j) => d.to[j] - heart[j]), far = Math.hypot(...out);
    const pull = far ? Math.min(0.3, d.r * (wide - 1) * 0.6 / far) : 0;
    d.to = d.to.map((v, j) => v - out[j] * pull);
  }
  const cards = gather(shape, taken, (i, j, v) => drawn.get(of.get(i)).to[j] + (v - middle[of.get(i)][j]) * wide);
  if (!large.length) return cards;
  return join(rest ? cluster(shape, rest, large) : gather(shape, large), cards);
}

// A palm's frond is a sheet of rows and columns across its picture. Every `rows`-th row is kept,
// and three columns (both edges and the rib): the outline stays, at a few of the triangles. A
// piece that is not such a sheet is kept whole.
export function sheets(shape, rows, parts = null) {
  parts = parts || pieces(shape);
  const U = shape.attrs.uv?.data, I = shape.index;
  if (!U) return shape;
  const whole = [], made = [];
  for (const part of parts) {
    const ids = [...new Set(part.flatMap((t) => [I[t], I[t + 1], I[t + 2]]))];
    const us = [...new Set(ids.map((i) => Math.round(U[i * 2] * 1000)))].sort((a, b) => a - b);
    const vs = [...new Set(ids.map((i) => Math.round(U[i * 2 + 1] * 1000)))].sort((a, b) => a - b);
    const at = new Map(ids.map((i) => [`${Math.round(U[i * 2] * 1000)},${Math.round(U[i * 2 + 1] * 1000)}`, i]));
    if (at.size !== ids.length || ids.length !== us.length * vs.length || part.length !== (us.length - 1) * (vs.length - 1) * 2
      || us.length < 2 || vs.length < 3) { whole.push(...part); continue; }
    const some = (list, keep) => list.filter((_, i) => keep(i, list.length - 1));
    const cu = some(us, (i, last) => i === 0 || i === last || i === Math.round(last / 2));
    const cv = some(vs, (i, last) => i === last || (i % rows === 0 && last - i >= rows / 2));
    // which way round the first triangle goes, in the picture
    const [a, b, c] = [I[part[0]], I[part[0] + 1], I[part[0] + 2]];
    const turn = (U[b * 2] - U[a * 2]) * (U[c * 2 + 1] - U[a * 2 + 1]) - (U[b * 2 + 1] - U[a * 2 + 1]) * (U[c * 2] - U[a * 2]);
    for (let i = 0; i + 1 < cu.length; i++) for (let j = 0; j + 1 < cv.length; j++) {
      const p = at.get(`${cu[i]},${cv[j]}`), q = at.get(`${cu[i + 1]},${cv[j]}`);
      const r = at.get(`${cu[i + 1]},${cv[j + 1]}`), o = at.get(`${cu[i]},${cv[j + 1]}`);
      if (turn > 0) made.push(p, q, r, p, r, o); else made.push(p, r, q, p, o, r);
    }
  }
  if (!made.length) return shape;
  // the new corners are old vertices, so nothing moves
  const list = { attrs: shape.attrs, index: made.concat(whole.flatMap((t) => [I[t], I[t + 1], I[t + 2]])) };
  return gather(list, Array.from({ length: list.index.length / 3 }, (_, t) => t * 3));
}

// The middle and far versions of a shape, or the shape itself where nothing is gained.
export function coarser(shape, radius, cut) {
  const whole = shape.index.length / 3;
  if (whole < 90) return [shape, shape];
  const parts = pieces(shape), small = parts.filter((p) => p.length <= CARD_TRIS).length;
  const less = (s, than) => (s.index.length / 3 < than.index.length / 3 * 0.8 ? s : than);
  let mid, far;
  if (small >= CARD_MIN * 2) {
    const k = (n) => Math.max(1, Math.min(n, Math.floor(small / 24)));
    mid = thin(shape, k(3), cut ? 0 : radius * 0.03, parts);
    far = thin(shape, k(7), cut ? 0 : radius * 0.12, parts);
  } else if (cut) {
    mid = sheets(shape, 2, parts);                // a few broad cut-outs: palm fronds
    far = sheets(shape, 4, parts);
  } else {
    mid = cluster(shape, radius * 0.045);
    far = cluster(shape, radius * 0.16);
  }
  mid = less(mid, shape);
  return [mid, less(far, mid)];
}

// A crown seen beyond the far edge of the campus, from a ball of 80 faces to one of about 25.
export function rounder(shape) {
  const P = shape.attrs.position.data, lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < P.length; i++) { const j = i % 3; if (P[i] < lo[j]) lo[j] = P[i]; if (P[i] > hi[j]) hi[j] = P[i]; }
  if (shape.index.length < 60 * 3) return shape;
  const less = cluster(shape, hi.map((h, j) => Math.max(h - lo[j], 1e-3) / 2.02), null, true);
  return less.index.length >= 12 * 3 ? less : shape;
}

// 0 full, 1 middle, 2 far; `was` holds a level until the distance is well inside the next one.
export function levelAt(d, mid, far, was = null) {
  const at = (x) => (x > far ? 2 : x > mid ? 1 : 0);
  const now = at(d);
  if (was === null || now >= was) return now;
  return Math.max(now, Math.min(was, at(d * (1 + HYSTERESIS))));
}

// ---------------------------------------------------------------- the page's part
export function makeLod(THREE, renderer) {
  const tiles = [], flat = [], wide = new Map(), shapes = new Map(), eye = new THREE.Vector3(NaN, 0, 0);
  let seen = '';

  const plainShape = (g) => {
    const attrs = {};
    for (const [name, a] of Object.entries(g.attributes)) {
      const data = new Float32Array(a.count * a.itemSize);
      for (let i = 0; i < a.count; i++) for (let j = 0; j < a.itemSize; j++) data[i * a.itemSize + j] = a.getComponent(i, j);
      attrs[name] = { data, size: a.itemSize };
    }
    const n = attrs.position.data.length / 3;
    return { attrs, index: g.index ? Array.from(g.index.array) : Array.from({ length: n }, (_, i) => i) };
  };
  const solid = (s) => {
    const g = new THREE.BufferGeometry();
    for (const [name, a] of Object.entries(s.attrs)) g.setAttribute(name, new THREE.BufferAttribute(a.data, a.size));
    g.setIndex(s.index); g.computeBoundingSphere(); g.computeBoundingBox();
    return g;
  };
  const versions = (g, cut) => {
    if (!shapes.has(g.uuid)) {
      if (!g.boundingSphere) g.computeBoundingSphere();
      const full = plainShape(g), [mid, far] = coarser(full, g.boundingSphere.radius, cut);
      const m = mid === full ? g : solid(mid);
      shapes.set(g.uuid, [g, m, far === full ? g : far === mid ? m : solid(far)]);
    }
    return shapes.get(g.uuid);
  };

  const distant = (g) => {
    if (!shapes.has(g.uuid)) {
      const full = plainShape(g), less = rounder(full);
      shapes.set(g.uuid, [g, g, less === full ? g : solid(less)]);
    }
    return shapes.get(g.uuid);
  };

  // A mesh that spans the campus (the ground, the hills round it, the parked bicycles) is cut into
  // tiles, so that what is behind the camera or outside the shadow box is skipped. Same triangles.
  function split(mesh) {
    mesh.updateWorldMatrix(true, false);
    const g = mesh.geometry, pos = g.attributes.position, index = g.index?.array, by = new Map();
    const n = index ? index.length : pos.count, v = new THREE.Vector3();
    g.computeBoundingBox();
    const size = g.boundingBox.getSize(new THREE.Vector3()), cell = Math.max(CUT_M, Math.max(size.x, size.y, size.z) / 4);
    for (let t = 0; t < n; t += 3) {
      v.fromBufferAttribute(pos, index ? index[t] : t).applyMatrix4(mesh.matrixWorld);
      const key = `${Math.floor(v.x / cell)},${Math.floor(v.z / cell)}`;
      let list = by.get(key); if (!list) by.set(key, list = []);
      list.push(t);
    }
    if (by.size < 2) return [mesh];
    const to = new Int32Array(pos.count).fill(-1);
    const parts = [...by.values()].map((list) => {
      const from = [], out = new Uint32Array(list.length * 3);
      list.forEach((t, j) => {
        for (let k = 0; k < 3; k++) {
          const i = index ? index[t + k] : t + k;
          if (to[i] < 0) { to[i] = from.length; from.push(i); }
          out[j * 3 + k] = to[i];
        }
      });
      const piece = new THREE.BufferGeometry();
      for (const [name, a] of Object.entries(g.attributes)) {
        const Kind = (a.isInterleavedBufferAttribute ? a.data.array : a.array).constructor, size = a.itemSize;
        const data = new THREE.BufferAttribute(new Kind(from.length * size), size, a.normalized);
        from.forEach((i, at) => { for (let c = 0; c < size; c++) data.setComponent(at, c, a.getComponent(i, c)); });
        piece.setAttribute(name, data);
      }
      piece.setIndex(new THREE.BufferAttribute(out, 1));
      piece.computeBoundingSphere();
      for (const i of from) to[i] = -1;
      const part = new THREE.Mesh(piece, mesh.material);
      part.name = mesh.name; part.userData = { ...mesh.userData }; part.applyMatrix4(mesh.matrix);
      mesh.parent.add(part);
      return part;
    });
    mesh.removeFromParent();
    return parts;
  }

  const spheres = (mesh, geometry) => {
    const n = mesh.isInstancedMesh ? mesh.count : 1, out = new Float32Array(n * 4);
    const own = new THREE.Matrix4(), all = new THREE.Matrix4(), c = new THREE.Vector3();
    if (!geometry.boundingSphere) geometry.computeBoundingSphere();
    for (let i = 0; i < n; i++) {
      all.copy(mesh.matrixWorld);
      if (mesh.isInstancedMesh) { mesh.getMatrixAt(i, own); all.multiply(own); }
      c.copy(geometry.boundingSphere.center).applyMatrix4(all);
      out.set([c.x, c.y, c.z, geometry.boundingSphere.radius * all.getMaxScaleOnAxis()], i * 4);
    }
    return out;
  };
  const tile = (mesh, more) => {
    const t = { mesh, level: null, shadow: 0, hidden: false, mask: 0, geos: null, far: null, ...more };
    t.at = spheres(mesh, mesh.geometry);
    t.r = 0;
    for (let i = 3; i < t.at.length; i += 4) t.r = Math.max(t.r, t.at[i]);
    tiles.push(t);
  };

  // Before the page dresses the meshes of `root`: the far sets made here are dressed with the rest.
  function add(root, skip) {
    root.updateMatrixWorld(true);
    const found = [];
    root.traverse((o) => { if (o.isMesh && !Array.isArray(o.material)) found.push(o); });
    const far = new Map();
    for (const mesh of found) {
      let named = mesh;
      while (named && !(named.name || '').includes('|')) named = named.parent;
      const [who, cls] = (named ? named.name : '').split('|');
      const g = mesh.geometry;
      if (!g.boundingSphere) g.computeBoundingSphere();
      const tris = (g.index ? g.index.count : g.attributes.position.count) / 3;
      // one call a part, not one a tile of it: what a group of the file holds apart stays apart
      if (!mesh.isInstancedMesh && tris > CUT_TRIS && g.boundingSphere.radius > CUT_M * 1.5 && (cls !== 'background' || tris > 2 * CUT_TRIS)) {
        const parts = split(mesh);
        if (/bicycle/.test(cls)) {
          const drop = /spoke/.test(mesh.material.name) ? SPOKE_M : PART_M;
          for (const part of parts) tile(part, { drop });
        } else if (FLAT.has(cls)) flat.push(...parts);
        continue;
      }
      if (FLAT.has(cls) && !mesh.isInstancedMesh) flat.push(mesh);
      if (skip(mesh, cls)) continue;
      if (!mesh.isInstancedMesh && !(/^(asset|trees|plants)/.test(who) && g.boundingSphere.radius < 40)) continue;
      const back = cls === 'background';
      tile(mesh, { geos: back ? distant(g) : versions(g, mesh.material.alphaTest > 0), back });
      const t = tiles[tiles.length - 1];
      const key = `${g.uuid}~${mesh.material.uuid}~${cls}~${mesh.instanceColor ? 1 : 0}`;
      if (!far.has(key)) far.set(key, { name: named ? named.name : mesh.name, list: [] });
      far.get(key).list.push(t);
    }
    // One far set a shape; a heavy one in wide squares, so that what is behind is still skipped.
    for (const [key, { name, list }] of far) {
      const g = list[0].geos[2], each = (g.index ? g.index.count : g.attributes.position.count) / 3;
      const count = list.reduce((n, t) => n + t.at.length / 4, 0);
      for (const t of list) {
        const at = count * each < WIDE_TRIS ? key : `${key}~${Math.floor(t.at[0] / WIDE_M)},${Math.floor(t.at[2] / WIDE_M)}`;
        let set = wide.get(at);
        if (!set) wide.set(at, set = { name, members: [], mesh: null, sig: '', r: 0 });
        set.members.push(t); t.far = set; set.r = Math.max(set.r, t.r);
      }
    }
    for (const set of wide.values()) {
      if (set.mesh) continue;
      const from = set.members[0].mesh, room = set.members.reduce((n, t) => n + t.at.length / 4, 0);
      const mesh = new THREE.InstancedMesh(set.members[0].geos[2], from.material, room);
      mesh.name = set.name;
      if (from.instanceColor) mesh.setColorAt(0, new THREE.Color(1, 1, 1));
      mesh.computeBoundingSphere();
      mesh.count = 0;
      set.mesh = mesh;
      root.add(mesh);
    }
  }

  const hide = (t, yes) => {
    if (yes === t.hidden) return;
    t.hidden = yes;
    if (yes) { t.mask = t.mesh.layers.mask; t.mesh.layers.mask = 0; } else t.mesh.layers.mask |= t.mask;
  };

  // A far set spans the campus, so it is filled with what is near enough the view to be seen: a
  // little wider than the picture, and filled again when the camera has turned that far.
  const view = new THREE.Frustum(), lens = new THREE.PerspectiveCamera(), looked = new THREE.Vector3(), now = new THREE.Vector3();
  const ball = new THREE.Sphere();
  function aim(camera) {
    camera.updateMatrixWorld();
    lens.copy(camera, false);
    lens.fov = Math.min(150, camera.fov + 2 * SPARE_DEG);
    lens.aspect = Math.tan(Math.min(80, Math.atan(Math.tan(camera.fov * Math.PI / 360) * camera.aspect) * 180 / Math.PI + SPARE_DEG) * Math.PI / 180)
      / Math.tan(lens.fov * Math.PI / 360);
    lens.updateProjectionMatrix();
    camera.getWorldDirection(looked);
    view.setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(lens.projectionMatrix, camera.matrixWorldInverse));
  }

  function fill(set) {
    const own = new THREE.Matrix4(), colour = new THREE.Color(), inverse = set.mesh.matrixWorld.clone().invert();
    let n = 0;
    for (const t of set.members) {
      if (t.level !== 2 || t.gone) continue;
      const from = t.mesh, copies = from.isInstancedMesh ? t.at.length / 4 : 1;
      for (let i = 0; i < copies; i++) {
        ball.center.fromArray(t.at, i * 4); ball.radius = t.at[i * 4 + 3];
        if (!view.intersectsSphere(ball)) continue;
        own.identity();
        if (from.isInstancedMesh) from.getMatrixAt(i, own);
        set.mesh.setMatrixAt(n, own.premultiply(from.matrixWorld).premultiply(inverse));
        if (from.instanceColor) { from.getColorAt(i, colour); set.mesh.setColorAt(n, colour); }
        n++;
      }
    }
    set.mesh.count = n;
    set.mesh.instanceMatrix.needsUpdate = true;
    if (set.mesh.instanceColor) set.mesh.instanceColor.needsUpdate = true;
    if (n) set.mesh.computeBoundingSphere();
  }

  // Choose each tile's shape for this camera. `settle`: from scratch, so that a still picture and
  // a dataset frame depend on where the camera is and not on how it got there. `reach`: half the
  // side of the box that shadows are drawn in.
  function update(camera, reach, settle = false) {
    const focal = renderer.domElement.height / renderer.getPixelRatio() / (2 * Math.tan(camera.fov * Math.PI / 360));
    const key = `${Math.round(focal)}|${reach}|${camera.aspect.toFixed(2)}|${lod.detail}`;
    const turned = lod.turned(camera);
    if (!settle && !turned && key === seen && camera.position.distanceTo(eye) < MOVE_M) return;
    aim(camera);
    seen = key; eye.copy(camera.position);
    const k = Math.min(1.6, Math.max(0.7, focal / FOCAL_PX)) * lod.detail;
    const dirty = new Set();
    for (const t of tiles) {
      let d = Infinity;
      const at = t.at;
      for (let i = 0; i < at.length; i += 4) {
        const x = at[i] - eye.x, y = at[i + 1] - eye.y, z = at[i + 2] - eye.z;
        const away = Math.sqrt(x * x + y * y + z * z) - at[i + 3];
        if (away < d) d = away;
      }
      if (t.drop) {                               // a tile of small parts: there or not
        hide(t, d > t.drop * k);
        t.mesh.castShadow = !t.hidden && d < SMALL_SHADOW_M * k;
        continue;
      }
      const small = t.r < SMALL_R_M;
      const gone = small && 2 * t.r * focal / Math.max(d, 1) < TINY_PX;
      const level = levelAt(d / k, t.back ? BACK_M - 1 : MID_M, t.back ? BACK_M : FAR_M, settle ? null : t.level);
      const was = t.level === 2 && !t.gone;
      t.level = level; t.gone = gone;
      t.shadow = t.back ? level : Math.max(level, levelAt(d / k, SHADOW_MID_M, SHADOW_FAR_M));
      t.mesh.geometry = t.geos[Math.min(level, 1)];
      hide(t, level === 2 || gone);
      t.casts ??= t.mesh.castShadow;
      t.mesh.castShadow = t.casts && !(small && d > SMALL_SHADOW_M * k);
      if (was !== (level === 2 && !gone)) dirty.add(t.far);
    }
    // after a turn or a still every set is filled again; a step forward only those that changed
    for (const set of wide.values()) if (settle || turned || dirty.has(set)) fill(set);
    // from the air, flat ground shades nothing that can be made out
    for (const m of flat) m.castShadow = reach < FLAT_CASTS_M;
    for (const set of wide.values()) {
      // past the shadow box nothing of a far set can be seen to cast, but in the air it is all far
      set.casts ??= set.mesh.castShadow;
      set.mesh.castShadow = set.casts && set.r >= SMALL_R_M && reach * 1.45 > FAR_M * k;
    }
  }

  // The shadow map takes coarser shapes than the picture: swapped in for its drawing only.
  const draw = renderer.shadowMap.render, swapped = [];
  renderer.shadowMap.render = function (lights, scene, camera) {
    for (const t of tiles) {
      if (!t.geos || t.hidden || t.shadow <= t.level) continue;
      const g = t.geos[t.shadow];
      if (g !== t.mesh.geometry) { swapped.push(t.mesh, t.mesh.geometry); t.mesh.geometry = g; }
    }
    draw.call(this, lights, scene, camera);
    for (let i = 0; i < swapped.length; i += 2) swapped[i].geometry = swapped[i + 1];
    swapped.length = 0;
  };

  const lod = { add, update, tiles, wide, detail: 1,
    turned: (camera) => camera.getWorldDirection(now).angleTo(looked) > SPARE_DEG * 0.7 * Math.PI / 180 };
  return lod;
}

// ---------------------------------------------------------------- the frame's own budget
// What a frame is made of, from the best picture to the lightest: the most pixels for each of the
// screen's, the shadow map's side, how often an edge is smoothed, soft shading or none, how many of
// the 16 slices of shadow are drawn a frame, whether shadows are drawn anew while nothing but the
// leaves move, and how far off a shape is still drawn in full (`detail` times the distance).
// All of it assumed, and moved by how long frames take. (Three shadow maps are kept: at 3072 that is
// 230 MB of the card, at 4096 it was 400.)
export const LEVELS = [
  { ratio: 2, shadow: 3072, samples: 4, ao: true, slices: 4, restless: true, detail: 1 },
  { ratio: 1.5, shadow: 2048, samples: 4, ao: true, slices: 3, restless: true, detail: 1 },
  { ratio: 1.15, shadow: 2048, samples: 4, ao: true, slices: 2, restless: false, detail: 0.85 },
  { ratio: 1, shadow: 2048, samples: 4, ao: false, slices: 2, restless: false, detail: 0.7 },
  { ratio: 0.75, shadow: 1024, samples: 2, ao: false, slices: 1, restless: false, detail: 0.5 },
];
export const SLOW_MS = 25, FAST_MS = 17.6, SLOW_FOR_S = 1.5, FAST_FOR_S = 8, HELPED = 0.92;
const CAPPED_MS = [30, 37];                      // 30 a second, which is what a saver holds a page to

// The level to begin at. The first seconds decide whether somebody stays, so a card known to be
// weak is not asked for the best picture first.
export function guess(gl, density = 1, name = null) {
  const info = name === null && gl.getExtension('WEBGL_debug_renderer_info');
  const card = String(name ?? (info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER)) ?? '');
  if (/swiftshader|llvmpipe|software|basic render/i.test(card)) return 4;
  if (/\b(RTX|Radeon (Pro|RX)|GeForce|Quadro|Apple M\d)/i.test(card)) return density > 1.5 ? 1 : 0;
  if (/mali|adreno|powervr|apple gpu|intel/i.test(card)) return 2;
  return 1;
}

// `hold(level)` keeps to one level; `hold(null)` goes by the clock again.
export function governor(apply, first = 0) {
  let slow = 0, fast = 0, mean = 0, was = 0, held = false, before = 0, vain = 0;
  const left = LEVELS.map(() => 0);       // how often each level has proved too slow
  const go = (to) => { frame.step = to; apply(LEVELS[to]); slow = fast = mean = 0; };
  function frame(ms) {
    const alone = ms > 500 && was <= 500; was = ms;
    if (held) return frame.step;
    if (alone) { slow = fast = 0; return frame.step; }    // a hidden tab or a stall, not a frame
    mean = mean ? mean + (ms - mean) * 0.1 : ms;
    slow = mean > SLOW_MS ? slow + ms / 1000 : 0;
    fast = mean < FAST_MS ? fast + ms / 1000 : 0;
    if (slow > SLOW_FOR_S && frame.step < LEVELS.length - 1) {
      // Two levels given up and not a frame faster: something else sets the pace (a battery saver
      // that shows 30 a second), and the picture may as well be the good one.
      vain = before && mean > before * HELPED && mean > CAPPED_MS[0] && mean < CAPPED_MS[1] ? vain + 1 : 0;
      if (vain >= 2) { held = true; go(Math.max(first, frame.step - 2)); return frame.step; }
      before = mean; left[frame.step]++; go(frame.step + 1);
    // back up, but not to a level that has been too slow twice: that would see-saw
    } else if (fast > FAST_FOR_S && frame.step > 0 && left[frame.step - 1] < 2) { before = 0; vain = 0; go(frame.step - 1); }
    return frame.step;
  }
  frame.step = first;
  frame.hold = (level) => { held = level !== null; before = vain = 0; left.fill(0); go(level ?? first); };
  return frame;
}
