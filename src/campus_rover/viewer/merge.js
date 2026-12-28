// Fewer draws for the same picture. A draw costs the browser about the same whether it holds twelve
// triangles or ten thousand, and the campus came as nearly two thousand of them a view: a wall and
// its trim apart because one is a shade greyer. What differs only in colour is drawn together here,
// with the colour in its corners (`mergeStill`), or in the copy (`dyeCopies`).

// A shape's own number: two shapes have the same one when they were built the same.
export function signature(geometry) {
  let h = 2166136261 ^ geometry.attributes.position.count;
  const take = (a) => {
    const v = new DataView(a.buffer, a.byteOffset, a.byteLength), n = a.byteLength >> 2;
    for (let i = 0; i < n; i++) h = Math.imul(h ^ v.getInt32(i * 4, true), 16777619) >>> 0;
  };
  take(geometry.attributes.position.array);
  if (geometry.attributes.uv) take(geometry.attributes.uv.array);
  if (geometry.index) h = Math.imul(h ^ geometry.index.count, 16777619) >>> 0;
  return `${geometry.attributes.position.count}-${h}`;
}

export const alike = (m) => [m.map?.uuid, m.normalMap?.uuid, m.normalScale?.x, Math.round((m.roughness ?? 1) * 6), m.metalness > 0.5, m.side].join('~');
const seeThrough = (m) => m.transparent || m.opacity < 1 || m.alphaTest > 0 || (m.emissive && m.emissive.getHex());

const partOf = (o) => { let n = o; while (n && !(n.name || '').includes('|')) n = n.parent; return (n ? n.name : '').split('|'); };

// Things placed many times that come in several colours (cars, the trees of the hills): the parts
// that differ in nothing else take one shape and one white material, and each copy its colour.
export function dyeCopies(THREE, root, ok) {
  const shapes = new Map(), colours = new Map(), whites = new Map(), found = [];
  root.traverse((o) => {
    if (!o.isMesh || o.isInstancedMesh || Array.isArray(o.material) || seeThrough(o.material)) return;
    const [who, cls] = partOf(o);
    if (!ok(who, cls, o)) return;
    const g = o.geometry; g.userData.sign ??= signature(g);
    if (!shapes.has(g.userData.sign)) shapes.set(g.userData.sign, g);
    o.geometry = shapes.get(g.userData.sign);
    const key = `${g.userData.sign}|${cls}|${alike(o.material)}`;
    if (!colours.has(key)) colours.set(key, new Set());
    colours.get(key).add(o.material.color.getHex()); found.push([o, key]);
  });
  for (const [o, key] of found) {
    if (colours.get(key).size < 2) {             // one colour, but a material for every model it is in
      const same = `${alike(o.material)}|${o.material.color.getHex()}`;
      if (!whites.has(same)) whites.set(same, o.material);
      o.material = whites.get(same);
      continue;
    }
    const kind = alike(o.material);
    if (!whites.has(kind)) { const w = o.material.clone(); w.color.setRGB(1, 1, 1); w.name = `dyed_${w.name}`; whites.set(kind, w); }
    o.userData.dye = o.material.color.toArray(); o.material = whites.get(kind);
  }
}

// What stands still and is there once: one mesh for each class, kind of surface and square of ground.
export function mergeStill(THREE, root, ok, cell = 90) {
  root.updateMatrixWorld(true);
  const sets = new Map(), inverse = root.matrixWorld.clone().invert();
  root.traverse((o) => {
    if (!o.isMesh || o.isInstancedMesh || Array.isArray(o.material) || seeThrough(o.material)) return;
    const [who, cls] = partOf(o);
    if (!ok(who, cls, o)) return;
    const g = o.geometry; if (!g.boundingSphere) g.computeBoundingSphere();
    const at = g.boundingSphere.center.clone().applyMatrix4(o.matrixWorld);
    const where = g.boundingSphere.radius > cell * 1.5 ? 'wide' : `${Math.floor(at.x / cell)},${Math.floor(at.z / cell)}`;
    const key = [cls, alike(o.material), !!(o.material.map || o.material.normalMap) && !!g.attributes.uv, where].join('|');
    if (!sets.has(key)) sets.set(key, { who, cls, list: [] });
    sets.get(key).list.push(o);
  });
  const P = new THREE.Vector3(), N = new THREE.Vector3(), turn = new THREE.Matrix3(), own = new THREE.Matrix4();
  for (const { who, cls, list } of sets.values()) {
    if (list.length < 2) continue;
    const verts = list.reduce((n, o) => n + o.geometry.attributes.position.count, 0);
    const faces = list.reduce((n, o) => n + (o.geometry.index ? o.geometry.index.count : o.geometry.attributes.position.count), 0);
    const first = list[0].material, pos = new Float32Array(verts * 3), nor = new Float32Array(verts * 3), col = new Float32Array(verts * 3);
    const uv = (first.map || first.normalMap) && list[0].geometry.attributes.uv ? new Float32Array(verts * 2) : null, index = new Uint32Array(faces);
    let v = 0, f = 0, rough = 0;
    for (const o of list) {
      const g = o.geometry, a = g.attributes, c = o.material.color, n = a.position.count;
      if (!a.normal) g.computeVertexNormals();
      own.multiplyMatrices(inverse, o.matrixWorld); turn.getNormalMatrix(own);
      const flip = own.determinant() < 0;
      for (let i = 0; i < n; i++) {
        P.fromBufferAttribute(a.position, i).applyMatrix4(own).toArray(pos, (v + i) * 3);
        N.fromBufferAttribute(a.normal, i).applyMatrix3(turn).normalize().toArray(nor, (v + i) * 3);
        const k = (v + i) * 3;
        col[k] = c.r * (a.color ? a.color.getX(i) : 1); col[k + 1] = c.g * (a.color ? a.color.getY(i) : 1); col[k + 2] = c.b * (a.color ? a.color.getZ(i) : 1);
        if (uv) { uv[(v + i) * 2] = a.uv.getX(i); uv[(v + i) * 2 + 1] = a.uv.getY(i); }
      }
      const m = g.index ? g.index.count : n;
      for (let i = 0; i < m; i++) index[f + i] = v + (g.index ? g.index.getX(flip ? i - i % 3 + 2 - i % 3 : i) : flip ? i - i % 3 + 2 - i % 3 : i);
      v += n; f += m; rough += o.material.roughness / list.length;
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
    g.setAttribute('color', new THREE.BufferAttribute(col, 3)); if (uv) g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    g.setIndex(new THREE.BufferAttribute(index, 1));
    const mat = first.clone(); mat.color.setRGB(1, 1, 1); mat.vertexColors = true; mat.roughness = rough; mat.name = `still_${first.name}`;
    const one = new THREE.Mesh(g, mat); one.name = `${who}|${cls}|still`;
    for (const o of list) { o.removeFromParent(); }
    root.add(one);
  }
}
