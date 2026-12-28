// The trade wind: crowns, fronds, shrubs and lawn blades that move, and cumulus that drifts and
// shades the ground. Everything follows from the campus clock (`uWindT`), so the same t gives the
// same picture. Nothing here loops over instances: a few uniforms, and the shaders do the rest.

// Direction: the trades come from the east-north-east, the prevailing direction recorded at
// Honolulu's airport. Speed: its 1991-2020 mean, 10.3 mph (State of Hawaii Data Book 2023).
// Manoa valley is more sheltered than the airport and nobody has measured the wind on campus.
export const WIND_FROM_DEG = 67.5;                      // from north, clockwise
export const WIND_MS = 4.6;
// The way it blows to, in page coordinates (x east, z south).
export const WIND_TO = [-Math.sin(WIND_FROM_DEG * Math.PI / 180), Math.cos(WIND_FROM_DEG * Math.PI / 180)];

// How far things move, all assumptions: sway_m, flutter_m, reach_m (the distance or height at
// which a plant moves in full) and mode (0 about the trunk top, 1 rooted in the ground, 2 palm,
// 3 a lamp-post banner: `reach_m` is its height).
export const KINDS = {
  crown:     [0.11, 0.022, 3.0, 0],
  screwpine: [0.05, 0.010, 2.5, 0],
  palm:      [0.12, 0.045, 2.5, 2],
  clump:     [0.10, 0.030, 3.0, 1],
  scan:      [0.10, 0.012, 7.0, 1],                     // a whole scanned tree, trunk and all
  bamboo:    [0.14, 0.030, 6.0, 1],
  grass:     [0.05, 0.014, 0.6, 1],
  shrub:     [0.03, 0.012, 1.0, 1],
  turf:      [0.018, 0.005, 0.09, 1],                   // blades about 8 cm long (turf.py)
  banner:    [0.09, 0.006, 1.5, 3],                     // cloth held at its top and bottom edges
};

// Which of them a material is, by the names vegetation.py, palms.py and turf.py give. Bark,
// litter and everything that is not a plant gets null and stands still.
export function windKind(name) {
  const n = String(name || '');
  if (/^turf_/.test(n)) return 'turf';
  if (/^banner_\d/.test(n)) return 'banner';
  if (/^crown_screwpine/.test(n)) return 'screwpine';
  if (/^crown_/.test(n)) return 'crown';
  if (/^palm_(areca|lady|macarthur)/.test(n)) return 'clump';
  if (/^palm_/.test(n)) return 'palm';
  if (/^bamboo/.test(n)) return 'bamboo';
  if (/^(shrub|plant)_grass/.test(n)) return 'grass';
  if (/^(shrub|plant)_/.test(n)) return 'shrub';
  if (/^tree_/.test(n)) return 'scan';
  return null;
}

// `windOffset`: how far a point at `p` has moved, in world metres, on a plant standing at `base`
// whose own up is `up`. It depends on the rest position only, so parts that share a place stay
// together, and it is nothing at the base, so a crown does not leave its trunk.
export const WIND_GLSL = `
uniform float uWindT;
uniform vec4 uWindKind;
float windHash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
float windNoise(vec2 p) {
  vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(windHash(i), windHash(i + vec2(1.0, 0.0)), f.x),
             mix(windHash(i + vec2(0.0, 1.0)), windHash(i + vec2(1.0, 1.0)), f.x), f.y);
}
// Gusts: a slow noise field carried downwind, so neighbouring trees do not move in step.
float windGust(vec2 xz) {
  vec2 p = xz - vec2(${WIND_TO[0].toFixed(5)}, ${WIND_TO[1].toFixed(5)}) * ${WIND_MS.toFixed(2)} * uWindT;
  return smoothstep(0.25, 0.75, windNoise(p / 35.0) * 0.7 + windNoise(p / 11.0) * 0.3);
}
vec3 windOffset(vec3 p, vec3 base, vec3 up) {
  if (uWindKind.z <= 0.0) return vec3(0.0);
  vec3 r = p - base;
  float w = uWindKind.w > 0.5 && uWindKind.w < 1.5
    ? pow(clamp(dot(r, up) / uWindKind.z, 0.0, 1.0), 2.0)
    : smoothstep(0.0, uWindKind.z, length(r));
  if (uWindKind.w > 2.5) w = sin(3.14159 * clamp(dot(r, up) / uWindKind.z, 0.0, 1.0)) * smoothstep(0.0, 0.5, length(r - dot(r, up) * up));
  vec2 to = vec2(${WIND_TO[0].toFixed(5)}, ${WIND_TO[1].toFixed(5)}), side = vec2(-to.y, to.x);
  float s = windGust(base.xz), phase = 6.2831853 * windHash(base.xz);
  float rate = 6.2831853 * 0.7 * inversesqrt(uWindKind.z) * uWindT;   // small plants swing faster
  float along = uWindKind.x * w * (0.65 * s + 0.3 * sin(rate + phase) * (0.4 + s));
  float across = uWindKind.x * w * 0.3 * (0.3 + s) * sin(1.37 * rate + 2.1 * phase);
  float small = uWindKind.y * min(2.0 * w, 1.0) * (0.4 + s)
    * sin(19.5 * uWindT + dot(p, vec3(7.1, 9.3, 8.2)) + phase);        // leaves, about 3 Hz
  vec2 h = to * along + side * (across + 0.6 * small);
  float y = small;
  // A palm's fronds also bob, each side of the head in its own time.
  if (uWindKind.w > 1.5 && uWindKind.w < 2.5) y += uWindKind.x * 0.55 * w * w * (0.4 + s)
    * sin(1.9 * rate + phase + 3.0 * atan(r.z, r.x + 1e-4));
  return vec3(h.x, y, h.y);
}
`;

// The vertex shader's part: the offset is worked out in the world and taken back through the
// placement's own turn and scale (its axes are at right angles to one another).
export const WIND_VERTEX = `
{
  mat4 windOwn = modelMatrix;
  #ifdef USE_INSTANCING
    windOwn = modelMatrix * instanceMatrix;
  #endif
  mat3 windM = mat3(windOwn);
  vec3 windMoved = windOffset((windOwn * vec4(transformed, 1.0)).xyz, windOwn[3].xyz, normalize(windM[1]));
  transformed += (windMoved * windM) / vec3(dot(windM[0], windM[0]), dot(windM[1], windM[1]), dot(windM[2], windM[2]));
}
`;

// The same sway for the page's label passes, which draw with their own materials (`P` is the
// position before the placement's matrix).
export const WIND_DEFORM = `{ vec3 transformed = P;${WIND_VERTEX}P = transformed; }`;

export const windTime = { value: 0 };
// For any other material that draws the same mesh (the label passes, the AO card pass): the
// uniforms of the material it stands in for, `m`. Zero, so still, for what does not sway.
export function windUniforms(m) {
  m.userData.windKind ||= { value: { x: 0, y: 0, z: 0, w: 0 } };
  return { uWindT: windTime, uWindKind: m.userData.windKind };
}

// ---------------------------------------------------------------- clouds
// Trade-wind cumulus. The base height, cover, size and drift are assumptions: about a third of
// the sky, and a drift a little above the surface wind.
export const CLOUD_BASE_M = 750;
export const CLOUD_TALL_M = 520;        // flat feet, and heads this high over them
export const CLOUD_COVER = 0.4;
export const CLOUD_MS = 6.0;
export const CLOUD_TILE_M = 4096;       // the field repeats after this
export const CLOUD_DIM = 0.45;          // share of the direct sun a thick cloud takes

// How far the field has drifted at `t`, metres in (x, z), wrapped so floats stay small.
export function cloudShift(t) {
  return WIND_TO.map((d) => { const s = (d * CLOUD_MS * t) % CLOUD_TILE_M; return s < 0 ? s + CLOUD_TILE_M : s; });
}

// The cloud field: tileable value noise, size x size bytes, the same every time.
export function cloudField(size = 256, seed = 11) {
  const hash = (x, y, o) => {
    let h = Math.imul(x, 374761393) ^ Math.imul(y, 668265263) ^ Math.imul(o + seed, 1274126177);
    h = Math.imul(h ^ (h >>> 13), 1103515245);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
  };
  const out = new Uint8Array(size * size);
  for (let j = 0; j < size; j++) for (let i = 0; i < size; i++) {
    let v = 0, weight = 0.5;
    for (let o = 0, cells = 7; o < 5; o++, cells *= 2, weight *= 0.55) {
      const x = i / size * cells, y = j / size * cells, ix = Math.floor(x), iy = Math.floor(y);
      let fx = x - ix, fy = y - iy;
      fx *= fx * (3 - 2 * fx); fy *= fy * (3 - 2 * fy);
      const at = (a, b) => hash((ix + a) % cells, (iy + b) % cells, o);
      v += weight * ((at(0, 0) * (1 - fx) + at(1, 0) * fx) * (1 - fy)
                     + (at(0, 1) * (1 - fx) + at(1, 1) * fx) * fy);
    }
    out[j * size + i] = Math.min(255, Math.round(v / 1.06 * 255));
  }
  return out;
}

// The field's value below which `1 - cover` of it lies: what is above it is cloud.
export function cloudEdge(field, cover = CLOUD_COVER) {
  const sorted = Uint8Array.from(field).sort();
  return sorted[Math.floor((1 - cover) * (sorted.length - 1))] / 255;
}

const SKY_VERTEX = `
attribute vec2 corner;
varying vec3 vRay;
void main() {
  vec4 v = inverse(projectionMatrix) * vec4(corner, 1.0, 1.0);
  vRay = transpose(mat3(viewMatrix)) * (v.xyz / v.w);
  gl_Position = vec4(corner, 1.0, 1.0);                  // at the far plane: behind everything
}`;

const SKY_FRAGMENT = `
uniform sampler2D uCloudMap; uniform vec2 uCloudShift; uniform float uCloudEdge;
uniform vec3 uCloudSun; uniform vec3 uSunDir; uniform float uCloudShow;
varying vec3 vRay;
const float BASE = ${CLOUD_BASE_M.toFixed(1)}, TALL = ${CLOUD_TALL_M.toFixed(1)}, TILE = ${CLOUD_TILE_M.toFixed(1)};
float level;             // of the texture: said here, since the jitter below spoils the card's own choice
// How deep inside a cloud a spot is (below 0: outside). The field says where clouds stand and how
// high they go; lumps, cut out of the same field in slices 80 m apart, make their sides round.
float depth(vec3 p, float far) {
  float h = (p.y - BASE) / TALL;
  vec2 uv = (p.xz - uCloudShift) / TILE;
  float d = textureLod(uCloudMap, uv, level - 4.0).r - uCloudEdge - 0.045 - 0.05 * h - 0.26 * h * h;
  if (d < -LUMP * 0.3) return d;
  float y = (p.y - BASE) / 80.0, i = floor(y);
  vec2 a = vec2(0.37, 0.61);
  float n = mix(textureLod(uCloudMap, uv * 5.0 + i * a, level - 1.7).r,
                textureLod(uCloudMap, uv * 5.0 + (i + 1.0) * a, level - 1.7).r, smoothstep(0.0, 1.0, y - i));
  if (far < 1.0) n += (1.0 - far) * 0.35 * (textureLod(uCloudMap, uv * 23.0 + vec2(y * 0.21, y * 0.13), level + 0.5).r - 0.5);
  return d + LUMP * (n - 0.5) * smoothstep(-0.05, 0.2, h);          // a flat foot
}
void main() {
  vec3 d = normalize(vRay);
  if (uCloudShow < 0.5 || d.y <= 0.02 || cameraPosition.y >= BASE) discard;
  float t0 = (BASE - cameraPosition.y) / d.y, ds = min(TALL / d.y, 3200.0) / STEPS;
  level = log2(t0 * 0.0014 / d.y);                                   // a pixel's own size up there
  float far = smoothstep(2500.0, 6000.0, t0);
  float jump = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
  float left = 1.0, glow = 0.0;
  for (float i = 0.0; i < STEPS; i++) {
    vec3 p = cameraPosition + d * (t0 + (i + jump) * ds);
    float in0 = depth(p, far);
    if (in0 <= 0.0) continue;
    float a = 1.0 - exp(-THICK * min(in0, 0.08) * ds), h = (p.y - BASE) / TALL;
    // What stands between the spot and the sun, and the sky's own light, which comes from above.
    float sun = exp(-7.0 * max(depth(p + uSunDir * 60.0, 1.0), 0.0) - 9.0 * max(depth(p + uSunDir * 190.0, 1.0), 0.0));
    glow += left * a * clamp(0.16 + 0.34 * h + 0.62 * sun, 0.0, 1.0);
    left *= 1.0 - a;
    if (left < 0.03) break;
  }
  float a = 1.0 - left;
  if (a <= 0.01) discard;
  vec3 colour = mix(vec3(0.5, 0.55, 0.62), vec3(3.4, 3.36, 3.28), glow / a) * uCloudSun;
  colour += uCloudSun * 0.6 * pow(max(dot(d, uSunDir), 0.0), 12.0) * left;
  // Thin towards the horizon, where the far field would repeat and shimmer.
  gl_FragColor = vec4(colour, a * smoothstep(0.02, 0.16, d.y));
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

const SHADE_HEAD = `
uniform sampler2D uCloudMap; uniform vec2 uCloudShift; uniform float uCloudEdge;
uniform vec3 uSunDir; uniform float uCloudDim;
float cloudSun(vec3 p) {
  vec2 q = p.xz + uSunDir.xz * (${CLOUD_BASE_M.toFixed(1)} - p.y) / max(uSunDir.y, 0.15);
  float n = texture2D(uCloudMap, (q - uCloudShift) / ${CLOUD_TILE_M.toFixed(1)}).r;
  return 1.0 - uCloudDim * smoothstep(uCloudEdge - 0.04, uCloudEdge + 0.10, n);
}
`;
const SHADE_LIGHT = `
#if NUM_DIR_LIGHTS > 0
{
  float open = cloudSun(cameraPosition - (vec4(vViewPosition, 0.0) * viewMatrix).xyz);
  reflectedLight.directDiffuse *= open;
  reflectedLight.directSpecular *= open;
}
#endif
`;

export async function start(ctx) {
  const { THREE, scene: group, q } = ctx;
  const root = group.parent || group;
  const field = cloudField(), edge = cloudEdge(field);
  const map = new THREE.DataTexture(field, 256, 256, THREE.RedFormat, THREE.UnsignedByteType);
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.minFilter = THREE.LinearMipmapLinearFilter; map.magFilter = THREE.LinearFilter;
  map.generateMipmaps = true; map.unpackAlignment = 1; map.needsUpdate = true;
  const clouds = {
    uCloudMap: { value: map }, uCloudShift: { value: new THREE.Vector2() }, uCloudEdge: { value: edge },
    uSunDir: { value: new THREE.Vector3(0, 1, 0) }, uCloudDim: { value: 0 },
    uCloudSun: { value: new THREE.Color(1, 1, 1) }, uCloudShow: { value: 1 },
  };
  const cloudsOn = q.get('clouds') !== '0';

  // One triangle over the screen. Its `position` is all zeros, so that a pass which draws the
  // scene in a material of its own (ambient occlusion) draws nothing of it.
  const tri = new THREE.BufferGeometry();
  tri.setAttribute('position', new THREE.BufferAttribute(new Float32Array(9), 3));
  tri.setAttribute('corner', new THREE.BufferAttribute(new Float32Array([-1, -1, 3, -1, -1, 3]), 2));
  const sheet = new THREE.Mesh(tri, new THREE.ShaderMaterial({ uniforms: clouds, vertexShader: SKY_VERTEX,
    fragmentShader: SKY_FRAGMENT, defines: { STEPS: matchMedia('(pointer: coarse)').matches ? '28.0' : '48.0', LUMP: '0.5', THICK: '0.22' }, transparent: true, depthWrite: false }));
  sheet.name = 'wind_clouds'; sheet.frustumCulled = false; sheet.renderOrder = -10;
  group.add(sheet);

  // The sun and the sky as the page has them set: read as the picture is drawn, so a change of
  // hour or of weather shows even while the clock is held.
  let sun = null, sky = null;
  for (const o of root.children) { if (o.isDirectionalLight) sun = o; if (o.isSky) sky = o; }
  const overcast = () => (root.environmentIntensity ?? 0) > 0.5;   // the page's overcast sets 0.75
  const weather = () => {
    if (sky) clouds.uSunDir.value.copy(sky.material.uniforms.sunPosition.value).normalize();
    const clear = cloudsOn && !overcast();
    clouds.uCloudDim.value = clear ? CLOUD_DIM : 0;
    if (sun) clouds.uCloudSun.value.copy(sun.color).multiplyScalar(sun.intensity * 0.085);
    return clear;
  };
  // The label passes and looks paint a flat background: no cloud belongs in them.
  sheet.onBeforeRender = () => { clouds.uCloudShow.value = weather() && !root.background ? 1 : 0; };

  const depths = new Map();
  const swayed = (mat, kind) => {
    const u = windUniforms(mat);
    Object.assign(u.uWindKind.value, { x: KINDS[kind][0], y: KINDS[kind][1], z: KINDS[kind][2], w: KINDS[kind][3] });
    return u;
  };
  const sway = (shader, u) => {
    Object.assign(shader.uniforms, u);
    shader.vertexShader = WIND_GLSL + shader.vertexShader.replace('#include <begin_vertex>',
      '#include <begin_vertex>' + WIND_VERTEX);
  };
  // Chained onto whatever the page has already done to the material (leaves, bounced light).
  const patch = (mat) => {
    if (!mat || !mat.isMeshStandardMaterial || mat.userData.wind) return;
    mat.userData.wind = true;
    const kind = windKind(mat.name), was = mat.onBeforeCompile, key = mat.customProgramCacheKey();
    const u = kind ? swayed(mat, kind) : null;
    mat.onBeforeCompile = (s, r) => {
      was.call(mat, s, r);
      if (u) sway(s, u);
      Object.assign(s.uniforms, clouds);
      s.fragmentShader = SHADE_HEAD + s.fragmentShader.replace('#include <aomap_fragment>',
        SHADE_LIGHT + '#include <aomap_fragment>');
    };
    mat.customProgramCacheKey = () => `wind-${u ? 1 : 0}-${key}`;
    mat.needsUpdate = true;
  };
  // A shadow is drawn with a material of its own, which has to move with the leaves.
  const depthFor = (mat) => {
    if (!depths.has(mat.uuid)) {
      const d = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking, map: mat.map,
        alphaTest: mat.alphaTest, side: THREE.DoubleSide });
      const u = windUniforms(mat);
      d.onBeforeCompile = (s) => sway(s, u);
      d.customProgramCacheKey = () => 'wind-depth';
      depths.set(mat.uuid, d);
    }
    return depths.get(mat.uuid);
  };
  const dress = () => root.traverse((o) => {
    if (!o.isMesh || o === sheet) return;
    const mat = o.userData.real || o.material;           // a label look may be showing
    if (Array.isArray(mat)) { mat.forEach(patch); return; }
    patch(mat);
    if (!(mat.userData.windKind?.value.z > 0)) return;
    o.userData.deform = { head: WIND_GLSL, body: WIND_DEFORM, uniforms: windUniforms(mat), defines: {}, key: 'wind' };
    if (o.castShadow) o.customDepthMaterial = depthFor(mat);
  });

  let dressed = false;
  return {
    update(t) {
      // The first call comes once every module has added what it has.
      if (!dressed) { dress(); dressed = true; }
      windTime.value = t;
      clouds.uCloudShift.value.set(...cloudShift(t));
      weather();
    },
  };
}
