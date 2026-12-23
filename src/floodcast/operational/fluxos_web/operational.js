/* Floodcast operational adapter for the FLUXOS WebGL viewer (floodcast-owned; the vendored
 * index.html template is left untouched). Injected into every exported viewer by hydraulics.py.
 *
 *  - controls start hidden; only basic controls remain (time, play, fullscreen, speed,
 *    water/particles/satellite-hillshade toggles, sun clock, forecast rain)
 *  - camera views: all except "Cinematic" and "Fly Path"
 *  - sun clock linked to the real (Lisbon) time of day of the simulation; untick = full daylight
 *  - rain overlay driven by the forecast rain at Alcácer do Sal (forcing.json)
 *  - simulation time posted to the parent page so its hydrograph cursor follows the animation
 *  - street layer (FLUXOS real-city panel + labels) in the page language, times as real Lisbon clock
 */
(function () {
  "use strict";
  var forcing = null, rainOn = true, lastPost = 0, pageT = null;   // pageT: forecast second set by the page clock
  // Who owns the clock: the page embedding us (iframe) or the page that opened us (pop-up window).
  var CTRL = window.parent !== window ? window.parent : (window.opener || null);
  var lang = (location.hash.match(/lang=(pt|en|es)/) || [0, "pt"])[1];  // the site passes #lang=pt|en|es
  // View lock (page button "Vista bloqueada"): while locked, mouse/touch/keys on the 3-D canvas do not
  // move the camera (the page scrolls instead), but the viewer's own controls panel keeps working.
  var LOCKED = false;   // unlocked by default; the page's lock button can lock the camera
  // At eye level ("Drop") the lock does not apply: there you look around and walk with the mouse and keys.
  function locked() {
    try { if (viewer && (viewer.camera.ground || viewer._clickDropArmed)) return false; } catch (e) {}
    return LOCKED;
  }
  ["mousedown", "wheel", "touchstart", "touchmove", "dblclick", "contextmenu"].forEach(function (ev) {
    window.addEventListener(ev, function (e) {
      if (locked() && e.target && e.target.tagName === "CANVAS") e.stopImmediatePropagation();
    }, { capture: true, passive: true });
  });
  ["keydown", "keyup"].forEach(function (ev) {
    window.addEventListener(ev, function (e) {
      var tag = (e.target && e.target.tagName) || "";
      if (locked() && tag !== "INPUT" && tag !== "SELECT" && tag !== "TEXTAREA") e.stopImmediatePropagation();
    }, { capture: true });
  });
  window.addEventListener("message", function (ev) {
    var d = ev.data;
    if (d && d.type === "fluxos-lock" && (!CTRL || ev.source === CTRL)) LOCKED = !!d.locked;
  });

  function txt(ptS, enS, esS) { return lang === "en" ? enS : (lang === "es" ? (esS || enS) : ptS); }
  function hide(el) { if (el) el.style.display = "none"; }
  function rowOf(id) { var e = document.getElementById(id); return e ? e.closest(".ctrl-row") : null; }

  function lisbonDayFraction(iso) {
    try {
      var p = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Lisbon", hour: "2-digit", minute: "2-digit", hour12: false })
        .formatToParts(new Date(iso));
      var h = 0, m = 0;
      p.forEach(function (x) { if (x.type === "hour") h = +x.value % 24; if (x.type === "minute") m = +x.value; });
      return (h + m / 60) / 24;
    } catch (e) { return 0.5; }
  }

  function rainAt(t) {  // forecast rain intensity (mm/h) at simulation second t
    if (!forcing || !forcing.rain || !forcing.rain.length) return 0;
    var r = forcing.rain, i = 0;
    while (i < r.length - 1 && r[i + 1].t_s <= t) i++;
    return t >= r[0].t_s ? r[i].mm_h : 0;
  }

  // template overlays not used in the forecast view: FPS / key-help box and the flow-speed colour bars
  (function () {
    var st = document.createElement("style");
    st.textContent = "#info,#colorbar-wrap,#conc-colorbar-wrap{display:none!important}";
    (document.head || document.documentElement).appendChild(st);
  })();

  function trimControls() {
    var panel = document.getElementById("controls"), tab = document.getElementById("controls-tab");
    if (panel && tab) { panel.dataset.collapsed = "true"; panel.style.transform = ""; tab.hidden = false; }
    // "sl-speed": playback speed is set once for the whole page (charts, maps and this view)
    ["sl-trail", "sl-exag", "sl-foam", "sl-turbidity", "sl-suntime", "sl-rain", "sl-speed"].forEach(function (id) { hide(rowOf(id)); });
    ["btn-reset", "btn-rec", "btn-particles", "btn-fs"].forEach(function (id) { hide(document.getElementById(id)); });   // full screen: page button
    hide(rowOf("sl-particles"));               // no particles in the operational view
    viewer.showParticles = false;
    var ip = document.getElementById("i-particles"); if (ip && ip.parentElement) hide(ip.parentElement);
    // views: drop "Cinematic" and "Fly Path" (both buttons share id="cam-fly" in the template)
    Array.prototype.forEach.call(document.querySelectorAll("#controls button"), function (b) {
      var t = (b.textContent || "").toLowerCase();
      if (t.indexOf("cinematic") >= 0 || t.indexOf("fly path") >= 0) b.remove();
    });
    var flyPanel = document.getElementById("fly-list");
    if (flyPanel) hide(flyPanel.closest("div[id], section, aside") || flyPanel.parentElement);
    var v3d = document.getElementById("cam-3d");
    if (v3d) v3d.click();
    // default view = the "3D" preset. The template sets its own cinematic camera once the data has
    // loaded, so click the preset again after that (twice, to be safe on slow machines).
    // opening view: the town's riverfront by the footbridge, seen from the left bank (about 1 km away, looking
    // north-north-east), whatever the grid; the whole domain if the town is not in it
    var TOWN = { lat: 38.37190, lon: -8.51180, dist_m: 880, theta: -0.38, phi: 0.40 };
    function view3d() {   // set the "3D" preset camera directly (no animation) and mark its button
      try {
        var c = viewer.camera, m = viewer.meta || {}, bb = m.bbox, done = false;
        c._anim = null;
        if (bb && m.width && m.height && m.cellsize) {
          var u = (TOWN.lon - bb.sw_lon) / (bb.ne_lon - bb.sw_lon), w = (bb.ne_lat - TOWN.lat) / (bb.ne_lat - bb.sw_lat);
          if (u > .05 && u < .95 && w > .05 && w < .95) {
            var unit = m.height * m.cellsize;       // metres per world unit (z spans the grid's height)
            c.theta = TOWN.theta; c.phi = TOWN.phi; c.distance = TOWN.dist_m / unit;
            c.target[0] = (u - .5) * (m.width / m.height); c.target[1] = 0; c.target[2] = w - .5;
            done = true;
          }
        }
        if (!done) { c.theta = -0.5; c.phi = 0.65; c.distance = 1.5; c.target[0] = 0; c.target[1] = 0; c.target[2] = 0; }
      } catch (e) {}
      Array.prototype.forEach.call(document.querySelectorAll('[id^="cam-"]'), function (b) { b.classList.toggle("active", b.id === "cam-3d"); });
    }
    setTimeout(view3d, 1200); setTimeout(view3d, 3000);
    // on a slow download the template sets its cinematic camera (distance 0.85, target .08,.02,.15) later:
    // replace it with the opening view when it appears (checked for up to 2 minutes)
    var tw = 0, twi = setInterval(function () {
      try {
        var c = viewer.camera, t = c.target;
        if (c.distance === 0.85 && t[0] === 0.08 && t[1] === 0.02 && t[2] === 0.15) view3d();
      } catch (e) {}
      if (++tw > 240) clearInterval(twi);
    }, 500);
    var title = document.getElementById("controls-title");
    if (title) title.textContent = txt("Controlos", "Controls", "Controles");
    var tabLabel = tab && tab.querySelector("span");
    if (tabLabel) tabLabel.textContent = "☰ " + txt("Controlos", "Controls", "Controles");
    if (CTRL && panel) {   // inside the forecast page: its single controls icon drives these (proxyControls)
      panel.style.display = "none";
      if (tab) { tab.hidden = true; tab.style.display = "none"; }
    }
  }

  // the page's controls icon: {type:"fluxos-click", id} clicks one of these viewer buttons (works
  // while the panel is hidden); the viewer answers {type:"fluxos-state", active:{id:bool}}
  var PROXY = ["btn-water", "btn-sat", "cam-top", "cam-front", "cam-side", "cam-low", "cam-3d", "cam-drop"];
  function sendState() {
    if (!CTRL) return;
    var active = {};
    PROXY.forEach(function (id) { var b = document.getElementById(id); if (b) active[id] = b.classList.contains("active"); });
    try { active.ground = !!viewer.camera.ground; } catch (e) {}   // the page hides its map-navigation hint at eye level
    try { CTRL.postMessage({ type: "fluxos-state", active: active }, "*"); } catch (e) {}
  }
  function proxyControls() {
    window.addEventListener("message", function (ev) {
      var d = ev.data;
      if (!d || (CTRL && ev.source !== CTRL)) return;
      if (d.type === "fluxos-click" && PROXY.indexOf(d.id) >= 0) {
        var b = document.getElementById(d.id);
        if (b) b.click();
        setTimeout(sendState, 30);
      } else if (d.type === "fluxos-state?") sendState();
    });
    var canvas = document.querySelector("canvas");
    if (canvas) canvas.addEventListener("click", function () { setTimeout(sendState, 50); });   // "Drop" disarms after use
    setTimeout(sendState, 500); setTimeout(sendState, 3200);
  }

  // the page's sun button: {type:"fluxos-sun", follow:true|false}
  function listenSun(link) {
    window.addEventListener("message", function (ev) {
      var d = ev.data;
      if (!d || d.type !== "fluxos-sun" || (CTRL && ev.source !== CTRL)) return;
      var ck = document.getElementById("ck-sun-follow"), lbl = document.getElementById("v-sun-follow");
      if (d.follow) { if (ck) ck.checked = true; link(); }
      else {
        if (ck) ck.checked = false;
        viewer.sunFollowSim = false; viewer.sunTime = 0.5; viewer._sunUiLast = undefined;
        if (lbl) lbl.textContent = txt("dia claro", "full daylight", "pleno día");
      }
    });
  }

  function sunClock() {
    var ck = document.getElementById("ck-sun-follow"), lbl = document.getElementById("v-sun-follow");
    var row = ck && ck.closest(".ctrl-row");
    if (row) { var l = row.querySelector("label"); if (l) l.textContent = txt("Hora da previsão", "Forecast time", "Hora de la previsión"); }
    var base = forcing && forcing.sim_start_utc ? lisbonDayFraction(forcing.sim_start_utc) : null;
    function link() {
      if (base == null) return;
      viewer.sunTimeBase = base; viewer.sunFollowSim = true; viewer._sunUiLast = undefined;
      if (lbl) lbl.textContent = txt("sol segue a hora da previsão", "sun follows the forecast time", "el sol sigue la hora de la previsión");
    }
    if (ck) {
      ck.checked = base != null;
      ck.addEventListener("change", function () {  // runs after the template's own handler
        if (ck.checked) link();
        else { viewer.sunFollowSim = false; viewer.sunTime = 0.5; if (lbl) lbl.textContent = txt("dia claro", "full daylight", "pleno día"); }
      });
    }
    // default: full daylight; the page's "local light conditions" switch turns the real sun on
    if (ck) ck.checked = false;
    viewer.sunFollowSim = false; viewer.sunTime = 0.5;
    if (lbl) lbl.textContent = txt("dia claro", "full daylight", "pleno día");
    listenSun(link);
    hide(row);   // the page's "local light conditions" button controls this; no row in the panel
  }

  // rain shown only as forecast (forcing.json); the page's "Forecast rain" button switches it on/off
  function rainToggle() {
    if (!forcing || !forcing.rain || !forcing.rain.length) rainOn = false;
    window.addEventListener("message", function (ev) {
      var d = ev.data;
      if (!d || d.type !== "fluxos-rain" || (CTRL && ev.source !== CTRL)) return;
      rainOn = !!d.on && !!(forcing && forcing.rain && forcing.rain.length);
      if (!rainOn) viewer.rainAmount = 0;
    });
  }

  function seriesAt(r, key, t) {   // value of a forecast series [{t_s, key}] at second t (step)
    if (!r || !r.length) return 0;
    var i = 0;
    while (i < r.length - 1 && r[i + 1].t_s <= t) i++;
    return t >= r[0].t_s ? (+r[i][key] || 0) : (+r[0][key] || 0);
  }
  function weatherAt(t) {   // for the realistic view: rain now, mean rain of the last 6 h, river flow (m3/s)
    if (!forcing) return null;
    var s6 = 0;
    for (var k = 0; k < 6; k++) s6 += seriesAt(forcing.rain, "mm_h", t - k * 3600);
    return { rain: seriesAt(forcing.rain, "mm_h", t), rain6: s6 / 6, q: seriesAt(forcing.inflow, "q_m3s", t) };
  }

  function tick(now) {
    var t = viewer._simSeconds ? viewer._simSeconds() : 0;
    try { viewer.forecastWeather = weatherAt(pageT != null ? pageT : t); } catch (e) {}
    // near clipping plane that follows the camera: the template's fixed 0.01 world units is ~40 m on the 2 m grid,
    // which cut away the nearest streets when zoomed in
    try { var cm = viewer.camera; if (!cm.ground) cm.near = Math.max(2e-5, Math.min(.01, cm.distance * .04)); } catch (e) {}
    if (rainOn) {
      var mm = rainAt(pageT != null ? pageT : t);   // the page's time, so rain shows even after the flood run ends
      // any measurable rain is visible; 8 mm/h ~ heavy downpour
      viewer.rainAmount = mm >= 0.1 ? Math.min(1, Math.max(0.25, Math.sqrt(mm / 8))) : 0;
    }
    if (CTRL && now - lastPost > 100) {
      lastPost = now;
      try { CTRL.postMessage({ type: "fluxos-time", t: t, playing: !!viewer.playing }, "*"); } catch (e) {}
    }
    requestAnimationFrame(tick);
  }

  // The page owns the clock: it posts the simulation second, the viewer shows that moment.
  function followPageClock() {
    var m = viewer.meta, n = m.n_timesteps;
    viewer.playing = false;
    hide(document.getElementById("btn-play"));
    // Keep up to ~160 frames on the GPU and fill the cache gradually (3 at a time): decoding every
    // frame at once (289-480 for 72-120 h runs) exhausted GPU memory and crashed the tab.
    var CAP = Math.min(n + 2, 160);
    viewer.frameCacheMax = Math.max(viewer.frameCacheMax || 30, CAP);
    var next = 0, busy = 0;
    function pump() {
      while (busy < 3 && next < Math.min(n, CAP)) {
        var k = next++; busy++;
        Promise.resolve(viewer.loadVelFrame(k)).catch(function () {}).then(function () { busy--; setTimeout(pump, 30); });
      }
    }
    pump();
    window.addEventListener("message", function (ev) {
      var d = ev.data;
      if (!d || d.type !== "fluxos-set-time" || ev.source !== CTRL) return;
      pageT = d.t;
      var ts = m.times, t = d.t, i = 0;
      while (i < n - 2 && ts[i + 1] <= t) i++;
      var span = (ts[i + 1] - ts[i]) || 1, frac = Math.max(0, Math.min(1, (t - ts[i]) / span));
      viewer.playing = false;
      if (viewer.frameCache.has(i)) { viewer.currentFrame = i; viewer.timeFrac = frac; }
      else { viewer.loadVelFrame(i); if (i + 1 < n) viewer.loadVelFrame(i + 1); }
    });
  }

  // Time labels show the real (Lisbon) day and hour of the simulated moment, not elapsed hours.
  function realClock() {
    if (!forcing || !forcing.sim_start_utc) return;
    var t0 = Date.parse(forcing.sim_start_utc);
    var loc = { pt: "pt-PT", en: "en-GB", es: "es-ES" }[lang] || "pt-PT";
    var fmt;
    try {
      fmt = new Intl.DateTimeFormat(loc, { timeZone: "Europe/Lisbon", weekday: "short", day: "2-digit",
                                            month: "short", hour: "2-digit", minute: "2-digit" });
    } catch (e) { fmt = null; }
    window.fmtTime = function (tSec) {
      var d = new Date(t0 + (tSec || 0) * 1000);
      return fmt ? fmt.format(d) : d.toISOString().substr(0, 16).replace("T", " ") + " UTC";
    };
    var vt = document.getElementById("v-time"); if (vt) vt.style.minWidth = "11em";
  }

  // slow automatic rotation around the area; any click / touch / wheel on the 3-D view stops it
  function autoRotate() {
    var on = true, last = 0;
    function stop(e) { if (e.target && e.target.tagName === "CANVAS") on = false; }
    ["mousedown", "touchstart", "wheel"].forEach(function (ev) { window.addEventListener(ev, stop, { capture: true, passive: true }); });
    window.addEventListener("message", function (ev) {
      var d = ev.data; if (d && d.type === "fluxos-rotate") on = !!d.on;
    });
    function step(now) {
      var dt = last ? Math.min(100, now - last) : 0; last = now;
      if (on && viewer.camera.ground) on = false;   // never turn the head of someone standing at eye level
      if (on && !LOCKED) { try { viewer.camera._anim = null; viewer.camera.theta += dt * 0.00006; } catch (e) {} }   // ~1 turn / 105 s
      requestAnimationFrame(step);
    }
    setTimeout(function () { requestAnimationFrame(step); }, 3500);   // after the default 3D view is set
  }

  // Layer from the page's shared bar. "depth" = the live water (template default). Arrival, hazard,
  // duration and probability are static maps: drape them over the satellite ground texture and hide
  // the water so the colours read clearly.
  var LAYER_IMG = { arrival: "../arrival.png", hazard: "../hazard.png", duration: "../duration.png",
                    likelihood: "../../likelihood.png" };
  var baseSat = null, baseUse = null, draped = false, layerTex = {};
  function img(src) {
    return new Promise(function (res, rej) { var i = new Image(); i.onload = function () { res(i); }; i.onerror = rej; i.src = src; });
  }
  // The page re-sends the layer as its clock runs: act only on a CHANGE of layer, otherwise the
  // viewer's own "Water" button would be switched back on every few frames.
  var curLayer = "depth";
  function waterBtn() {
    var b = document.getElementById("btn-water"); if (b) b.classList.toggle("active", !!viewer.showWater);
  }
  function setLayer(k) {
    var gl = viewer.gl;
    if (!gl) return;
    k = LAYER_IMG[k] ? k : "depth";
    if (k === curLayer) return;
    curLayer = k;
    if (k === "depth") {   // back to the live water view from a draped static layer
      if (draped) { viewer.satelliteTex = baseSat; viewer.useSatellite = baseUse; draped = false; }
      viewer.showWater = true; waterBtn();
      return;
    }
    function apply(tex) {
      if (curLayer !== k) return;   // the user moved on while the image loaded
      if (!draped) { baseSat = viewer.satelliteTex; baseUse = viewer.useSatellite; draped = true; }   // remember the real ground
      viewer.satelliteTex = tex; viewer.useSatellite = true; viewer.showWater = false; waterBtn();
    }
    if (layerTex[k]) { apply(layerTex[k]); return; }
    Promise.all([img("data/satellite.jpg" + (viewer._v || "")).catch(function () { return img("data/hillshade.png"); }),
                 img(LAYER_IMG[k])]).then(function (r) {
      var c = document.createElement("canvas"); c.width = r[0].naturalWidth; c.height = r[0].naturalHeight;
      var x = c.getContext("2d");
      x.drawImage(r[0], 0, 0, c.width, c.height);
      x.globalAlpha = 0.85; x.imageSmoothingEnabled = false;
      x.drawImage(r[1], 0, 0, c.width, c.height);
      layerTex[k] = createTex(gl, gl.LINEAR, x.getImageData(0, 0, c.width, c.height), 0, 0);
      apply(layerTex[k]);
    }).catch(function () {});
  }
  window.addEventListener("message", function (ev) {
    var d = ev.data;
    if (d && d.type === "fluxos-layer" && (!CTRL || ev.source === CTRL)) setLayer(d.layer);
  });

  // Vertical exaggeration. Default: NONE, the terrain, water depths and buildings at their real
  // proportions (vertical metres = horizontal metres). The page's slider sends {type:"fluxos-exag",
  // extra: e}: vertical scale = (1 + e) x real (e = 0..10). An older page sends {factor} x template default.
  var EXAG0 = null, REAL = null, exagTimer = null;
  function exagControl() {
    EXAG0 = viewer.exaggeration || 0.1;
    var m = viewer.meta || {}, span = (m.height || 0) * (m.cellsize || 0), zr = (m.z_max - m.z_min);
    REAL = span > 0 && zr > 0 ? zr / span : EXAG0 * 0.15;   // world Y per relief range at 1:1 (height spans 1 world unit)
    function apply(ex) {
      viewer.exaggeration = ex;
      clearTimeout(exagTimer);   // the mesh rebuild is heavy: once the slider settles
      exagTimer = setTimeout(function () { try { viewer.rebuildTerrainMesh(); } catch (e) {} }, 60);
    }
    apply(REAL);
    window.addEventListener("message", function (ev) {
      var d = ev.data;
      if (!d || d.type !== "fluxos-exag" || (CTRL && ev.source !== CTRL)) return;
      if (d.extra != null) apply(REAL * (1 + Math.max(0, Math.min(10, +d.extra || 0))));
      else apply(EXAG0 * Math.max(0.25, Math.min(10, +d.factor || 1)));
    });
  }

  // Street layer (template's real-city panel): page language and real clock times. The template
  // writes English texts and elapsed hours; we rewrite them after it, never touching its data.
  function cityLocal() {
    var done = false;
    function dec(x) { return lang === "en" ? x : String(x).replace(".", ","); }   // 0,6 m in PT/ES
    function when(tSec) { return window.fmtTime ? window.fmtTime(tSec) : String(Math.round(tSec / 3600)) + " h"; }
    function rows() {
      var m = viewer.meta, order = viewer._cityOrder || [];
      order.forEach(function (st) {
        var l2 = st._row && st._row.querySelector(".l2");
        if (!l2) return;
        l2.textContent = st.first_frame === null
          ? txt("sem água", "stays dry", "sin agua")
          : txt("água a partir de ", "floods from ", "agua desde ") + when(m.times[st.first_frame])
            + txt(" · pico ", " · peak ", " · pico ") + dec(st.peak_depth.toFixed(1)) + " m "
            + txt("em ", "on ", "el ") + when(m.times[st.peak_frame]);
      });
      var hd = document.querySelector("#city-panel .hd b");
      if (hd) hd.textContent = txt("Ruas — quando e onde", "Streets — when & where", "Calles — cuándo y dónde");
      var ft = document.querySelector("#city-panel .ft");
      if (ft) ft.innerHTML = txt(
        "Clique numa rua para ir até lá e saltar para o momento em que a água chega. Barras: parte da rua com água ao longo da previsão.",
        "Click a street to fly there and jump to the moment the water arrives. Bars: share of the street under water through the forecast.",
        "Pulse una calle para ir allí y saltar al momento en que llega el agua. Barras: parte de la calle con agua durante la previsión.")
        + "<br>" + txt("Ruas", "Streets", "Calles") + ": &copy; OpenStreetMap " + txt("(contribuidores)", "contributors", "(colaboradores)");
      var b = document.getElementById("btn-city");
      if (b) b.title = txt("Nomes das ruas e cronologia rua a rua da água prevista (OpenStreetMap)",
                           "Street names and street-by-street timeline of the forecast water (OpenStreetMap)",
                           "Nombres de calles y cronología calle a calle del agua prevista (OpenStreetMap)");
    }
    var orig = viewer.updateCityUI;
    viewer.updateCityUI = function (fi, mvp) {
      var changed = fi !== this._cityFrame;
      orig.call(this, fi, mvp);
      if (!changed || !this.showCity) return;
      var nWet = 0;
      (this.city.streets || []).forEach(function (st) {
        if (st.kind !== "street") return;
        if (st._txt) nWet++;
        if (st._label) st._label.lastChild.textContent = st._txt ? "▲ " + dec(st._txt) + txt(" de água", " of water", " de agua") : "";
        if (st._now) st._now.textContent = st._txt ? dec(st._txt) : (st.first_frame === null ? "" : txt("seca", "dry", "seca"));
      });
      var sum = document.getElementById("city-sum");
      if (sum) sum.textContent = nWet + txt(" de ", " of ", " de ") + (this._cityOrder || []).length
        + txt(" ruas com água agora", " streets under water now", " calles con agua ahora");
    };
    // In the page the view is small: the panel opens and closes from its header, closed by default
    // until the view is wide (full screen); a click on the header decides from then on.
    var panel = document.getElementById("city-panel"), byHand = false;
    function fit() { if (panel && !byHand) panel.classList.toggle("fc-closed", window.innerWidth < 900); }
    var cst = document.createElement("style");
    cst.textContent = "#city-panel{top:56px!important;max-height:calc(100vh - 112px)!important}"
      + "#city-panel .hd{cursor:pointer}#city-panel .hd b::after{content:' \\25BE';color:#8899bb}"
      + "#city-panel.fc-closed .hd b::after{content:' \\25B8'}"
      + "#city-panel.fc-closed #city-rows,#city-panel.fc-closed .ft{display:none}"
      + "@media (max-width:560px){#city-panel{width:210px!important;right:8px!important}}";
    (document.head || document.documentElement).appendChild(cst);
    fit();
    window.addEventListener("resize", fit);
    var hdEl = panel && panel.querySelector(".hd");
    if (hdEl) hdEl.addEventListener("click", function () { byHand = true; panel.classList.toggle("fc-closed"); });
    relabel.push(function () {
      if (!viewer._cityOrder) return;
      rows();
      (viewer.city.streets || []).forEach(function (st) { st._txt = undefined; });   // template redraws texts
      viewer._cityFrame = -1;
    });
    (function wait() {   // the panel is built when data/city.json arrives (maybe after this adapter starts)
      if (viewer._cityOrder) { rows(); viewer._cityFrame = -1; done = true; }
      else if (!done) setTimeout(wait, 300);
    })();
  }

  // Eye-level ("Drop") bar and walking pad in the page language.
  function groundLocal() {
    var orig = viewer._groundUI;
    if (typeof orig !== "function") return;
    function apply() {
      var bar = document.getElementById("ground-bar");
      if (bar) {
        var sp = bar.querySelector("span"), ex = document.getElementById("ground-exit");
        if (sp) sp.innerHTML = txt(
          "&#128694; <b>Ao nível dos olhos</b> (1,7 m) · clique no chão para ir até lá, duplo clique para saltar · <b>&uarr; &darr;</b> andar · <b>&larr; &rarr;</b> rodar · arraste para olhar · Shift = correr",
          "&#128694; <b>Eye level</b> (1.7 m) · click the ground to go there, double-click to jump · <b>&uarr; &darr;</b> walk · <b>&larr; &rarr;</b> turn · drag to look · Shift = run",
          "&#128694; <b>A la altura de los ojos</b> (1,7 m) · pulse el suelo para ir allí, doble clic para saltar · <b>&uarr; &darr;</b> andar · <b>&larr; &rarr;</b> girar · arrastre para mirar · Shift = correr");
        if (ex) ex.innerHTML = "&#11014; " + txt("Voltar à vista geral", "Back to the overview", "Volver a la vista general");
      }
      var pad = document.getElementById("ground-pad");
      if (pad) {
        var tt = [txt("Andar para a frente", "Walk forward", "Andar hacia delante"), txt("Rodar para a esquerda", "Turn left", "Girar a la izquierda"),
                  txt("Andar para trás", "Walk back", "Andar hacia atrás"), txt("Rodar para a direita", "Turn right", "Girar a la derecha")];
        Array.prototype.forEach.call(pad.querySelectorAll("button"), function (b, i) { if (tt[i]) b.title = tt[i]; });
      }
    }
    // the bar sits at the bottom left: the top of the view belongs to the page's controls and panels
    var gst = document.createElement("style");
    gst.textContent = "#ground-bar{top:auto!important;bottom:14px!important;left:14px!important;transform:none!important;"
      + "justify-content:flex-start!important;max-width:min(520px,calc(100vw - 260px))!important}"
      + "@media (max-width:700px){#ground-bar{bottom:140px!important;left:10px!important;max-width:calc(100vw - 170px)!important;font-size:11px!important}}";
    (document.head || document.documentElement).appendChild(gst);
    viewer._groundUI = function (on) {
      orig.call(this, on);
      apply();
      if (on) { try { window.focus(); } catch (e) {} }   // the arrow keys walk straight away
      sendState();
    };
    relabel.push(apply);
  }

  // The page sets #lang=… after the (lazy) iframe has loaded and on every language switch: follow it.
  var relabel = [];
  window.addEventListener("hashchange", function () {
    var l = (location.hash.match(/lang=(pt|en|es)/) || [0, lang])[1];
    if (l === lang) return;
    lang = l;
    realClock();
    var title = document.getElementById("controls-title");
    if (title) title.textContent = txt("Controlos", "Controls", "Controles");
    var tabLabel = document.querySelector("#controls-tab span");
    if (tabLabel) tabLabel.textContent = "☰ " + txt("Controlos", "Controls", "Controles");
    var lbl = document.getElementById("v-sun-follow");
    if (lbl) lbl.textContent = viewer.sunFollowSim
      ? txt("sol segue a hora da previsão", "sun follows the forecast time", "el sol sigue la hora de la previsión")
      : txt("dia claro", "full daylight", "pleno día");
    relabel.forEach(function (f) { try { f(); } catch (e) {} });
  });

  function start() {
    // bluer water: mostly the clear palette with a little river sediment (template default 0.55)
    viewer.turbidity = 0.2;
    var st = document.getElementById("sl-turbidity"); if (st) st.value = "20";
    trimControls();
    realClock();
    if (typeof viewer.updateCityUI === "function") cityLocal();
    groundLocal();
    if (CTRL) followPageClock();
    sunClock();
    rainToggle();
    exagControl();
    proxyControls();
    autoRotate();
    requestAnimationFrame(tick);
  }

  var tries = 0;
  var wait = setInterval(function () {
    tries++;
    if (typeof viewer !== "undefined" && viewer && viewer.meta) {
      clearInterval(wait);
      fetch("forcing.json").then(function (r) { return r.ok ? r.json() : null; })
        .catch(function () { return null; })
        .then(function (f) { forcing = f; start(); });
    } else if (tries > 600) clearInterval(wait);
  }, 100);
})();
