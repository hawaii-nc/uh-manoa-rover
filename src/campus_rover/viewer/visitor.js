// The page for people who only want to look round: a title over a picture of the campus while it
// loads, a tour, a list of places, a map and the time of day. `explorer.html` starts it when
// `data.json` has a `visitor` block (`visitor.py`); the tools for checking the map stay out.
const CSS = `
body.visitor { --deep:#0b3a2c; --leaf:#14603f; --hot:#d9432f; --ink:#10201a; --soft:#4c5f57; --rule:#d9e0dc;
  color:var(--ink); font:16px/1.5 "Figtree", system-ui, -apple-system, "Segoe UI", sans-serif; background:var(--deep); }
body.visitor > #top, body.visitor > #side, body.visitor > #mini, body.visitor > #ask, body.visitor > #hud,
body.visitor > #pad, body.visitor > #help { display:none !important; }
.v button { font:inherit; font-weight:600; border:0; border-radius:10px; min-height:44px; padding:0 16px; cursor:pointer;
  background:#fff; color:var(--ink); }
.v button:hover { background:#eaf1ed; }
.v button:focus-visible, .v input:focus-visible, #v-map canvas:focus-visible { outline:3px solid #ffd166; outline-offset:2px; }
.v button[aria-pressed="true"] { background:var(--leaf); color:#fff; }
.v [hidden] { display:none !important; }
#v-title { position:fixed; inset:0; z-index:10; display:grid; align-items:end; background:var(--deep) center/cover no-repeat;
  transition:opacity .7s, visibility .7s; color:#fff; overflow:auto; }
#v-title.gone { opacity:0; visibility:hidden; }
#v-title .words { padding:clamp(20px,5vw,72px); padding-top:38vh; max-width:none;
  background:linear-gradient(to top, #06231af2 0 34%, #06231ab0 62%, #06231a00); }
#v-title h1 { margin:0; font-size:clamp(38px,6.4vw,76px); line-height:1.02; font-weight:800; letter-spacing:-.02em; text-wrap:balance; }
#v-title p { margin:14px 0 0; max-width:38em; font-size:clamp(17px,1.6vw,20px); }
#v-title .go { display:flex; flex-wrap:wrap; gap:12px; align-items:center; margin-top:26px; min-height:54px; }
#v-title .go button { min-height:54px; padding:0 26px; font-size:18px; }
#v-title .go .first { background:var(--hot); color:#fff; } #v-title .go .first:hover { background:#c23522; }
#v-title .fine { font-size:14px; color:#d5e4dc; }
#v-bar { flex:0 1 360px; height:10px; border-radius:9px; background:#ffffff38; overflow:hidden; }
#v-bar i { display:block; height:100%; width:0; background:#ffd166; transition:width .3s; }
#v-dock { position:fixed; left:50%; bottom:max(14px, env(safe-area-inset-bottom)); transform:translateX(-50%); z-index:5;
  display:flex; gap:4px; padding:6px; background:#fff; border-radius:16px; box-shadow:0 6px 28px #0b3a2c59; max-width:calc(100vw - 24px); }
#v-dock button { background:transparent; } #v-dock button:hover { background:#eaf1ed; }
#v-dock button[aria-pressed="true"] { background:var(--leaf); color:#fff; }
#v-card { position:fixed; left:clamp(12px,2vw,28px); bottom:92px; z-index:4; width:min(420px, calc(100vw - 24px)); padding:18px 20px 16px;
  background:#fff; border-radius:16px; box-shadow:0 6px 28px #0b3a2c59; }
#v-card h2 { margin:0; font-size:25px; line-height:1.12; font-weight:800; letter-spacing:-.01em; padding-right:36px; }
#v-card p { margin:8px 0 0; } #v-card .row { display:flex; flex-wrap:wrap; gap:8px; margin:14px 0 0; }
#v-card .row button { background:#e8f0ec; } #v-card .row .main { background:var(--leaf); color:#fff; }
#v-card .fine, #v-side .fine, #v-side .from { font-size:14px; color:var(--soft); }
#v-card a, #v-side a { color:var(--leaf); }
.v .x { position:absolute; right:8px; top:8px; min-height:40px; width:40px; padding:0; font-size:22px; font-weight:400; background:transparent; }
#v-left { height:4px; margin:14px -20px -16px; background:#e2eae6; border-radius:0 0 16px 16px; overflow:hidden; }
#v-left i { display:block; height:100%; width:0; background:var(--hot); }
#v-side { position:fixed; right:clamp(12px,2vw,28px); top:clamp(12px,2vw,28px); bottom:92px; z-index:6; width:min(400px, calc(100vw - 24px));
  background:#fff; border-radius:16px; box-shadow:0 6px 28px #0b3a2c59; display:flex; flex-direction:column; overflow:hidden; }
#v-side h2 { margin:0; padding:16px 56px 10px 20px; font-size:22px; font-weight:800; }
#v-side h3 { margin:18px 20px 4px; font-size:16px; } #v-side .in { overflow:auto; flex:1; padding-bottom:16px; }
#v-side .in > p { margin:6px 20px; }
#v-side input[type=search] { font:inherit; margin:0 20px 10px; padding:0 14px; min-height:44px; border:1px solid var(--rule); border-radius:10px; background:#fff; color:inherit; }
#v-side .place { display:block; width:100%; text-align:start; padding:9px 20px; border-radius:0; font-weight:600; min-height:44px; }
#v-side .place small { display:block; font-size:14px; font-weight:400; color:var(--soft); }
#v-side .place i { display:inline-block; width:12px; height:12px; border-radius:50%; margin-right:9px; }
#v-map { position:fixed; inset:0; z-index:7; background:#06231acc; display:grid; place-items:center; padding:12px; }
#v-map .sheet { position:relative; background:#fff; border-radius:16px; padding:14px; max-width:100%; }
#v-map canvas { display:block; border-radius:10px; cursor:pointer; touch-action:manipulation; max-width:100%; } #v-map p { margin:0 44px 10px 4px; font-weight:600; }
#v-here { position:fixed; left:clamp(12px,2vw,28px); top:clamp(12px,2vw,28px); z-index:3; color:#fff; font-weight:700; text-shadow:0 1px 5px #04170fd9; pointer-events:none; }
#v-here span { display:block; font-weight:500; font-size:15px; }
#v-time { position:fixed; left:50%; bottom:84px; transform:translateX(-50%); z-index:6; background:#fff; border-radius:16px; padding:12px 18px;
  box-shadow:0 6px 28px #0b3a2c59; width:min(380px, calc(100vw - 24px)); }
#v-time label, #v-time .name { display:flex; justify-content:space-between; font-weight:600; } #v-time input { width:100%; accent-color:var(--hot); min-height:36px; }
#v-time .set { display:flex; gap:4px; margin:6px 0 4px; padding:4px; border-radius:12px; background:#e8f0ec; }
#v-time .set button { flex:1 1 0; background:transparent; padding:0 8px; } #v-time .set button[aria-pressed="true"] { background:var(--leaf); }
#v-time .fine { margin:0 0 4px; font-size:14px; color:var(--soft); } #v-time .small { display:none; }
#v-stick { position:fixed; right:20px; bottom:98px; z-index:4; width:124px; height:124px; border-radius:50%; background:#ffffff52; border:2px solid #ffffffb8; touch-action:none; }
#v-stick i { position:absolute; left:37px; top:37px; width:46px; height:46px; border-radius:50%; background:#fff; box-shadow:0 2px 8px #0005; }
#v-names { position:fixed; inset:0; z-index:2; pointer-events:none; overflow:hidden; }
#v-names b { position:absolute; left:0; top:0; white-space:nowrap; font-size:14px; font-weight:700; color:#fff; padding:3px 9px; border-radius:7px; background:#0b3a2ccc; }
@media (max-width:640px) {
  #v-title .words { padding-top:30vh; } #v-title .go button { flex:1 1 100%; } #v-bar { flex:1 1 100%; }
  #v-dock { left:8px; right:8px; transform:none; justify-content:space-between; gap:0; max-width:none; }
  #v-dock button { padding:0 7px; font-size:15px; flex:1 1 auto; }
  #v-dock #d-sound, #v-dock #d-about { display:none; } #v-time .small { display:flex; gap:8px; margin-top:12px; } #v-time .small button { flex:1 1 0; background:#e8f0ec; }
  #v-time .small button[aria-pressed="true"] { background:var(--leaf); }
  #v-card { bottom:84px; padding:14px 16px 12px; } #v-card h2 { font-size:21px; } #v-card p { font-size:15px; } #v-left { margin:12px -16px -12px; }
  #v-side { top:auto; height:66vh; bottom:80px; }
  body.v-card-up #v-stick { bottom:auto; top:42vh; }
}
@media (prefers-reduced-motion: reduce) { #v-title { transition:none; } }
`;
const HOLD_S = 9, NAMES = 16;

export function boot(v, $) {
  // Before anything is loaded: the title, its picture and how far the download has come.
  document.body.classList.add('visitor');
  document.title = v.title;
  const font = document.createElement('link');
  font.rel = 'stylesheet'; font.href = 'https://fonts.googleapis.com/css2?family=Figtree:wght@400;500;600;700;800&display=swap';
  const css = document.createElement('style'); css.textContent = CSS;
  document.head.append(font, css);
  const el = document.createElement('div'); el.className = 'v';
  el.innerHTML = `<section id="v-title"><div class="words"><h1></h1><p class="lead"></p>
    <div class="go"><div id="v-bar" role="progressbar" aria-label="Loading"><i></i></div><span id="v-load">Loading the campus</span>
    <button id="v-tour" class="first" hidden>Take the tour</button><button id="v-walk" hidden>Walk around</button></div>
    <p class="fine"></p></div></section>`;
  document.body.append(el);
  el.querySelector('h1').textContent = v.title;
  el.querySelector('.lead').textContent = v.intro;
  el.querySelector('.fine').textContent = v.note;
  if (v.poster) $('v-title').style.backgroundImage = `url("${v.poster}")`;
  $('loading').style.display = 'none';
  return (share, text) => {
    $('v-bar').firstChild.style.width = `${Math.round(share * 100)}%`;
    $('v-load').textContent = text;
  };
}

export function start(ctx) {
  const { THREE, D, $, state, camera, orbit, canvas, setMode, stand, groundAt, buildingAt, setTime, keys, look, playRoute, setRay, ray, meshes, crowd, picture } = ctx;
  const v = D.visitor, box = document.querySelector('.v'), still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const touch = matchMedia('(pointer: coarse)').matches;
  const text = (tag, words, cls) => { const e = document.createElement(tag); e.textContent = words; if (cls) e.className = cls; return e; };
  const button = (words, run, cls) => { const b = text('button', words, cls); b.onclick = run; return b; };
  const names = new Map(D.buildings.map((b) => [b.id, b]));

  const ui = document.createElement('div'); ui.className = 'v'; ui.hidden = true;
  ui.innerHTML = `<div id="v-names"></div><div id="v-here"></div><div id="v-card" hidden></div>
    <div id="v-time" hidden><label for="v-hour">Time of day <output id="v-clock"></output></label>
      <input id="v-hour" type="range" min="6.5" max="18.25" step="0.25" value="9.25">
      <div id="v-picture"><p class="name" id="v-pic" style="margin:8px 0 0">Picture</p><div class="set" role="group" aria-labelledby="v-pic"></div><p class="fine"></p></div>
      <div class="small"><button id="o-sound" hidden>Sound</button><button id="o-about">About this map</button></div></div>
    <aside id="v-side" hidden></aside>
    <div id="v-map" hidden><div class="sheet"><p>Pick a place to go there. The coloured lines are the rover's routes.</p><button class="x" aria-label="Close the map">×</button><canvas tabindex="0"></canvas></div></div>
    <div id="v-stick" hidden aria-hidden="true"><i></i></div>
    <nav id="v-dock" aria-label="Look round"><button id="d-tour">Tour</button><button id="d-walk">Walk</button><button id="d-fly">Fly</button>
      <button id="d-places">Places</button><button id="d-map">Map</button><button id="d-crowd" title="People, on or off (P)">Crowd</button><button id="d-time">Options</button><button id="d-sound" hidden>Sound</button><button id="d-about">About</button></nav>`;
  document.body.append(ui);

  // ---- where a place is seen from
  const UP = new THREE.Vector3(0, 1, 0), turn = new THREE.Matrix4();
  const aim = (from, at) => new THREE.Quaternion().setFromRotationMatrix(turn.lookAt(from, at, UP));
  const views = v.places.map((p) => {
    const g = groundAt(p.x, p.z), foot = g ? g.y : 0;
    const pos = new THREE.Vector3(p.x, foot + p.eye, p.z), at = new THREE.Vector3(p.tx, foot + p.up, p.tz);
    return { pos, at, turn: aim(pos, at), foot };
  });

  // ---- the tour
  let stop = -1, touring = false, held = 0, flight = null, paused = false;
  const ease = (t) => t * t * t * (t * (6 * t - 15) + 10), smooth = (t) => t * t * (3 - 2 * t);
  function flyTo(i, tour) {
    stop = (i + views.length) % views.length; touring = tour; held = 0; paused = false;
    const to = views[stop], from = camera.position.clone(), far = Math.hypot(to.pos.x - from.x, to.pos.z - from.z);
    setMode('tour');
    const rise = far < 12 ? 0 : Math.min(70, 16 + far * 0.2), high = Math.max(from.y, to.pos.y) + rise;
    const mid = from.clone().lerp(to.pos, 0.5).setY(high);
    flight = { from, q: camera.quaternion.clone(), to, t: 0, high, rise,
      mid: aim(mid, to.at.clone().lerp(mid, 0.1).setY(to.at.y)), long: still || far < 0.5 ? 0.01 : Math.max(2.6, Math.min(9, 2.6 + far / 55)) };
    card(); sheets();
  }
  function step(dt) {
    if (flight) {
      const f = flight; f.t = Math.min(1, f.t + dt / f.long);
      const s = ease(f.t), base = f.from.y + (f.to.pos.y - f.from.y) * s;
      camera.position.lerpVectors(f.from, f.to.pos, s);
      camera.position.y = base + (f.high - Math.max(f.from.y, f.to.pos.y)) * Math.sin(Math.PI * s) ** (f.rise ? 0.8 : 1);
      if (f.rise && f.t < 0.5) camera.quaternion.slerpQuaternions(f.q, f.mid, smooth(f.t * 2));
      else camera.quaternion.slerpQuaternions(f.rise ? f.mid : f.q, f.to.turn, smooth(f.rise ? f.t * 2 - 1 : f.t));
      if (f.t >= 1) { flight = null; settle(); }
      return;
    }
    if (!touring || paused) return;
    held += dt;
    if (!still) {           // a slow drift in, so that a stop is not a photograph
      const to = views[stop], go = Math.min(1, held / HOLD_S) * Math.min(3, to.pos.distanceTo(to.at) * 0.08);
      camera.position.copy(to.pos).addScaledVector(to.at.clone().sub(to.pos).setY(0).normalize(), go);
      camera.quaternion.copy(aim(camera.position, to.at)); settle();
    }
    const left = $('v-left'); if (left) left.firstChild.style.width = `${Math.min(100, held / HOLD_S * 100)}%`;
    if (held >= HOLD_S) flyTo(stop + 1, true);
  }
  function settle() {
    const e = new THREE.Euler().setFromQuaternion(camera.quaternion, 'YXZ'), g = groundAt(camera.position.x, camera.position.z);
    Object.assign(state, { x: camera.position.x, z: camera.position.z, yaw: e.y, pitch: e.x, foot: g ? g.y : 0 });
  }
  function walkHere() {
    touring = false; flight = null;
    if (state.mode === 'tour') { settle(); setMode('person'); if (!stand(state.x, state.z, state.yaw, state.pitch)) setMode('fly'); }
    else if (state.mode !== 'person') setMode('person');
    card(); sheets();
  }
  function flyHere() { touring = false; flight = null; if (state.mode === 'tour') settle(); setMode('fly'); hide('v-card'); sheets(); }

  // ---- the card with a place's words
  function hide(id) { $(id).hidden = true; if (id === 'v-card') document.body.classList.remove('v-card-up'); }
  function show(...parts) {
    const c = $('v-card'), x = button('×', () => { touring = false; hide('v-card'); if (state.mode === 'tour') walkHere(); hide('v-card'); }, 'x');
    x.setAttribute('aria-label', 'Close'); c.replaceChildren(x, ...parts); c.hidden = false; document.body.classList.add('v-card-up');
  }
  function row(...b) { const r = document.createElement('div'); r.className = 'row'; r.append(...b); return r; }
  function card() {
    if (stop < 0 || (state.mode !== 'tour' && !touring)) { if (state.mode !== 'tour') hide('v-card'); return; }
    const p = v.places[stop];
    const parts = [text('h2', p.name), text('p', p.line)];
    if (touring) {
      parts.push(row(button('Next', () => flyTo(stop + 1, true), 'main'), button(paused ? 'Go on' : 'Pause', () => { paused = !paused; card(); }), button('Walk here', walkHere)));
      const left = document.createElement('div'); left.id = 'v-left'; left.append(document.createElement('i')); parts.push(left);
    } else parts.push(row(button('Walk here', walkHere, 'main'), button('Next place', () => flyTo(stop + 1, false))));
    show(...parts);
  }
  function tell(b) {        // a building somebody clicked
    const i = v.places.findIndex((p) => p.building === b.id), p = v.places[i];
    const facts = [b.year && `Built ${b.year}`, b.height_m && `${Math.round(b.height_m)} m tall`].filter(Boolean).join(' · ');
    const parts = [text('h2', b.name)];
    if (p) parts.push(text('p', p.line));
    if (facts) parts.push(text('p', facts, 'fine'));
    if (p) parts.push(row(button('Best view', () => flyTo(i, false), 'main')));
    show(...parts);
  }
  function pick(e) {
    if (state.mode === 'tour') return;
    setRay(e); const h = ray.intersectObjects(meshes.filter((m) => m.visible), false)[0];
    const b = h && buildingAt(h.point.x, h.point.z, 0.6);
    if (b && b.name) tell(b); else hide('v-card');
  }

  // ---- lists at the side
  let side = null;
  function openSide(which) {
    side = side === which ? null : which; const s = $('v-side'); s.hidden = !side; hide('v-time'); $('v-map').hidden = true;
    if (!side) return sheets();
    const x = button('×', () => openSide(side), 'x'); x.setAttribute('aria-label', 'Close');
    const inner = document.createElement('div'); inner.className = 'in';
    if (side === 'places') {
      const find = document.createElement('input'); find.type = 'search'; find.id = 'v-find'; find.placeholder = 'Find a building';
      find.setAttribute('aria-label', 'Find a building');
      const list = () => {
        const term = find.value.trim().toLowerCase().replace(/[ʻ'`]/g, ''), plain = (t) => t.toLowerCase().normalize('NFD').replace(/[\u0300-\u036fʻ'`]/g, '');
        const rows = v.places.map((p, i) => [p, i]).filter(([p]) => plain(p.name).includes(term)).map(([p, i]) => {
          const b = button(p.name, () => { openSide(side); flyTo(i, false); }, 'place'); return b; });
        const rest = D.buildings.filter((b) => b.name && !v.places.some((p) => p.building === b.id) && plain(`${b.name} ${b.abbrev || ''}`).includes(term))
          .sort((a, b) => a.name.localeCompare(b.name)).map((b) => button(b.name, () => { openSide(side); above(b); }, 'place'));
        inner.replaceChildren();
        if (rows.length) inner.append(...rows);
        if (!term && Object.keys(D.routes).length) {
          inner.append(text('h3', 'Ride along with the rover'), text('p', v.rover, 'fine'));
          for (const [k, r] of Object.entries(D.routes)) {
            if (r.alternate_of || r.branch_of) continue;
            const b = button('', () => { openSide(side); touring = false; flight = null; playRoute(k); hide('v-card'); sheets(); }, 'place'), dot = document.createElement('i');
            dot.style.background = r.color; b.append(dot, r.label.replace(/^\w+: /, '')); inner.append(b);
          }
        }
        if (rest.length) inner.append(text('h3', 'All buildings'), ...rest);
        if (!rows.length && !rest.length) inner.append(text('p', 'No building by that name on this map.'));
      };
      find.oninput = list; list(); s.replaceChildren(text('h2', 'Places'), x, find, inner);
    } else {
      inner.append(...v.about.map((t) => text('p', t)), text('h3', 'How to move'),
        ...(touch ? ['Drag to look round. The round pad at the right walks.', 'In Fly, one finger turns, two fingers move and zoom. Double-tap the ground to stand there.']
          : ['Walk: W A S D or the arrow keys, drag to look, Shift to run.', 'Fly: drag to turn, right-drag to move, scroll to zoom. Double-click the ground to stand there.', 'Click a building for its name.']).concat('Crowd takes the people off the campus and puts them back. Options has the time of day and, if it runs slowly, a smoother picture.').map((t) => text('p', t)),
        text('h3', 'Made from'), ...v.credits.map((c) => text('p', c, 'from')));
      s.replaceChildren(text('h2', v.title), x, inner);
    }
    sheets();
  }
  function above(b) {
    touring = false; flight = null; stop = -1; setMode('fly');
    const g = groundAt(b.pos[0], b.pos[2]), y = (g ? g.y : b.pos[1]), wide = Math.max(38, Math.sqrt(b.footprint_m2) * 1.25);
    orbit.target.set(b.pos[0], y + b.height_m * 0.4, b.pos[2]);
    camera.position.set(b.pos[0] + wide * 0.75, y + wide * 0.62 + b.height_m * 0.4, b.pos[2] + wide * 0.9); orbit.update(); tell(b); sheets();
  }

  // ---- the map
  const map = $('v-map').querySelector('canvas'), m = map.getContext('2d'); let fit = null;
  function drawMap() {
    const [x0, y0, x1, y1] = D.bbox, ox = D.origin[0], oy = D.origin[1], w = x1 - x0, h = y1 - y0;
    const s = Math.min((innerWidth - 56) / w, (innerHeight - 110) / h, 1.35), r = Math.min(devicePixelRatio, 2);
    fit = { s, x0: x0 - ox, z0: oy - y1 }; map.width = w * s * r; map.height = h * s * r; map.style.width = `${w * s}px`; map.style.height = `${h * s}px`;
    m.setTransform(r, 0, 0, r, 0, 0); const P = (x, z) => [(x - fit.x0) * s, (z - fit.z0) * s];
    m.fillStyle = '#dcebd9'; m.fillRect(0, 0, w * s, h * s);
    m.strokeStyle = '#fff'; m.lineCap = 'round'; m.lineWidth = Math.max(1.2, 3 * s); m.beginPath();
    for (const [ax, az, bx, bz] of v.paths) { m.moveTo(...P(ax, az)); m.lineTo(...P(bx, bz)); } m.stroke();
    for (const b of D.buildings) {
      m.fillStyle = b.name ? '#8fa79b' : '#c3cfc8'; m.beginPath();
      b.ring.forEach(([x, z], i) => (i ? m.lineTo(...P(x, z)) : m.moveTo(...P(x, z)))); m.closePath(); m.fill();
    }
    m.lineWidth = 3;
    for (const t of Object.values(D.routes)) for (const leg of t.legs) {
      if (leg.pts.length < 2 || t.alternate_of || t.branch_of) continue;
      m.strokeStyle = t.color; m.beginPath(); leg.pts.forEach((p, i) => (i ? m.lineTo(...P(p[0], p[2])) : m.moveTo(...P(p[0], p[2])))); m.stroke();
    }
    m.font = `600 ${innerWidth < 640 ? 11 : 13}px Figtree, system-ui, sans-serif`; m.textBaseline = 'middle';
    const taken = v.places.map((p) => P(p.mx, p.mz)).map(([x, y]) => [x - 5, y - 5, x + 5, y + 5]);
    for (const p of v.places) {
      const [x, y] = P(p.mx, p.mz); m.fillStyle = '#d9432f'; m.beginPath(); m.arc(x, y, 5, 0, 7); m.fill();
      const wide = m.measureText(p.name).width;
      const spot = [[x + 9, y], [x - 9 - wide, y], [x - wide / 2, y - 14], [x - wide / 2, y + 15]].map(([l, t]) => [l, t - 8, l + wide, t + 8])
        .find((q) => q[0] > 2 && q[2] < w * s - 2 && !taken.some((t) => t[0] < q[2] && q[0] < t[2] && t[1] < q[3] && q[1] < t[3]));
      if (!spot) continue;
      taken.push(spot); m.lineWidth = 4; m.strokeStyle = '#fff'; m.lineJoin = 'round';
      m.strokeText(p.name, spot[0], spot[1] + 8); m.fillStyle = '#10201a'; m.fillText(p.name, spot[0], spot[1] + 8);
    }
    const d = new THREE.Vector3(); camera.getWorldDirection(d); const [x, y] = P(camera.position.x, camera.position.z);
    m.save(); m.translate(x, y); m.rotate(Math.atan2(d.x, -d.z)); m.fillStyle = '#0b3a2c'; m.strokeStyle = '#fff'; m.lineWidth = 2;
    m.beginPath(); m.moveTo(0, -13); m.lineTo(8, 9); m.lineTo(0, 4); m.lineTo(-8, 9); m.closePath(); m.fill(); m.stroke(); m.restore();
  }
  map.onclick = (e) => {
    const r = map.getBoundingClientRect(), x = (e.clientX - r.left) / fit.s + fit.x0, z = (e.clientY - r.top) / fit.s + fit.z0;
    const near = v.places.map((p, i) => [Math.hypot(p.mx - x, p.mz - z) * fit.s, i]).sort((a, b) => a[0] - b[0])[0];
    $('v-map').hidden = true; sheets();
    if (near && near[0] < 16) return flyTo(near[1], false);
    touring = false; flight = null; hide('v-card');
    const b = buildingAt(x, z, 0); if (b && b.name) return above(b);
    if (state.mode !== 'person') { settle(); setMode('person'); } stand(x, z, state.yaw, 0); sheets();
  };
  $('v-map').querySelector('.x').onclick = () => { $('v-map').hidden = true; sheets(); };
  $('v-map').onclick = (e) => { if (e.target === $('v-map')) { $('v-map').hidden = true; sheets(); } };

  // ---- the time of day
  const clock = (h) => `${((Math.floor(h) + 11) % 12) + 1}:${String(Math.round((h % 1) * 60)).padStart(2, '0')} ${h < 12 ? 'am' : 'pm'}`;
  const hour = $('v-hour'); let later = 0; $('v-clock').textContent = clock(+hour.value);
  hour.oninput = () => { $('v-clock').textContent = clock(+hour.value); clearTimeout(later); later = setTimeout(() => setTime(+hour.value), 120); };

  // ---- walking with a thumb
  const stick = $('v-stick'), knob = stick.firstChild;
  const push = (e) => {
    const r = stick.getBoundingClientRect(); let x = (e.clientX - r.left) / r.width * 2 - 1, y = (e.clientY - r.top) / r.height * 2 - 1;
    const far = Math.hypot(x, y); if (far > 1) { x /= far; y /= far; }
    knob.style.transform = `translate(${x * 38}px, ${y * 38}px)`;
    for (const [k, on] of [['w', y < -0.3], ['s', y > 0.3], ['a', x < -0.45], ['d', x > 0.45], ['shift', far > 0.92]]) on ? keys.add(k) : keys.delete(k);
  };
  const let_go = () => { knob.style.transform = ''; for (const k of ['w', 's', 'a', 'd', 'shift']) keys.delete(k); };
  stick.onpointerdown = (e) => { stick.setPointerCapture(e.pointerId); push(e); }; stick.onpointermove = (e) => { if (stick.hasPointerCapture(e.pointerId)) push(e); };
  stick.onpointerup = stick.onpointercancel = let_go;

  // ---- the row of buttons
  function sheets() {
    const press = (id, on) => $(id).setAttribute('aria-pressed', !!on);
    press('d-tour', touring); press('d-walk', state.mode === 'person'); press('d-fly', state.mode === 'fly');
    press('d-places', side === 'places'); press('d-about', side === 'about'); press('d-map', !$('v-map').hidden); press('d-time', !$('v-time').hidden); press('d-crowd', crowd.on);
    stick.hidden = !(touch && state.mode === 'person'); if (stick.hidden) let_go();
  }
  $('d-tour').onclick = () => { if (side) openSide(side); if (touring) walkHere(); else flyTo(Math.max(0, stop), true); };
  $('d-walk').onclick = () => { if (side) openSide(side); walkHere(); hide('v-card'); };
  $('d-fly').onclick = () => { if (side) openSide(side); flyHere(); };
  $('d-places').onclick = () => openSide('places'); $('d-about').onclick = () => openSide('about');
  $('d-map').onclick = () => { if (side) openSide(side); hide('v-time'); $('v-map').hidden = false; drawMap(); sheets(); };
  $('d-time').onclick = () => { $('v-time').hidden = !$('v-time').hidden; if (side) openSide(side); sheets(); };
  $('d-crowd').onclick = () => { crowd.use(!crowd.on); sheets(); };
  $('o-about').onclick = () => { hide('v-time'); openSide('about'); };
  const heard = $('sound'), sounds = [$('d-sound'), $('o-sound')];
  if (heard && !heard.hidden) for (const b of sounds) {
    b.hidden = false; b.setAttribute('aria-pressed', heard.getAttribute('aria-pressed'));
    b.onclick = () => { heard.click(); for (const s of sounds) s.setAttribute('aria-pressed', heard.getAttribute('aria-pressed')); };
  }
  const KINDS = { auto: ['Auto', 'Finds what this device can keep up with.'], smooth: ['Smooth', 'Fewer pixels and simpler shadows, for a slower device.'], sharp: ['Sharp', 'Everything on. Wants a good graphics card.'] };
  if (picture.kinds) {
    const set = $('v-picture').querySelector('.set'), words = $('v-picture').querySelector('.fine');
    const mark = () => { [...set.children].forEach((b, i) => b.setAttribute('aria-pressed', picture.kinds[i] === picture.kind)); words.textContent = KINDS[picture.kind][1]; };
    for (const k of picture.kinds) set.append(button(KINDS[k][0], () => { picture.use(k); mark(); }));
    mark();
  } else $('v-picture').hidden = true;
  addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { $('v-map').hidden = true; hide('v-time'); if (side) openSide(side); sheets(); }
    if (e.key.toLowerCase() === 'p' && !e.ctrlKey && !e.metaKey && !/INPUT/.test(document.activeElement?.tagName || '')) $('d-crowd').click();
    if (state.mode === 'tour' && ['w', 'a', 's', 'd', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright'].includes(e.key.toLowerCase()) && !/INPUT/.test(document.activeElement?.tagName || '')) walkHere();
  });
  canvas.addEventListener('pointermove', (e) => { if (e.buttons && state.mode === 'tour' && !flight) walkHere(); });
  addEventListener('resize', () => { if (!$('v-map').hidden) drawMap(); });

  // ---- names over the buildings from above, and where one stands on foot
  const tags = Array.from({ length: NAMES }, () => { const b = document.createElement('b'); b.hidden = true; $('v-names').append(b); return b; });
  const p3 = new THREE.Vector3(), named = D.buildings.filter((b) => b.name && b.footprint_m2 > 350);
  function hud() {
    const fly = state.mode === 'fly', seen = [];
    if (fly) for (const b of named) {
      p3.set(b.pos[0], b.pos[1] + b.height_m * 0.5 + 3, b.pos[2]); const far = p3.distanceTo(camera.position); p3.project(camera);
      if (p3.z < 1 && Math.abs(p3.x) < 0.94 && Math.abs(p3.y) < 0.9 && far < 520) seen.push([far, (p3.x + 1) / 2 * innerWidth, (1 - p3.y) / 2 * innerHeight, b.name]);
    }
    seen.sort((a, b) => a[0] - b[0]); const put = [];
    for (const [, x, y, name] of seen) {
      const half = name.length * 4.2 + 10; if (put.length >= NAMES || put.some((q) => Math.abs(q[0] - x) < q[2] + half && Math.abs(q[1] - y) < 28)) continue;
      put.push([x, y, half, name]);
    }
    tags.forEach((t, i) => { const q = put[i]; t.hidden = !q; if (q) { if (t.textContent !== q[3]) t.textContent = q[3]; t.style.transform = `translate(${q[0].toFixed(0)}px, ${q[1].toFixed(0)}px) translate(-50%, -50%)`; } });
    const here = $('v-here'); let word = '', under = '';
    if (state.mode === 'person' || state.mode === 'rover') {
      let best = null;
      for (const b of named) {
        const dx = b.pos[0] - state.x, dz = b.pos[2] - state.z, far = Math.hypot(dx, dz) - Math.sqrt(b.footprint_m2) / 2;
        const ahead = (-Math.sin(state.yaw) * dx - Math.cos(state.yaw) * dz) / (Math.hypot(dx, dz) || 1); const cost = far + (1 - ahead) * 30;
        if (far < 70 && ahead > 0.3 && (!best || cost < best[0])) best = [cost, b.name];
      }
      word = best ? best[1] : ''; under = state.mode === 'rover' ? "The rover's view, 0.7 m off the ground" : '';
    }
    if (here.dataset.w !== word + under) { here.dataset.w = word + under; here.replaceChildren(word, text('span', under)); }
  }

  // ---- open the doors
  const enter = (run) => { $('v-title').classList.add('gone'); ui.hidden = false; canvas.focus({ preventScroll: true }); run(); sheets(); };
  const first = views[0]; setMode('tour'); camera.position.copy(first.pos); camera.quaternion.copy(first.turn); settle();
  $('v-bar').hidden = $('v-load').hidden = true; $('v-tour').hidden = $('v-walk').hidden = false;
  $('v-tour').onclick = () => enter(() => flyTo(0, true));
  $('v-walk').onclick = () => enter(() => { walkHere(); hide('v-card'); });
  if (!touch) $('v-tour').focus({ preventScroll: true });
  return { step, pick, hud, flyTo, views, enter, busy: () => !!flight, go: (i) => { flight = null; stop = i; settle(); camera.position.copy(views[i].pos); camera.quaternion.copy(views[i].turn); settle(); } };
}
