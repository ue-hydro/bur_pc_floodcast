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
  // Memory on phones (Diogo, 27 Dec 2026: "in my phone, the page crashes"). The 2 m grid made each flood frame a
  // 2015 x 2015 picture (16 MB on the graphics card) and the viewer keeps up to 30 of them, about 500 MB, on top of a
  // 6045 x 6045 satellite picture (150 MB): a phone browser closes the page. Keep frames to a memory budget (phones
  // 48 MB, computers 256 MB, at least 3: the one shown, the next, one ahead) and give phones a 2048 px satellite (data/satellite_m.jpg when metadata.json names it, else shrunk here).
  var SMALL = /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent) || (navigator.maxTouchPoints > 1 && /Macintosh/.test(navigator.userAgent));
  try {
    if (SMALL && typeof FloodViewer3D !== "undefined") {
      var origLoad = FloodViewer3D.prototype.loadImage;
      FloodViewer3D.prototype.loadImage = function (gl, url, filter) {
        if (!/satellite\.jpg/.test(url)) return origLoad.call(this, gl, url, filter);
        if (this.meta && this.meta.satellite_m) return origLoad.call(this, gl, url.replace("satellite.jpg", this.meta.satellite_m), filter);   // 2048 px copy (2 m viewers)
        return new Promise(function (res, rej) {
          var im = new Image();
          im.onload = function () {
            var k = Math.min(1, 2048 / Math.max(im.naturalWidth, im.naturalHeight));
            if (k >= 1) { res(createTex(gl, filter, im, 0, 0)); return; }
            var c = document.createElement("canvas");
            c.width = Math.round(im.naturalWidth * k); c.height = Math.round(im.naturalHeight * k);
            var x2 = c.getContext("2d"); x2.drawImage(im, 0, 0, c.width, c.height);
            res(createTex(gl, filter, x2.getImageData(0, 0, c.width, c.height), 0, 0));
          };
          im.onerror = function () { rej(new Error("Failed to load image: " + url)); };
          im.src = url;
        });
      };
    }
  } catch (e) {}
  (function frameBudget() {
    try {
      if (typeof viewer !== "undefined" && viewer && viewer.meta && viewer.meta.width) {
        var mb = viewer.meta.width * viewer.meta.height * 4 / 1048576;
        viewer.frameCacheMax = Math.max(3, Math.min(30, Math.floor((SMALL ? 48 : 256) / mb)));
        return;
      }
    } catch (e) {}
    setTimeout(frameBudget, 50);
  })();
  // The orbiting camera never goes below the ground: zooming in, tilting down or panning into a hill stops it a few
  // metres above the terrain (Diogo, 27 Dec 2026). The camera rises on its orbit (or the point it looks at rises,
  // when that point is itself under ground), so letting go leaves it where it stopped. Eye-level walking has its own.
  try {
    if (typeof OrbitCamera !== "undefined" && OrbitCamera.prototype.getEye) {
      var origEye = OrbitCamera.prototype.getEye;
      OrbitCamera.prototype.getEye = function () {
        var e = origEye.call(this);
        if (this.ground || typeof viewer === "undefined" || !viewer || !viewer.meta || !viewer.sampleTerrainAtWorld) return e;
        var m = viewer.meta, zr = (m.z_max - m.z_min) || 1, k = viewer.exaggeration / zr;   // world Y per metre
        var g = viewer.sampleTerrainAtWorld(e[0], e[2]);
        if (g === null || g === undefined || !isFinite(g)) return e;
        var floor = g + 3 * k;
        if (e[1] >= floor) return e;
        var t = this.target, need = floor - t[1];
        if (need > 0 && need < this.distance * 0.999) this.phi = Math.max(this.phi, Math.asin(need / this.distance));
        else t[1] += floor - e[1];
        return origEye.call(this);
      };
    }
  } catch (e) {}
  // The viewer loads the next 15 frames ahead; with fewer kept in memory (above) each of those loads pushed out the
  // frame on screen, and on a phone (3 frames) the picture stalled, stale or black (found 27 Dec 2026). Look ahead
  // only as far as the memory holds, leaving room for the frame shown and the one it blends into.
  try {
    if (typeof FloodViewer3D !== "undefined" && FloodViewer3D.prototype.preload) {
      var origPreload = FloodViewer3D.prototype.preload;
      FloodViewer3D.prototype.preload = function () {
        var ahead = Math.min(15, Math.max(1, (this.frameCacheMax || 30) - 2)), n = this.meta.n_timesteps;
        if (ahead >= 15) return origPreload.call(this);
        for (var i = 1; i <= ahead; i++) {
          var fi = (this.currentFrame + i) % n;
          if (!this.frameCache.has(fi)) this.loadVelFrame(fi);
        }
      };
    }
  } catch (e) {}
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
    if (d && d.type === "fluxos-lock" && (!CTRL || ev.source === CTRL)) { LOCKED = !!d.locked; peek(); }
  });
  // phones, view still in the page (locked): only the picture; panels and notes appear in full screen
  function peek() {
    var on = LOCKED && Math.min(window.innerWidth, window.innerHeight) < 600;
    document.documentElement.classList.toggle("fc-peek", on);
  }
  (function () {
    var st = document.createElement("style");
    st.textContent = "html.fc-peek #city-panel,html.fc-peek #real-label,html.fc-peek #controls-tab,html.fc-peek #controls," +
      "html.fc-peek #btn-real,html.fc-peek #rv-dock,html.fc-peek #rv-map,html.fc-peek #rv-probe{display:none!important}" +
      // phones in full screen: page buttons sit at the top corners and the time top-centre
      "@media (max-width:600px){html:not(.fc-peek) #city-panel{top:64px!important;right:8px!important;width:min(292px,calc(100vw - 16px))!important}" +
      "html:not(.fc-peek) #real-label{top:auto!important;bottom:100px!important;transition:opacity 1s}" +
      "html.fc-note-off #real-label{opacity:0}}";
    (document.head || document.documentElement).appendChild(st);
  })();
  window.addEventListener("resize", peek);
  // phones: the "illustrative view" note fades out 12 s after the view opens full screen
  var noteT = null;
  window.addEventListener("message", function (ev) {
    var d = ev.data; if (!d || d.type !== "fluxos-lock" || d.locked) return;
    document.documentElement.classList.remove("fc-note-off");
    clearTimeout(noteT); noteT = setTimeout(function () { document.documentElement.classList.add("fc-note-off"); }, 12000);
  });
  // locked: a tap (no drag) on the view asks the page to open it full screen (phones scroll with one finger)
  var lockTap = null;
  window.addEventListener("touchstart", function (e) {
    lockTap = (locked() && e.touches.length === 1 && e.target && e.target.tagName === "CANVAS")
      ? { x: e.touches[0].clientX, y: e.touches[0].clientY, t: Date.now() } : null;
  }, { capture: true, passive: true });
  window.addEventListener("touchend", function (e) {
    var c = e.changedTouches && e.changedTouches[0], s = lockTap; lockTap = null;
    if (!s || !c || !locked() || !CTRL || Date.now() - s.t > 400 || Math.hypot(c.clientX - s.x, c.clientY - s.y) > 10) return;
    try { CTRL.postMessage({ type: "fluxos-explore" }, "*"); } catch (err) {}
  }, { capture: true, passive: true });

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
    // the template's preset views frame the whole model area from several km, which the haze hides: aim them at the
    // town (setTimeout: after the template's own click handler, replacing its flight)
    var AIM = { "cam-top": [0, 1.56, 1800], "cam-front": [0, .25, 1100], "cam-side": [Math.PI / 2, .25, 1100], "cam-low": [-.30, .13, 600], "cam-3d": [TOWN.theta, TOWN.phi, TOWN.dist_m] };
    Object.keys(AIM).forEach(function (id) {
      var b = document.getElementById(id); if (!b) return;
      b.addEventListener("click", function () {
        var m = viewer.meta || {}, bb = m.bbox, a = AIM[id];
        if (!bb || !m.width || !m.height || !m.cellsize) return;
        var u = (TOWN.lon - bb.sw_lon) / (bb.ne_lon - bb.sw_lon), w = (bb.ne_lat - TOWN.lat) / (bb.ne_lat - bb.sw_lat);
        if (!(u > .05 && u < .95 && w > .05 && w < .95)) return;   // another domain: the template's views stay
        setTimeout(function () { viewer.camera.animateTo({ theta: a[0], phi: a[1], distance: a[2] / (m.height * m.cellsize), target: [(u - .5) * (m.width / m.height), 0, w - .5] }, 600); }, 0);
      });
    });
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
    // the photo loads late and page layers switch the water off: tell the page whenever a button changes by itself
    var lastState = "";
    setInterval(function () {
      var k = PROXY.map(function (id) { var b = document.getElementById(id); return b && b.classList.contains("active") ? 1 : 0; }).join("");
      if (k !== lastState) { lastState = k; sendState(); }
    }, 400);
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
  // the view fills (most of) the screen: full screen on the page, or the viewer opened on its own
  function bigView() { return !CTRL || window.innerWidth > screen.width * .85 || window.innerHeight > screen.height * .8; }
  var whT = 0;
  function wheelHint() {
    var now = performance.now(); if (now - whT < 2500) return; whT = now;
    var d = document.getElementById("fc-wheel-hint");
    if (!d) {
      d = document.createElement("div"); d.id = "fc-wheel-hint";
      d.style.cssText = "position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);z-index:40;background:rgba(5,8,20,.78);color:#fff;" +
        "padding:10px 16px;border-radius:6px;font:600 14px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;pointer-events:none;transition:opacity .4s";
      document.body.appendChild(d);
    }
    d.textContent = txt("Ctrl + roda do rato para aproximar", "Ctrl + scroll to zoom", "Ctrl + rueda del ratón para acercar");
    d.style.opacity = "1"; clearTimeout(d._t); d._t = setTimeout(function () { d.style.opacity = "0"; }, 1400);
  }
  // Default motion until someone takes the camera (click, touch, Ctrl + wheel): a flyover in a loop.
  // Key points in lat / lon (converted to the viewer's grid through its bounding box, so both grids work);
  // a viewer elsewhere, or without a bounding box, slowly turns instead.
  // Diogo, 27 Dec 2026: start high above the river, dive into the town following the channel, a short low pass along
  // the town front, and back up: about 75 s. RIVER: the Sado's centreline from the bend south of town to the road
  // bridge (OpenStreetMap way 83600916); the camera follows it looking downstream, coming down from 1.5 km to 260 m.
  var RIVER = [[-8.50064, 38.36158], [-8.50303, 38.36011], [-8.50561, 38.36125], [-8.50745, 38.36562], [-8.50744, 38.36846],
    [-8.50750, 38.37069]];
  var TOP = [-8.5040, 38.3640, 2700, 1.05, 6];   // high above the bend, looking down
  // TOWN: past the road bridge (the truss) the camera goes on slowly down the river, low over the water and a little
  // behind, looking ahead and to the right at the riverfront (Avenida João Soares Branco) as far as the footbridge
  // (Diogo, 27 Dec 2026). The points are on the front; the camera sits about 140 m upstream of each, over the channel.
  var TOWN = [   // lon, lat (a point on the riverfront), distance m, elevation, azimuth, seconds to the next key
    [-8.5088, 38.37125, 200, .16, .75, 6], [-8.5100, 38.37120, 150, .11, 1.20, 8], [-8.5118, 38.37095, 145, .11, 1.28, 8],
    [-8.5136, 38.37066, 145, .11, 1.35, 8], [-8.5154, 38.37055, 160, .12, 1.42, 7]];
  var BACK = [[-8.5120, 38.3700, 1600, .62, .45, 6]];
  function autoRotate() {
    var on = true, last = 0, t0 = null, keys = null, from = null;
    function stop(e) { if (e.target && e.target.tagName === "CANVAS" && (e.type !== "wheel" || e.ctrlKey || e.metaKey || bigView())) on = false; }
    ["mousedown", "touchstart", "wheel"].forEach(function (ev) { window.addEventListener(ev, stop, { capture: true, passive: true }); });
    window.addEventListener("message", function (ev) {
      var d = ev.data; if (d && d.type === "fluxos-rotate") on = !!d.on;
    });
    ["cam-top", "cam-front", "cam-side", "cam-low", "cam-3d"].forEach(function (id) {   // a chosen view ends the flyover, which would undo it
      var b = document.getElementById(id); if (b) b.addEventListener("click", function () { on = false; });
    });
    function tourKeys() {
      var m = viewer.meta || {}, b = m.bbox;
      if (!b || !m.width || !m.cellsize) return null;
      var all = RIVER.concat(TOWN, BACK, [TOP]);
      if (!all.every(function (k) { return k[0] > b.sw_lon && k[0] < b.ne_lon && k[1] > b.sw_lat && k[1] < b.ne_lat; })) return null;
      var clat = (b.sw_lat + b.ne_lat) / 2, clon = (b.sw_lon + b.ne_lon) / 2, span = m.height * m.cellsize;
      function xz(k) { return [(k[0] - clon) * Math.cos(clat * Math.PI / 180) * 111320 / span, -(k[1] - clat) * 110574 / span]; }
      var K = [], n = RIVER.length;
      function downTheta(i) {
        var q = xz(RIVER[Math.min(i + 1, n - 1)]), o = xz(RIVER[Math.max(i - 1, 0)]);
        return Math.atan2(-(q[0] - o[0]), -(q[1] - o[1]));
      }
      var tp = xz(TOP); K.push([tp[0], tp[1], TOP[2] / span, TOP[3], downTheta(0), TOP[4]]);
      RIVER.forEach(function (k, i) {          // diving: lower and closer at each point, looking downstream
        var p = xz(k), f = i / (n - 1);
        K.push([p[0], p[1], Math.exp(Math.log(1500) + (Math.log(260) - Math.log(1500)) * f) / span, .62 + (.20 - .62) * f, downTheta(i), 4]);
      });
      TOWN.concat(BACK).forEach(function (k) { var p = xz(k); K.push([p[0], p[1], k[2] / span, k[3], k[4], k[5]]); });
      return K;
    }
    function cr(p0, p1, p2, p3, t) {          // Catmull-Rom
      var t2 = t * t, t3 = t2 * t;
      return .5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3);
    }
    function groundY(x, z) {
      try { var m = viewer.meta, h = sampleHeight(viewer.heightData, m.width, m.height, x + .5, z + .5); return h.z * viewer.exaggeration; } catch (e) { return 0; }
    }
    function step(now) {
      var dt = last ? Math.min(100, now - last) : 0; last = now;
      if (on && viewer.camera.ground) on = false;   // never move someone standing at eye level
      if (on) {
        try {
          var cam = viewer.camera; cam._anim = null;
          if (keys === null) keys = tourKeys() || false;
          if (keys) {
            if (t0 === null) t0 = now;
            var n = keys.length, tot = 0, kk;
            for (kk = 0; kk < n; kk++) tot += keys[kk][5];
            var tt = ((now - t0) / 1000) % tot, i = 0;
            while (tt > keys[i][5]) { tt -= keys[i][5]; i++; }
            var f = tt / keys[i][5];
            var K = function (j) { return keys[((j % n) + n) % n]; };
            var a0 = K(i - 1), a1 = K(i), a2 = K(i + 1), a3 = K(i + 2);
            var unwrap = function (v, ref) { while (v - ref > Math.PI) v -= 2 * Math.PI; while (ref - v > Math.PI) v += 2 * Math.PI; return v; };
            var th1 = a1[4], th0 = unwrap(a0[4], th1), th2 = unwrap(a2[4], th1), th3 = unwrap(a3[4], th2);
            var x = cr(a0[0], a1[0], a2[0], a3[0], f), z = cr(a0[1], a1[1], a2[1], a3[1], f);
            var ld = cr(Math.log(a0[2]), Math.log(a1[2]), Math.log(a2[2]), Math.log(a3[2]), f);
            var ph = cr(a0[3], a1[3], a2[3], a3[3], f), th = cr(th0, th1, th2, th3, f), ty = groundY(x, z);
            // the first 4 s: glide from the page's opening view into the flyover (no jump)
            if (from === null) from = [cam.target[0], cam.target[1], cam.target[2], Math.log(cam.distance), cam.phi, cam.theta];
            var e = Math.min(1, (now - t0) / 4000); e = e * e * (3 - 2 * e);
            if (e < 1) {
              var fth = unwrap(from[5], th);
              x = from[0] + (x - from[0]) * e; z = from[2] + (z - from[2]) * e; ty = from[1] + (ty - from[1]) * e;
              ld = from[3] + (ld - from[3]) * e; ph = from[4] + (ph - from[4]) * e; th = fth + (th - fth) * e;
            }
            cam.target[0] = x; cam.target[2] = z; cam.target[1] = ty;
            cam.distance = Math.exp(ld); cam.phi = ph; cam.theta = th;
          } else {
            cam.theta += dt * 0.00006;                // ~1 turn / 105 s
          }
        } catch (e) {}
      }
      requestAnimationFrame(step);
    }
    setTimeout(function () { requestAnimationFrame(step); }, 3500);   // after the default 3D view is set
  }


  // Layer from the page's shared bar. "depth" = the live water (template default). Arrival, hazard,
  // duration and probability are static maps: drape them over the satellite ground texture and hide
  // the water so the colours read clearly.
  var LAYER_IMG = { arrival: "../arrival.png", hazard: "../hazard.png", duration: "../duration.png",
                    likelihood: "../../likelihood.png" };
  var baseSat = null, baseUse = null, draped = false, forced = false, layerTex = {}, layerRaw = {};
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
      if (draped) { viewer.satelliteTex = baseSat; if (forced) viewer.useSatellite = baseUse; forced = false; draped = false; viewer._draped = false; viewer._layerTex = null; }
      viewer.showWater = true; waterBtn();
      return;
    }
    function apply(tex) {
      if (curLayer !== k) return;   // the user moved on while the image loaded
      if (!draped) { baseSat = viewer.satelliteTex; baseUse = viewer.useSatellite; draped = true; }   // remember the real ground
      // the realistic view draws the layer with or without the photo, as the "Satellite" button says; the plain
      // fallback view only shows it through the ground picture
      if (!(viewer.realistic && viewer.realistic.on) && !viewer.useSatellite) { viewer.useSatellite = true; forced = true; }
      viewer.satelliteTex = tex; viewer._draped = true; viewer._layerTex = layerRaw[k] || null; viewer.showWater = false; waterBtn();   // _layerTex: the layer alone, streets take its colours
    }
    if (layerTex[k]) { apply(layerTex[k]); return; }
    Promise.all([img("data/" + (SMALL && viewer.meta.satellite_m ? viewer.meta.satellite_m : "satellite.jpg") + (viewer._v || "")).catch(function () { return img("data/hillshade.png"); }),
                 img(LAYER_IMG[k])]).then(function (r) {
      var c = document.createElement("canvas"); c.width = r[0].naturalWidth; c.height = r[0].naturalHeight;
      var x = c.getContext("2d");
      x.drawImage(r[0], 0, 0, c.width, c.height);
      x.globalAlpha = 0.85; x.imageSmoothingEnabled = false;
      x.drawImage(r[1], 0, 0, c.width, c.height);
      layerTex[k] = createTex(gl, gl.LINEAR, x.getImageData(0, 0, c.width, c.height), 0, 0);
      layerRaw[k] = createTex(gl, gl.NEAREST, r[1], 0, 0);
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
    apply(REAL);   // 26 Dec 2026: no exaggeration control any more; always the real proportions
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

  // Navigation like Google Maps / Earth (replaces the template's touch and wheel handlers on the canvas):
  //   one finger: the ground under the finger stays under it (exact grab), and a flick glides on
  //   two fingers: pinch zooms and twist turns, both about the point between the fingers;
  //                both fingers moving up / down together tilt the view
  //   double tap: zoom in there · double tap and drag up / down: zoom out / in · two-finger tap: zoom out
  //   tap at eye level walks there (double tap jumps), tap with "Drop" armed drops there
  //   mouse wheel: zooms toward the cursor
  // Listeners sit on the canvas in the capture phase, after the page lock (window capture), so
  // a locked view still lets the page scroll.
  function touchNav() {
    var cv = viewer.canvas, cam = viewer.camera;
    if (!cv || !cam || typeof viewer.raycastTerrain !== "function") return;
    cv.style.touchAction = "none";
    function ray(x, y) {
      var r = cv.getBoundingClientRect(), nx = (x - r.left) / r.width * 2 - 1, ny = 1 - (y - r.top) / r.height * 2;
      var inv = new Float32Array(16), mvp = cam.getMVP(cv.width / cv.height);
      if (!Mat4.invert(inv, mvp)) return null;
      function un(z) {
        var p = [0, 0, 0, 0];
        for (var i = 0; i < 4; i++) p[i] = inv[i] * nx + inv[4 + i] * ny + inv[8 + i] * z + inv[12 + i];
        return [p[0] / p[3], p[1] / p[3], p[2] / p[3]];
      }
      var a = un(-1), b = un(1), d = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], l = Math.hypot(d[0], d[1], d[2]) || 1;
      return { o: a, d: [d[0] / l, d[1] / l, d[2] / l] };
    }
    function onPlane(x, y, h) {                       // where the finger's ray meets the level y = h
      var r = ray(x, y); if (!r || r.d[1] > -0.02) return null;   // at or above the horizon
      var t = (h - r.o[1]) / r.d[1]; if (t < 0) return null;
      return [r.o[0] + r.d[0] * t, h, r.o[2] + r.d[2] * t];
    }
    function anchor(x, y) { return viewer.raycastTerrain(x, y) || onPlane(x, y, cam.target[1]); }
    // put the world point A back under screen point (x, y): moving the target moves the camera
    // rigidly, so the miss on A's level is exactly the shift needed
    function pin(A, x, y) {
      if (!A) return false;
      var h = onPlane(x, y, A[1]); if (!h) return false;
      cam.target[0] += A[0] - h[0]; cam.target[2] += A[2] - h[2];
      return true;
    }
    function clampD(d) { return Math.max(0.004, Math.min(8, d)); }
    function zoomAt(A, f, ms) {                        // animated zoom by f toward A (Google's double tap)
      var t = cam.target, k = 1 - f;
      cam.animateTo({ theta: cam.theta, phi: cam.phi, distance: clampD(cam.distance * f),
                      target: A ? [t[0] + (A[0] - t[0]) * k, t[1] + (A[1] - t[1]) * k, t[2] + (A[2] - t[2]) * k] : t.slice() }, ms || 320);
    }
    function synth(type, x, y) {                       // taps become clicks (eye-level walk, Drop, street pick)
      cv.dispatchEvent(new MouseEvent(type, { clientX: x, clientY: y, bubbles: true, cancelable: true, view: window }));
    }
    // flick: the target keeps gliding and slows down
    var vel = null, vlast = 0, samples = [];
    function glide(now) {
      if (!vel) return;
      var dt = vlast ? Math.min(0.05, (now - vlast) / 1000) : 0.016; vlast = now;
      cam.target[0] += vel[0] * dt; cam.target[2] += vel[1] * dt;
      var k = Math.exp(-dt * 4.5); vel[0] *= k; vel[1] *= k;
      if (Math.hypot(vel[0], vel[1]) < cam.distance * 0.01) { vel = null; return; }
      requestAnimationFrame(glide);
    }
    function stopGlide() { vel = null; }

    var mode = null, A = null, t0 = 0, sx = 0, sy = 0, moved = 0, lastTap = null, g = null, lastX = 0, lastY = 0;
    function pts(e) { return Array.prototype.map.call(e.touches, function (t) { return [t.clientX, t.clientY]; }); }
    function startOne(p) {
      mode = "pan"; sx = lastX = p[0]; sy = lastY = p[1]; moved = 0; samples = [];
      A = cam.ground ? null : anchor(p[0], p[1]);
    }
    function startTwo(p) {
      var dx = p[1][0] - p[0][0], dy = p[1][1] - p[0][1];
      g = { d0: Math.hypot(dx, dy) || 1, a0: Math.atan2(dy, dx), m0: [(p[0][0] + p[1][0]) / 2, (p[0][1] + p[1][1]) / 2],
            p0: p, dist0: cam.distance, th0: cam.theta, ph0: cam.phi, fov0: cam.fov, kind: null, tap: Date.now() };
      g.A = cam.ground ? null : anchor(g.m0[0], g.m0[1]);
      mode = "two";
    }
    function stopIt(e) { e.preventDefault(); e.stopImmediatePropagation(); }

    cv.addEventListener("touchstart", function (e) {
      stopIt(e); stopGlide(); cam._anim = null;
      var p = pts(e);
      if (p.length === 1) {
        var now = Date.now();
        if (lastTap && now - lastTap.t < 320 && Math.hypot(p[0][0] - lastTap.x, p[0][1] - lastTap.y) < 40 && !cam.ground && !viewer._clickDropArmed) {
          mode = "tapzoom"; sx = p[0][0]; sy = p[0][1]; moved = 0; A = lastTap.A || anchor(sx, sy); g = { dist0: cam.distance };
        } else startOne(p[0]);
        t0 = now;
      } else if (p.length >= 2) startTwo(p);
    }, { capture: true, passive: false });

    cv.addEventListener("touchmove", function (e) {
      stopIt(e);
      var p = pts(e);
      if (mode === "pan" && p.length === 1) {
        var x = p[0][0], y = p[0][1];
        moved = Math.max(moved, Math.hypot(x - sx, y - sy));
        if (cam.ground) cam.lookBy(x - lastX, y - lastY);
        else {
          var b = cam.target.slice();
          if (!pin(A, x, y)) cam.panBy(x - lastX, y - lastY, cv.clientHeight);
          var now = performance.now();
          samples.push([now, cam.target[0] - b[0], cam.target[2] - b[2]]);
          while (samples.length && now - samples[0][0] > 90) samples.shift();
        }
        lastX = x; lastY = y;
      } else if (mode === "tapzoom" && p.length === 1) {
        var dy = p[0][1] - sy; moved = Math.max(moved, Math.abs(dy));
        cam.distance = clampD(g.dist0 * Math.exp(-dy * 0.008));   // drag down = closer, up = farther
        pin(A, sx, sy);
      } else if (mode === "two" && p.length >= 2) {
        var dx = p[1][0] - p[0][0], dyy = p[1][1] - p[0][1], d = Math.hypot(dx, dyy) || 1, a = Math.atan2(dyy, dx);
        var m = [(p[0][0] + p[1][0]) / 2, (p[0][1] + p[1][1]) / 2];
        var v0 = p[0][1] - g.p0[0][1], v1 = p[1][1] - g.p0[1][1];
        if (!g.kind) {
          var sep = Math.abs(d - g.d0), turn = Math.abs(a - g.a0) * g.d0 / 2, lift = Math.min(Math.abs(v0), Math.abs(v1));
          var level = Math.abs(dyy) < Math.abs(dx) * 0.8;   // fingers side by side
          if (level && v0 * v1 > 0 && lift > 10 && sep < lift * 0.6 && turn < lift * 0.6) g.kind = "tilt";
          else if (sep > 8 || turn > 8 || Math.hypot(m[0] - g.m0[0], m[1] - g.m0[1]) > 8) g.kind = "pinch";
        }
        if (cam.ground) {                                     // eye level: pinch = lens zoom, drag = look
          var deg = g.fov0 * 180 / Math.PI * g.d0 / d;
          cam.fov = Math.max(20, Math.min(75, deg)) * Math.PI / 180;
          cam.lookBy(m[0] - lastX, m[1] - lastY);
        } else if (g.kind === "tilt") {
          cam.phi = Math.max(0.06, Math.min(1.53, g.ph0 + (v0 + v1) / 2 * 0.005));   // up = toward the horizon
        } else if (g.kind === "pinch") {
          cam.distance = clampD(g.dist0 * g.d0 / d);
          var da = a - g.a0; da -= Math.round(da / (2 * Math.PI)) * 2 * Math.PI;
          cam.theta = g.th0 + da;                             // the map turns with the fingers
          pin(g.A, m[0], m[1]);                               // about the point between them
        }
        lastX = m[0]; lastY = m[1];
        if (g.kind) g.tap = 0;
      }
    }, { capture: true, passive: false });

    function end(e) {
      stopIt(e);
      var p = pts(e), now = Date.now();
      if (mode === "two") {
        if (p.length === 1) {
          if (g.tap && now - g.tap < 260 && !cam.ground) { zoomAt(null, 2); mode = null; return; }   // two-finger tap
          startOne(p[0]); moved = 99;                          // carry on with one finger (not a tap)
          return;
        }
        if (p.length === 0) mode = null;
        return;
      }
      if (p.length) return;
      if (mode === "pan") {
        var tap = moved < 10 && now - t0 < 350;
        if (tap) {
          if (cam.ground || viewer._clickDropArmed) {
            var dbl = cam.ground && lastTap && now - lastTap.t < 320 && Math.hypot(sx - lastTap.x, sy - lastTap.y) < 40;
            synth("click", sx, sy); if (dbl) synth("dblclick", sx, sy);
            lastTap = dbl ? null : { t: now, x: sx, y: sy, A: null };
          } else lastTap = { t: now, x: sx, y: sy, A: A };
        } else {
          lastTap = null;
          var t = performance.now();
          if (!cam.ground && samples.length > 1 && t - samples[samples.length - 1][0] < 60) {
            var span = (samples[samples.length - 1][0] - samples[0][0]) / 1000 || 0.016, vx = 0, vz = 0;
            samples.forEach(function (s, i) { if (i) { vx += s[1]; vz += s[2]; } });
            vel = [vx / span, vz / span]; vlast = 0;
            var cap = cam.distance * 3; var sp = Math.hypot(vel[0], vel[1]);
            if (sp > cap) { vel[0] *= cap / sp; vel[1] *= cap / sp; }
            requestAnimationFrame(glide);
          }
        }
      } else if (mode === "tapzoom") {
        if (moved < 10) zoomAt(A, 0.5);                       // plain double tap: zoom in there
        lastTap = null;
      }
      mode = null;
    }
    cv.addEventListener("touchend", end, { capture: true, passive: false });
    cv.addEventListener("touchcancel", function (e) { stopIt(e); mode = null; }, { capture: true, passive: false });

    // mouse wheel / trackpad: zoom toward the cursor (the template zooms toward the screen centre)
    var wA = null, wAt = 0, wXY = [0, 0];
    cv.addEventListener("wheel", function (e) {
      if (!e.ctrlKey && !e.metaKey && !bigView()) {           // in the page: the wheel scrolls the page; Ctrl + wheel zooms
        e.stopImmediatePropagation(); wheelHint(); return;
      }
      if (cam.ground) return;                                 // eye level keeps the template's lens zoom
      stopIt(e); stopGlide(); cam._anim = null;
      var now = performance.now();
      if (!wA || now - wAt > 250 || Math.hypot(e.clientX - wXY[0], e.clientY - wXY[1]) > 4) wA = anchor(e.clientX, e.clientY);
      wAt = now; wXY = [e.clientX, e.clientY];
      var dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY;
      cam.distance = clampD(cam.distance * Math.exp(Math.max(-0.5, Math.min(0.5, dy * 0.0018))));
      pin(wA, e.clientX, e.clientY);
    }, { capture: true, passive: false });
    cv.addEventListener("mousedown", stopGlide, { capture: true });
  }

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
    try { touchNav(); } catch (e) {}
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
