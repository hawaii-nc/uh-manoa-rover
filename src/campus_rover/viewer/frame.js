// One frame of the page for as little work as will do. Drawn the plain way the campus went through
// the graphics card three times a frame (sun's shadows, picture, and once more for the soft
// shading), and a fourth time eleven times a second for the light meter. Here:
//   - shadows of what stands still are kept, and drawn anew a slice at a time;
//   - the soft shading reads its depth off the picture instead of drawing the campus again;
//   - the light meter reads the picture that is there.
// Stills and dataset frames do not come through here: they are drawn whole, one at a time.

export const MOVES = 2;                          // the layer of what moves: its shadow is new every frame
export const BLADES = 3;                         // the layer of grass blades, drawn after the soft shading
const FIRST = 8;                                 // layers from here on: the slices of what stands still
export const SLICES = 16;
export const sliceMask = (from, n) => { let m = 0; for (let i = from; i < Math.min(from + n, SLICES); i++) m |= 1 << (FIRST + i); return m; };

// Whether the box shadows are kept in has to be drawn again: `now` once it is so far off that
// waiting a few frames would show, `soon` when it has moved at all, `no` when it may stay.
export function stale(kept, want, restless) {
  if (!kept) return 'now';
  const off = Math.hypot(want.x - kept.x, want.z - kept.z), turned = want.dir[0] * kept.dir[0] + want.dir[1] * kept.dir[1] + want.dir[2] * kept.dir[2];
  if (off > kept.half * 0.5 || want.half > kept.half * 2 || want.half < kept.half * 0.5) return 'now';
  if (restless || off > kept.half * 0.04 || want.half !== kept.half || turned < 0.99999) return 'soon';
  return 'no';
}

const FILL = 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }';

export function makeFrame(THREE, { renderer, scene, sun, gtao, aim, blades = [], near = 0.1 }) {
  const gl = renderer.getContext(), props = renderer.properties;
  let set = { samples: 4, ao: true, slices: 4, restless: true };

  // ---- the picture, with its depth kept
  let target = null;
  const makeTarget = (w, h) => {
    if (target) { target.depthTexture.dispose(); target.dispose(); }
    target = new THREE.WebGLRenderTarget(w, h, { type: THREE.HalfFloatType, samples: set.samples });
    target.depthTexture = new THREE.DepthTexture(w, h, THREE.UnsignedIntType);
    for (const m of [gtao.gtaoMaterial, gtao.pdMaterial]) m.uniforms.tDepth.value = target.depthTexture;
    last.uniforms.tColor.value = eye.uniforms.tColor.value = target.texture;
    last.uniforms.tDepth.value = target.depthTexture;
  };
  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2)), stage = new THREE.Scene(), flat = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  quad.frustumCulled = false; stage.add(quad);
  const plain = { vertexShader: FILL, depthTest: false, depthWrite: false, blending: THREE.NoBlending };
  // The last step: the shading laid on the picture, and light turned into colour. The shading has
  // a quarter of the pixels; each pixel here takes it from those of the four round it that lie at
  // its own depth, so that a wall's shade does not leak onto the sky.
  const last = new THREE.ShaderMaterial({ ...plain, defines: { AO: 1 },
    uniforms: { tColor: { value: null }, tDepth: { value: null }, tAo: { value: null }, uSize: { value: new THREE.Vector2(1, 1) }, uNear: { value: near } },
    fragmentShader: `uniform sampler2D tColor; uniform sampler2D tDepth; uniform sampler2D tAo; uniform vec2 uSize; uniform float uNear; varying vec2 vUv;
float farOff(vec2 at) { return uNear / max(1.0 - texture2D(tDepth, at).x, 1e-7); }
void main() {
  vec3 c = texture2D(tColor, vUv).rgb;
  #ifdef AO
    vec2 p = vUv * uSize - 0.5, f = fract(p), at = (floor(p) + 0.5) / uSize;
    float z = farOff(vUv), sum = 0.0, all = 1e-5;
    for (int i = 0; i < 4; i++) {
      vec2 o = vec2(float(i & 1), float(i >> 1)), q = at + o / uSize;
      float w = mix(1.0 - f.x, f.x, o.x) * mix(1.0 - f.y, f.y, o.y) / (0.002 + abs(farOff(q) - z) / z);
      sum += w * texture2D(tAo, q).r; all += w;
    }
    c *= all > 2e-5 ? sum / all : 1.0;
  #endif
  gl_FragColor = vec4(c, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}` });
  const eye = new THREE.ShaderMaterial({ ...plain, uniforms: { tColor: { value: null } },
    fragmentShader: 'uniform sampler2D tColor; varying vec2 vUv; void main() { gl_FragColor = vec4(min(texture2D(tColor, vUv).rgb, 1.0), 1.0); }' });
  const fill = (material, to) => { quad.material = material; renderer.setRenderTarget(to); renderer.render(stage, flat); };

  // The soft shading asks for a drawing of the campus in plain colours; it can also work its
  // normals out from the depth, which the picture leaves behind.
  gtao._renderGBuffer = false;
  for (const m of [gtao.gtaoMaterial, gtao.pdMaterial]) {
    m.defines.NORMAL_VECTOR_TYPE = 0; m.defines.DEPTH_SWIZZLING = 'x'; m.uniforms.tNormal.value = null; m.needsUpdate = true;
  }
  last.uniforms.tAo.value = gtao.pdRenderTarget.texture;

  function size(w, h) {
    makeTarget(w, h);
    const aw = Math.max(1, Math.ceil(w / 2)), ah = Math.max(1, Math.ceil(h / 2));
    gtao.setSize(aw, ah); last.uniforms.uSize.value.set(aw, ah);
  }

  function draw(camera) {
    if (!target) size(gl.drawingBufferWidth, gl.drawingBufferHeight);
    // Blades of grass are thinner than what the soft shading can make out: it saw holes in the lawn
    // and filled them with black. They are drawn when it has done its work, and take their ground's.
    const grass = set.ao ? blades.filter((m) => m.visible) : [];
    for (const m of grass) m.visible = false;
    renderer.setRenderTarget(target); renderer.render(scene, camera);
    if (set.ao) {
      const u = gtao.gtaoMaterial.uniforms;
      u.cameraNear.value = camera.near; u.cameraFar.value = camera.far;
      u.cameraProjectionMatrix.value.copy(camera.projectionMatrix); u.cameraProjectionMatrixInverse.value.copy(camera.projectionMatrixInverse);
      u.cameraWorldMatrix.value.copy(camera.matrixWorld);
      gtao.pdMaterial.uniforms.cameraProjectionMatrixInverse.value.copy(camera.projectionMatrixInverse);
      gtao.renderPass(renderer, gtao.gtaoMaterial, gtao.gtaoRenderTarget, 0xffffff, 1.0);
      gtao.renderPass(renderer, gtao.pdMaterial, gtao.pdRenderTarget, 0xffffff, 1.0);
    }
    if (grass.length) {
      const seen = camera.layers.mask, clear = renderer.autoClear, back = scene.background, shadows = renderer.shadowMap.autoUpdate, own = scene.matrixWorldAutoUpdate;
      for (const m of grass) m.visible = true;
      camera.layers.set(BLADES); renderer.autoClear = renderer.shadowMap.autoUpdate = scene.matrixWorldAutoUpdate = false; scene.background = null;
      renderer.setRenderTarget(target); renderer.render(scene, camera);
      camera.layers.mask = seen; renderer.autoClear = clear; renderer.shadowMap.autoUpdate = shadows; scene.background = back; scene.matrixWorldAutoUpdate = own;
    }
    last.uniforms.uNear.value = camera.near;
    fill(last, null);
  }

  // How bright the last picture was, into `pixels`, without waiting for the card to hand it over.
  let asked = false;
  function meter(to, pixels, then) {
    if (asked || !target) return;
    asked = true;
    fill(eye, to);
    renderer.setRenderTarget(null);
    renderer.readRenderTargetPixelsAsync(to, 0, 0, to.width, to.height, pixels).then(() => { asked = false; then(); }, () => { asked = false; });
    gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);                 // three.js leaves it bound while it waits, and nothing else can be read
  }

  // ---- shadows
  // `front` holds the shadows of all that stands still, in a box round the eye; `back` is where the
  // next ones are drawn, a few slices of the campus a frame, and the two change places when the
  // last slice is in. Every frame `front` is copied and what moves is drawn into the copy.
  const drawShadows = renderer.shadowMap.render;              // with the coarser shapes of lod.js
  const other = new THREE.DirectionalLight();                 // the sun as it will stand in `back`
  let maps = null, kept = null, next = -1, due = null, whole = true, moving = [];
  const mapOf = (px) => new THREE.WebGLRenderTarget(px, px, { minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
  function room() {
    const px = sun.shadow.mapSize.x;
    if (maps && maps.px === px) return;
    if (maps) for (const m of [maps.front, maps.back, maps.live]) m.dispose();
    maps = { px, front: mapOf(px), back: mapOf(px), live: mapOf(px) };
    kept = null; next = -1;
  }
  const none = () => {};
  function pass(light, mask, wipe, camera) {
    const seen = camera.layers.mask, clear = renderer.clear;
    camera.layers.mask = mask; renderer.clear = wipe;
    try { drawShadows.call(renderer.shadowMap, [light], scene, camera); } finally { camera.layers.mask = seen; renderer.clear = clear; }
  }
  function copyStill() {                                       // `front` onto `live`: colour and depth
    const st = renderer.state, px = maps.px;
    st.bindFramebuffer(gl.READ_FRAMEBUFFER, props.get(maps.front).__webglFramebuffer);
    st.bindFramebuffer(gl.DRAW_FRAMEBUFFER, props.get(maps.live).__webglFramebuffer);
    gl.blitFramebuffer(0, 0, px, px, 0, 0, px, px, gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT, gl.NEAREST);
    st.bindFramebuffer(gl.READ_FRAMEBUFFER, null);
    st.bindFramebuffer(gl.FRAMEBUFFER, props.get(maps.live).__webglFramebuffer);
  }
  renderer.shadowMap.render = function (lights, of, camera) {
    if (whole || of !== scene || !lights.length || !this.enabled || (this.autoUpdate === false && this.needsUpdate === false)) {
      return drawShadows.call(this, lights, of, camera);
    }
    room();
    const want = aim(), how = next >= 0 ? 'no' : stale(kept, want, set.restless);
    if (how !== 'no') {
      due = want; next = 0;
      want.place(other); other.updateMatrixWorld(); other.target.updateMatrixWorld();
      other.shadow.mapSize.set(maps.px, maps.px);
    }
    if (next >= 0) {
      const n = how === 'now' ? SLICES : set.slices;
      other.shadow.map = maps.back;
      pass(other, sliceMask(next, n), next === 0 ? renderer.clear : none, camera);
      next += n;
      if (next >= SLICES) {
        [maps.front, maps.back] = [maps.back, maps.front];
        due.place(sun); sun.updateMatrixWorld(); sun.target.updateMatrixWorld();
        kept = due; next = -1;
      }
    }
    if (moving.some((o) => { for (let p = o; p; p = p.parent) if (!p.visible) return false; return o.castShadow; })) {
      sun.shadow.map = maps.live;
      pass(sun, 1 << MOVES, copyStill, camera);
    } else {                                                   // nobody about: the kept ones will do
      sun.shadow.map = maps.front;
      sun.shadow.updateMatrices(sun);
    }
  };
  // Which layer each thing's shadow is drawn in. `mover` says what moves.
  function sort(meshes, mover) {
    moving = [];
    for (const m of blades) m.layers.enable(BLADES);
    scene.traverse((o) => { if (o.isLight) o.layers.enable(BLADES); });
    let i = 0;
    for (const m of meshes) {
      if (mover(m)) { m.layers.enable(MOVES); moving.push(m); } else m.layers.enable(FIRST + (i++ % SLICES));
    }
  }

  return {
    draw, meter, size, sort,
    // `yes`: the old way, whole and at once, for stills and datasets
    exactly(yes) {
      if (yes === whole) return;
      whole = yes; kept = null; next = -1;
      if (yes) sun.shadow.map = null; else if (sun.shadow.map) { sun.shadow.map.dispose(); sun.shadow.map = null; }
    },
    settle() { kept = null; next = -1; },
    get between() { return next < 0; },                        // shapes may change now without tearing a shadow
    use(to) {
      const again = to.samples !== undefined && to.samples !== set.samples;
      set = { ...set, ...to };
      if ('AO' in last.defines !== !!set.ao) { if (set.ao) last.defines.AO = 1; else delete last.defines.AO; last.needsUpdate = true; }
      if (again && target) size(target.width, target.height);
    },
    get target() { return target; }, ao: gtao,
  };
}
