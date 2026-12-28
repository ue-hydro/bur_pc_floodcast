/* Floodcast public site: language toggle, staleness check, optional map. No cookies, no trackers. */
(function () {
  "use strict";
  var root = document.documentElement;
  var LOCALE = { pt: "pt-PT", en: "en-GB", es: "es-ES" };
  var FC = { subs: [], t0: null, t1: null, epoch: null, last: 0, LOOP_MS: 30000, speed: 1, started: false };  // 72 h in 30 s at 1x
  var SCN = { cur: "central", subs: [] };

  var langs = (root.getAttribute("data-langs") || "pt").split(",");
  var def = root.getAttribute("data-default-lang") || langs[0];
  var stored = null;
  try { stored = window.localStorage.getItem("floodcast-lang"); } catch (e) {}
  function setLang(l) {
    if (langs.indexOf(l) < 0) l = def;
    root.setAttribute("data-lang", l);
    root.setAttribute("lang", l);
    var b = document.querySelectorAll(".langtoggle button");
    for (var i = 0; i < b.length; i++) b[i].setAttribute("aria-pressed", b[i].getAttribute("data-set") === l ? "true" : "false");
    try { window.localStorage.setItem("floodcast-lang", l); } catch (e) {}
    localTimes(l);
    var fr = document.querySelector("#anim-card iframe");
    if (fr) setFrameLang(fr, l);
  }
  // Pass the language to the FLUXOS viewer through the iframe URL hash. Before the (lazy) iframe
  // has loaded, only rewrite its src attribute: touching contentWindow would navigate about:blank.
  function setFrameLang(fr, l) {
    if (fr.dataset.loaded === "1") { try { fr.contentWindow.location.hash = "lang=" + l; } catch (e) {} return; }
    var src = fr.getAttribute("src") || "";
    if (src) fr.setAttribute("src", src.split("#")[0] + "#lang=" + l);
  }
  function fmt(iso, l) {
    try {
      return new Date(iso).toLocaleString(LOCALE[l] || "en-GB",
        { timeZone: "Europe/Lisbon", day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
    } catch (e) { return ""; }
  }
  function localTimes(l) {
    var sh = document.querySelectorAll("time.short[datetime]");
    for (var q = 0; q < sh.length; q++) {
      try {
        sh[q].textContent = new Date(sh[q].getAttribute("datetime")).toLocaleString(LOCALE[l] || "pt-PT",
          { timeZone: "Europe/Lisbon", weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
      } catch (e) {}
    }
    var t = document.querySelectorAll("time[datetime]:not(.short)");
    for (var i = 0; i < t.length; i++) {
      var s = t[i].querySelector(".local");
      if (!s) { s = document.createElement("span"); s.className = "local"; t[i].appendChild(s); }
      var iso = t[i].getAttribute("datetime");
      var f = fmt(iso, l);
      var same = false;
      try {
        var o = { hour: "2-digit", minute: "2-digit", hour12: false };
        same = new Date(iso).toLocaleTimeString("en-GB", Object.assign({ timeZone: "Europe/Lisbon" }, o)) ===
               new Date(iso).toLocaleTimeString("en-GB", Object.assign({ timeZone: "UTC" }, o));
      } catch (e) {}
      s.textContent = f && !same ? " (" + f + (l === "en" ? ", Lisbon time" : ", hora de Lisboa") + ")" : "";
    }
  }
  var initial = stored && langs.indexOf(stored) >= 0 ? stored : (langs.indexOf("en") >= 0 && !stored && /^en/i.test(navigator.language || "") ? "en" : def);
  setLang(initial);
  var btns = document.querySelectorAll(".langtoggle button");
  for (var i = 0; i < btns.length; i++) btns[i].addEventListener("click", function () { setLang(this.getAttribute("data-set")); });

  // animation speed for every chart, map and the 3-D view (one shared clock); remembered per visitor
  (function () {
    var btns = document.querySelectorAll(".fc-speed button[data-speed]");
    if (!btns.length) return;
    function pick(v) {
      FC.speed = parseFloat(v) || 0;
      Array.prototype.forEach.call(btns, function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-speed") === v ? "true" : "false"); });
    }
    var v0 = "1";
    try { var st = localStorage.getItem("fc-speed"); if (st !== null && document.querySelector('.fc-speed button[data-speed="' + st + '"]')) v0 = st; } catch (e) {}
    pick(v0);
    Array.prototype.forEach.call(btns, function (b) {
      b.addEventListener("click", function () {
        var v = b.getAttribute("data-speed"); pick(v);
        try { localStorage.setItem("fc-speed", v); } catch (e) {}
      });
    });
  })();

  // light/dark theme: light by default, the visitor's choice is remembered
  var tbtn = document.querySelector(".themetoggle");
  if (tbtn) tbtn.addEventListener("click", function () {
    var dark = root.getAttribute("data-theme") !== "dark";
    if (dark) root.setAttribute("data-theme", "dark"); else root.removeAttribute("data-theme");
    try { localStorage.setItem("floodcast-theme", dark ? "dark" : "light"); } catch (e) {}
  });

  // ---- live progress of the cycle being computed (polls api/progress.json) ----------------
  var progEl = document.getElementById("progress");
  if (progEl) {
    var PT = {
      pt: { h: "Cálculo em curso", precip: "Avaliação da precipitação", hydrology: "Modelo hidrológico (SUMMA–mizuRoute)",
            hydraulics: "Modelo hidrodinâmico (FLUXOS)", started: "início", eta: "previsto", done: "concluído",
            skipped: "não necessário", failed: "falhou", pending: "a aguardar", results: "Resultados atualizados previstos às",
            cycle: "ciclo", next: "Próxima atualização prevista", last: "Último cálculo concluído" },
      en: { h: "Computation in progress", precip: "Precipitation evaluation", hydrology: "Hydrological model (SUMMA–mizuRoute)",
            hydraulics: "Hydrodynamic model (FLUXOS)", started: "started", eta: "expected", done: "done",
            skipped: "not needed", failed: "failed", pending: "waiting", results: "Updated results expected at",
            cycle: "cycle", next: "Next update expected", last: "Last computation finished" },
      es: { h: "Cálculo en curso", precip: "Evaluación de la precipitación", hydrology: "Modelo hidrológico (SUMMA–mizuRoute)",
            hydraulics: "Modelo hidrodinámico (FLUXOS)", started: "inicio", eta: "previsto", done: "completado",
            skipped: "no necesario", failed: "falló", pending: "en espera", results: "Resultados actualizados previstos a las",
            cycle: "ciclo", next: "Próxima actualización prevista", last: "Último cálculo terminado" }
    };
    function hm(iso) {
      if (!iso) return "–";
      try { return new Date(iso).toLocaleTimeString(LOCALE[root.getAttribute("data-lang")] || "pt-PT", { timeZone: "Europe/Lisbon", hour: "2-digit", minute: "2-digit" }); }
      catch (e) { return iso.substr(11, 5); }
    }
    var lastDoc = null;
    function renderProgress(d) {
      lastDoc = d;
      var t = PT[root.getAttribute("data-lang")] || PT.pt;
      if (!d || !d.stages) { progEl.hidden = true; return; }
      if (d.state !== "running") {
        progEl.hidden = !d.finished_utc;
        progEl.className = "progress idle";
        progEl.innerHTML = '<span>' + t.last + ': <b>' + hm(d.finished_utc) + '</b></span>' +
          (d.next_update_expected_utc ? '<span>' + t.next + ': <b>' + hm(d.next_update_expected_utc) + '</b></span>' : "");
        return;
      }
      progEl.hidden = false; progEl.className = "progress running";
      var rows = ["precip", "hydrology", "hydraulics"].map(function (k) {
        var st = d.stages[k] || { state: "pending", pct: 0 };
        var pct = st.state === "done" ? 100 : (st.pct || 0);
        var meta = st.state === "running"
          ? t.started + " " + hm(st.started_utc) + " · " + t.eta + " " + hm(st.eta_utc) + (st.detail ? " · " + st.detail : "")
          : (t[st.state] || st.state) + (st.finished_utc && st.state === "done" ? " " + hm(st.finished_utc) : "");
        return '<div class="pg-row pg-' + st.state + '"><span class="pg-name">' + t[k] + '</span>' +
          '<span class="pg-bar"><i style="width:' + pct + '%"></i></span><span class="pg-pct">' + pct + '%</span>' +
          '<span class="pg-meta">' + meta + '</span></div>';
      }).join("");
      progEl.innerHTML = '<div class="pg-head"><strong>' + t.h + '</strong> <span class="muted">' + t.cycle + " " +
        (d.cycle || "").substr(0, 13).replace("T", " ") + ' UTC</span>' +
        (d.results_expected_utc ? '<span class="pg-res">' + t.results + ' <b>' + hm(d.results_expected_utc) + '</b></span>' : "") +
        '</div>' + rows;
    }
    function pollProgress() {
      fetch(progEl.getAttribute("data-src") + "?t=" + Date.now(), { cache: "no-store" })
        .then(function (r) { return r.ok ? r.json() : null; }).then(renderProgress).catch(function () {});
    }
    pollProgress(); setInterval(pollProgress, 8000);
    new MutationObserver(function () { renderProgress(lastDoc); }).observe(root, { attributes: true, attributeFilter: ["data-lang"] });
  }

  // drop the "now" label a line at a time until it touches no other chart label
  function nowClear(svg, tx) {
    var others = [].slice.call(svg.querySelectorAll("text")).filter(function (t) {
      return t !== tx && !t.closest("g.now") && t.style.visibility !== "hidden"; });
    var steps = ["1em", "2.2em", "3.4em", "4.6em"];
    for (var i = 0; i < steps.length; i++) {
      tx.setAttribute("dy", steps[i]);
      var r = tx.getBoundingClientRect();
      if (!r.width) return;
      if (!others.some(function (t) { var q = t.getBoundingClientRect();
        return q.width && r.left < q.right + 3 && r.right + 3 > q.left && r.top < q.bottom && r.bottom > q.top; })) return;
    }
    tx.setAttribute("dy", "1em");
  }
  // ---- "now" reference line on every time chart, moving with the clock ------------------
  function nowLines() {
    var svgs = document.querySelectorAll("svg.chart[data-cursor]"), s = Date.now() / 1000;
    var word = { pt: "agora", en: "now", es: "ahora" }[root.getAttribute("data-lang")] || "agora";
    for (var i = 0; i < svgs.length; i++) {
      var svg = svgs[i], c; try { c = JSON.parse(svg.getAttribute("data-cursor")); } catch (e) { continue; }
      var n = c.t.length, x = null;
      if (s >= c.t[0] && s <= c.t[n - 1]) {
        for (var j = 1; j < n; j++) if (s <= c.t[j]) { var f = (s - c.t[j - 1]) / ((c.t[j] - c.t[j - 1]) || 1); x = c.x[j - 1] + f * (c.x[j] - c.x[j - 1]); break; }
      }
      var g = svg.querySelector("g.now");
      if (!g) {
        g = document.createElementNS("http://www.w3.org/2000/svg", "g"); g.setAttribute("class", "now");
        var ln = document.createElementNS("http://www.w3.org/2000/svg", "line");
        ln.setAttribute("y1", c.y0); ln.setAttribute("y2", c.y1);
        var tx = document.createElementNS("http://www.w3.org/2000/svg", "text");
        tx.setAttribute("dy", "1em"); tx.setAttribute("y", c.y0 + 2);  // inside the plot, beside the line (never above the chart)
        g.appendChild(ln); g.appendChild(tx); svg.appendChild(g);
      }
      g.style.display = x == null ? "none" : "";
      if (x != null) {
        g.firstChild.setAttribute("x1", x); g.firstChild.setAttribute("x2", x);
        var right = x > c.x[0] + 0.8 * (c.x[n - 1] - c.x[0]);   // near the right edge: label on the left of the line
        g.lastChild.setAttribute("x", right ? x - 4 : x + 4); g.lastChild.setAttribute("text-anchor", right ? "end" : "start");
        g.lastChild.textContent = word;
        nowClear(svg, g.lastChild);
      }
    }
  }
  nowLines(); setInterval(nowLines, 30000);
  new MutationObserver(nowLines).observe(root, { attributes: true, attributeFilter: ["data-lang"] });

  var upd = document.body.getAttribute("data-updated");
  var stale = document.getElementById("stale");
  if (upd && stale) {
    var age = (Date.now() - Date.parse(upd)) / 36e5;
    if (age > 18) stale.classList.add("on");
  }

  // Highlight the jump-bar link of the section in view.
  var jl = document.querySelectorAll(".jumpbar a[data-target]");
  if (jl.length && window.IntersectionObserver) {
    var byId = {};
    for (var j = 0; j < jl.length; j++) byId[jl[j].getAttribute("data-target")] = jl[j];
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) {
          for (var k in byId) byId[k].classList.remove("active");
          var a = byId[e.target.id] || byId[e.target.getAttribute("data-jump")]; if (a) { a.classList.add("active"); if (a.scrollIntoView && a.parentNode.scrollWidth > a.parentNode.clientWidth) a.parentNode.scrollLeft = a.offsetLeft - 40; }
        }
      });
    }, { rootMargin: "-45% 0px -50% 0px" });
    for (var id in byId) { var sec = document.getElementById(id); if (sec) io.observe(sec); }
    if (byId["flood-group"]) ["map-card", "anim-card"].forEach(function (sid) {   // 3.1 / 3.2 belong to section 3
      var el = document.getElementById(sid); if (el) { el.setAttribute("data-jump", "flood-group"); io.observe(el); }
    });
  }


  // ---- Q&A chat (only when the site was built with publish.chat_endpoint) -------------
  var chatUrl = document.body.getAttribute("data-chat");
  if (chatUrl) initChat(chatUrl);
  function initChat(endpoint) {
    var T = {
      pt: { teaser: "Tem dúvidas sobre a previsão? Pergunte aqui ao assistente.", sub: "Assistente IA · responde com base nesta previsão",
            open: "Pergunte o que quiser sobre esta previsão", openSub: "Assistente IA · aberto a todos · em PT, ES ou EN", title: "Pergunte sobre esta previsão", ph: "Escreva a sua pergunta…", send: "Enviar",
            note: "Respostas geradas por IA (Claude) a partir desta previsão experimental; podem conter erros. Informação indicativa, não substitui as comunicações oficiais. Em emergência ligue 112.",
            hello: "Olá! Posso explicar a previsão atual para o rio Sado em Alcácer do Sal. O que quer saber?",
            wait: "A pensar…", fail: "Sem resposta de momento. Em emergência ligue 112.",
            sugg: ["Há risco de cheia nos próximos dias?", "Quando é o pico do caudal?", "Quanto vai chover?", "Como funciona este sistema?"] },
      en: { teaser: "Questions about the forecast? Ask the assistant here.", sub: "AI assistant · answers from this forecast",
            open: "Ask anything about this forecast", openSub: "AI assistant · open to everyone · in PT, ES or EN", title: "Ask about this forecast", ph: "Type your question…", send: "Send",
            note: "Answers are AI-generated (Claude) from this experimental forecast and may be wrong. Guidance only; it does not replace official communications. In an emergency call 112.",
            hello: "Hi! I can explain the current forecast for the Sado river at Alcácer do Sal. What would you like to know?",
            wait: "Thinking…", fail: "No answer right now. In an emergency call 112.",
            sugg: ["Is there a flood risk in the coming days?", "When will the flow peak?", "How much rain is expected?", "How does this system work?"] },
      es: { teaser: "¿Dudas sobre la previsión? Pregunte aquí al asistente.", sub: "Asistente IA · responde a partir de esta previsión",
            open: "Pregunte lo que quiera sobre esta previsión", openSub: "Asistente IA · abierto a todos · en PT, ES o EN", title: "Pregunte sobre esta previsión", ph: "Escriba su pregunta…", send: "Enviar",
            note: "Respuestas generadas por IA (Claude) a partir de esta previsión experimental; pueden contener errores. Información orientativa, no sustituye a las comunicaciones oficiales. En emergencias llame al 112.",
            hello: "¡Hola! Puedo explicar la previsión actual del río Sado en Alcácer do Sal. ¿Qué quiere saber?",
            wait: "Pensando…", fail: "Sin respuesta en este momento. En emergencias llame al 112.",
            sugg: ["¿Hay riesgo de inundación en los próximos días?", "¿Cuándo será la punta de caudal?", "¿Cuánta lluvia se espera?", "¿Cómo funciona este sistema?"] }
    };
    function L() { var l = root.getAttribute("data-lang"); return T[l] ? l : "pt"; }
    var history = [];
    var btn = document.createElement("button");
    btn.type = "button"; btn.className = "chat-fab"; btn.setAttribute("aria-expanded", "false"); btn.setAttribute("aria-controls", "chat-panel");
    var panel = document.createElement("section");
    panel.id = "chat-panel"; panel.className = "chat-panel"; panel.hidden = true; panel.setAttribute("role", "dialog"); panel.setAttribute("aria-label", "Chat");
    panel.innerHTML = '<header><span class="c-head"><strong class="c-title"></strong><span class="c-sub"></span></span>' +
      '<button type="button" class="c-close" aria-label="Fechar / Close">✕</button></header>' +
      '<div class="c-log" aria-live="polite"></div><div class="c-sugg"></div>' +
      '<form class="c-form"><textarea rows="2" maxlength="600" required></textarea><button type="submit" class="c-send"></button></form>' +
      '<p class="c-note"></p>';
    document.body.appendChild(btn); document.body.appendChild(panel);
    var teaser = document.createElement("div");
    teaser.className = "chat-teaser"; teaser.hidden = true;
    teaser.innerHTML = '<button type="button" class="t-txt"></button><button type="button" class="t-x" aria-label="✕">✕</button>';
    document.body.appendChild(teaser);
    teaser.querySelector(".t-txt").addEventListener("click", function () { open(true); });
    teaser.querySelector(".t-x").addEventListener("click", function () {
      hideTeaser(); try { sessionStorage.setItem("fc-teaser", "1"); } catch (e) {}
    });
    function hideTeaser() { teaser.hidden = true; btn.classList.remove("pulse"); }
    var log = panel.querySelector(".c-log"), form = panel.querySelector(".c-form"), ta = form.querySelector("textarea"), sugg = panel.querySelector(".c-sugg");
    function texts() {
      var t = T[L()];
      btn.innerHTML = '<svg class="c-ico-svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M4 4h16a2 2 0 012 2v9a2 2 0 01-2 2H9l-5 4v-4H4a2 2 0 01-2-2V6a2 2 0 012-2z"/></svg><span class="c-fab-t"><b>' + t.open + '</b><small>' + t.openSub + "</small></span>" +
        '<span class="c-fab-up" aria-hidden="true">▲</span>';
      panel.querySelector(".c-title").textContent = t.title; ta.placeholder = t.ph;
      form.querySelector(".c-send").textContent = t.send; panel.querySelector(".c-note").textContent = t.note;
      if (greetEl && !history.length) greetEl.textContent = t.hello;
      if (teaser) teaser.querySelector(".t-txt").textContent = t.teaser;
      var sub = panel.querySelector(".c-sub"); if (sub) sub.textContent = t.sub;
      sugg.innerHTML = "";
      if (!history.length) t.sugg.forEach(function (q) {
        var b = document.createElement("button"); b.type = "button"; b.textContent = q;
        b.addEventListener("click", function () { ask(q); }); sugg.appendChild(b);
      });
    }
    function bubble(role, text) {
      var d = document.createElement("div"); d.className = "c-msg c-" + role; d.textContent = text;
      log.appendChild(d); log.scrollTop = log.scrollHeight; return d;
    }
    var greetEl = null;
    function open(o) {
      panel.hidden = !o; btn.setAttribute("aria-expanded", o ? "true" : "false"); btn.classList.toggle("on", o);
      if (o && !greetEl) greetEl = bubble("assistant", T[L()].hello);
      if (o) hideTeaser();
      if (o && !panel.classList.contains("docked")) ta.focus();
    }
    btn.addEventListener("click", function () { open(panel.hidden); });
    panel.querySelector(".c-close").addEventListener("click", function () { open(false); btn.focus(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !panel.hidden) open(false); });
    var busy = false;
    function ask(q) {
      q = (q || "").trim(); if (!q || busy) return;
      busy = true; sugg.innerHTML = ""; bubble("user", q); ta.value = "";
      var pending = bubble("assistant", T[L()].wait); pending.classList.add("c-wait");
      fetch(endpoint, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, history: history.slice(-6), lang: L() }) })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          var a = (d && d.answer) || T[L()].fail;
          pending.textContent = a; pending.classList.remove("c-wait");
          history.push({ role: "user", content: q }, { role: "assistant", content: a });
        })
        .catch(function () { pending.textContent = T[L()].fail; pending.classList.remove("c-wait"); })
        .then(function () { busy = false; log.scrollTop = log.scrollHeight; });
    }
    form.addEventListener("submit", function (e) { e.preventDefault(); ask(ta.value); });
    ta.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(ta.value); } });
    new MutationObserver(texts).observe(root, { attributes: true, attributeFilter: ["data-lang"] });
    texts();
    // Minimised bar at the bottom on every screen; it opens into a panel above it. A one-time
    // hint appears after a few seconds the first time a visitor comes (dismissible).
    open(false);
    var dismissed = false; try { dismissed = sessionStorage.getItem("fc-teaser") === "1"; } catch (e) {}
    if (!dismissed) { btn.classList.add("pulse"); setTimeout(function () { btn.classList.remove("pulse"); }, 12000); }
  }

  // ---- 3-D view lock. 26 Dec 2026: open (unlocked) at start on computers, where the page still scrolls with the
  // mouse wheel (the viewer zooms only with Ctrl + wheel); locked on phones, where one finger must scroll the page
  Array.prototype.forEach.call(document.querySelectorAll(".webglwrap"), function (wrap) {
    var b = wrap.querySelector(".viewlock");  // inside .viewctl, still within the wrapper
    if (!b) return;
    if (Math.min(window.innerWidth, window.innerHeight) < 600 || (navigator.maxTouchPoints > 1 && window.innerWidth < 900)) {
      wrap.classList.add("locked"); b.setAttribute("aria-pressed", "true");
    }
    b.addEventListener("click", function () {
      var locked = !wrap.classList.contains("locked");
      wrap.classList.toggle("locked", locked);
      b.setAttribute("aria-pressed", locked ? "true" : "false");
      sendLock(wrap);
    });
    var fr = wrap.querySelector("iframe");   // the viewer blocks only camera input while locked; its own controls stay usable
    if (fr) fr.addEventListener("load", function () { setTimeout(function () { sendLock(wrap); }, 300); });
  });
  function sendLock(wrap) {
    var fr = wrap.querySelector("iframe");
    try { if (fr && fr.contentWindow) fr.contentWindow.postMessage({ type: "fluxos-lock", locked: wrap.classList.contains("locked") }, "*"); } catch (e) {}
  }

  // ---- layer shown on the 3-D view follows the shared bar (depth = live water; others draped on the ground)
  var LAYER3D = "depth";
  function sendLayer(k) {
    LAYER3D = k || "depth";
    var fr = document.querySelector("#anim-card iframe");
    try { if (fr && fr.contentWindow) fr.contentWindow.postMessage({ type: "fluxos-layer", layer: LAYER3D }, "*"); } catch (e) {}
  }

  // ---- rain button on the 3-D viewer: on = rain falls as forecast (none if none forecast), off = no rain
  var RAIN = true;
  function sendRain(w) { try { w.postMessage({ type: "fluxos-rain", on: RAIN }, "*"); } catch (e) {} }
  Array.prototype.forEach.call(document.querySelectorAll(".raintoggle"), function (b) {
    b.addEventListener("click", function () {
      RAIN = !RAIN;
      b.setAttribute("aria-pressed", RAIN ? "true" : "false");
      var fr = document.querySelector("#anim-card iframe");
      if (fr && fr.contentWindow) sendRain(fr.contentWindow);
      if (popWin && !popWin.closed) sendRain(popWin);
    });
  });

  // ---- sun button on the 3-D viewer: on = sun follows the simulation time, off = full daylight
  var SUN = false;   // default: full daylight; on = real local light at the forecast time
  function sendSun(w) { try { w.postMessage({ type: "fluxos-sun", follow: SUN }, "*"); } catch (e) {} }
  Array.prototype.forEach.call(document.querySelectorAll(".suntoggle"), function (b) {
    b.addEventListener("click", function () {
      SUN = !SUN;
      b.setAttribute("aria-pressed", SUN ? "true" : "false");
      var fr = document.querySelector("#anim-card iframe");
      if (fr && fr.contentWindow) sendSun(fr.contentWindow);
      if (popWin && !popWin.closed) sendSun(popWin);
    });
  });

  // ---- live webcam(s) beside section 4: polite refresh - at most once per data-refresh seconds,
  // only while this tab is visible and the panel is on screen (the image is the owner's server's).
  Array.prototype.forEach.call(document.querySelectorAll("figure.webcam[data-src]"), function (fig) {
    var img = fig.querySelector("img"), tEl = fig.querySelector(".wc-time");
    var src = fig.getAttribute("data-src"), every = Math.max(60, +fig.getAttribute("data-refresh") || 120) * 1000;
    var upd = {}, err = {}; try { upd = JSON.parse(fig.getAttribute("data-upd")); err = JSON.parse(fig.getAttribute("data-err")); } catch (e) {}
    var onScreen = true, last = 0, pending = false;
    function lang() { return root.getAttribute("data-lang") || "pt"; }
    function load(force) {
      if (pending || document.hidden || !onScreen) return;
      if (!force && Date.now() - last < every) return;
      pending = true; last = Date.now();
      var bucket = Math.floor(Date.now() / every);   // same URL within an interval: browser cache, not their server
      var probe = new Image();
      probe.onload = function () {
        pending = false; img.src = probe.src; fig.classList.remove("wc-off");
        var loc = lang() === "en" ? "en-GB" : lang() + "-PT", now = new Date();
        var dm = now.toLocaleDateString(loc, { day: "2-digit", month: "2-digit", timeZone: "Europe/Lisbon" });
        var hm = now.toLocaleTimeString(loc, { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Lisbon" });
        if (tEl) tEl.textContent = "— " + dm + " " + hm;   // when this image was fetched (Lisbon time)
        if (dlg && dlg.open) { big.src = img.src; setTitle(); }
      };
      probe.onerror = function () { pending = false; fig.classList.add("wc-off"); if (tEl) tEl.textContent = err[lang()] || err.pt || ""; };
      probe.src = src + (src.indexOf("?") < 0 ? "?" : "&") + "t=" + bucket;
    }
    // enlarged view: same image (no extra request); keeps refreshing while open
    var dlg = fig.querySelector(".wc-dlg"), big = dlg && dlg.querySelector("img"), fsb = fig.querySelector(".wcfs");
    function setTitle() {
      var cap = fig.querySelector("figcaption"), t = dlg.querySelector(".wc-dlg-t");
      if (cap && t) t.innerHTML = cap.innerHTML;   // keeps the language spans (only the chosen one shows)
    }
    if (dlg && fsb) {
      fsb.addEventListener("click", function () {
        if (!img.src) return;
        big.src = img.src; setTitle();
        if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
        onScreen = true; load(false);
      });
      dlg.querySelector(".wc-close").addEventListener("click", function () { dlg.close ? dlg.close() : dlg.removeAttribute("open"); });
      dlg.addEventListener("click", function (ev) { if (ev.target === dlg) dlg.close(); });   // click outside the image closes
    }
    if (window.IntersectionObserver) {
      new IntersectionObserver(function (es) { onScreen = es[0].isIntersecting || !!(dlg && dlg.open); if (onScreen) load(false); }, { rootMargin: "200px" }).observe(fig);
    }
    document.addEventListener("visibilitychange", function () { if (!document.hidden) load(false); });
    setInterval(function () { load(false); }, 15000);   // checks often, fetches only when the interval has passed
    load(true);
  });

  // ---- 3-D view: all controls visible from the start (28 Dec 2026); the icon, shown on phones only, folds them.
  // Their lower edge goes to the style sheet (--ctlb), so the full-screen rain/flow/tide panel starts below them
  Array.prototype.forEach.call(document.querySelectorAll(".webglwrap .viewctl"), function (box) {
    var wrap = box.closest(".webglwrap");
    function edge() { wrap.style.setProperty("--ctlb", (box.offsetHeight ? box.offsetTop + box.offsetHeight : 0) + "px"); }
    edge();
    if (window.ResizeObserver) new ResizeObserver(edge).observe(box);
    window.addEventListener("resize", edge);
  });
  Array.prototype.forEach.call(document.querySelectorAll(".viewctl .vc-toggle"), function (b) {
    b.addEventListener("click", function () {
      var box = b.closest(".viewctl"), open = box.classList.toggle("collapsed") === false;
      b.setAttribute("aria-expanded", open ? "true" : "false");
    });
  });
  Array.prototype.forEach.call(document.querySelectorAll(".webglwrap .wgfs"), function (b) {
    b.addEventListener("click", function () {
      var wrap = b.closest(".webglwrap"), d = document;
      var fsEl = d.fullscreenElement || d.webkitFullscreenElement;
      if (fsEl) { (d.exitFullscreen || d.webkitExitFullscreen).call(d); return; }
      if (wrap.classList.contains("wg-fs")) { wgFallback(wrap, false); return; }
      var req = wrap.requestFullscreen || wrap.webkitRequestFullscreen, pr = null;
      try { pr = req ? req.call(wrap) : null; } catch (e) { pr = null; req = null; }
      if (!req) wgFallback(wrap, true);   // no element full screen (iPhone): fill the window instead
      else if (pr && pr.catch) pr.catch(function () { wgFallback(wrap, true); });
    });
  });

  // a tap on the locked 3-D view (phones: the page scrolls with one finger) opens it full screen
  window.addEventListener("message", function (ev) {
    var d = ev.data; if (!d || d.type !== "fluxos-explore") return;
    Array.prototype.forEach.call(document.querySelectorAll(".webglwrap"), function (w) {
      var fr = w.querySelector("iframe"), b = w.querySelector(".wgfs");
      if (fr && b && fr.contentWindow === ev.source && w.classList.contains("locked") && !w.classList.contains("wg-fs")) b.click();
    });
  });

  // full window instead of full screen (no element full screen, or the browser refused it); Esc leaves
  function wgFallback(wrap, on) {
    wrap.classList.toggle("wg-fs", on);
    document.documentElement.classList.toggle("wg-fs-on", on);
    document.dispatchEvent(new Event("fc-wgfs"));
  }
  document.addEventListener("keydown", function (ev) {
    var w = document.querySelector(".webglwrap.wg-fs");
    if (w && ev.key === "Escape") wgFallback(w, false);
  });

  // ---- vertical exaggeration slider on the 3-D viewer: 0 = none (real proportions), e = (1 + e) x real
  var EXAG = 0;
  function sendExag(w) { try { w.postMessage({ type: "fluxos-exag", extra: EXAG }, "*"); } catch (e) {} }
  Array.prototype.forEach.call(document.querySelectorAll(".exagslider"), function (sl) {
    var out = sl.parentElement.querySelector(".exagv");
    sl.addEventListener("input", function () {
      EXAG = Math.max(0, +sl.value || 0);
      if (out) out.textContent = EXAG % 1 ? EXAG.toFixed(1) : String(EXAG);
      var fr = document.querySelector("#anim-card iframe");
      if (fr && fr.contentWindow) sendExag(fr.contentWindow);
      if (popWin && !popWin.closed) sendExag(popWin);
    });
  });

  // ---- viewer buttons (water, satellite, camera views, drop) inside the controls icon
  Array.prototype.forEach.call(document.querySelectorAll(".viewctl .vc-px"), function (b) {
    b.addEventListener("click", function () {
      var fr = b.closest(".webglwrap") && b.closest(".webglwrap").querySelector("iframe");
      if (fr && fr.contentWindow) { try { fr.contentWindow.postMessage({ type: "fluxos-click", id: b.getAttribute("data-id") }, "*"); } catch (e) {} }
    });
  });
  window.addEventListener("message", function (ev) {
    var d = ev.data;
    if (!d || d.type !== "fluxos-state" || !d.active) return;
    Array.prototype.forEach.call(document.querySelectorAll(".webglwrap iframe"), function (fr) {
      if (fr.contentWindow !== ev.source) return;
      if ("ground" in d.active) {
        var gw = fr.closest(".webglwrap"), was = gw.classList.contains("wg-ground");
        gw.classList.toggle("wg-ground", !!d.active.ground);
        var side = gw.querySelector(".fs-side");   // phones: fold the rain/flow/tide panel when you drop in, the walking pad needs the room
        if (d.active.ground && !was && side && (window.innerWidth < 700 || window.innerHeight < 560) && !side.classList.contains("folded")) side.querySelector(".fs-fold").click();
      }
      Array.prototype.forEach.call(fr.closest(".webglwrap").querySelectorAll(".vc-px"), function (b) {
        var id = b.getAttribute("data-id");
        if (id in d.active) b.setAttribute("aria-pressed", d.active[id] ? "true" : "false");
      });
    });
  });

  // ---- 3-D viewer in its own pop-up window, driven by this page's clock
  var popWin = null;
  Array.prototype.forEach.call(document.querySelectorAll("button.popout"), function (b) {
    b.addEventListener("click", function () {
      var w = Math.min(1600, screen.availWidth - 40), h = Math.min(1000, screen.availHeight - 60);
      var url = b.getAttribute("data-src").split("#")[0] + "#lang=" + root.getAttribute("data-lang");
      popWin = window.open(url, "floodcast-fluxos-3d", "popup=yes,width=" + w + ",height=" + h);
      if (popWin) { popWin.focus(); setTimeout(function () { sendSun(popWin); if (EXAG !== 1) sendExag(popWin); }, 6000); }
    });
  });

  // ---- FLUXOS animation <-> hydrograph sync (the viewer posts its simulation time) ------
  var animCard = document.getElementById("anim-card");
  if (animCard) {
    var fEl = animCard.querySelector(".anim-forcing"), forc = null, views = null;
    try { var vEl = animCard.querySelector(".anim-views"); views = vEl ? JSON.parse(vEl.textContent) : null; } catch (e) { views = null; }
    try { forc = fEl ? JSON.parse(fEl.textContent) : null; } catch (e) { forc = null; }
    var frame = animCard.querySelector("iframe"), nowEl = document.querySelector(".an-val");
    if (views && frame) scnSwitch(animCard, function (k) {
      var v = views[k]; if (!v) return;
      frame.dataset.loaded = "";
      frame.setAttribute("src", v.src + "#lang=" + root.getAttribute("data-lang"));
      var pb = animCard.querySelector("button.popout"); if (pb) pb.setAttribute("data-src", v.src);
      if (v.forcing) forc = { start: v.forcing.sim_start_utc, inflow: v.forcing.inflow, rain: v.forcing.rain };
      if (popWin && !popWin.closed) popWin.location.href = v.src + "#lang=" + root.getAttribute("data-lang");
    });
    if (frame) frame.addEventListener("load", function () {
      try { if (frame.contentWindow.location.href.indexOf("about:") === 0) return; } catch (e) {}
      frame.dataset.loaded = "1";
      setTimeout(function () { sendSun(frame.contentWindow); sendRain(frame.contentWindow); sendLayer(LAYER3D); }, 1500);
    });
    function valAt(arr, key, t, step) {
      if (!arr || !arr.length) return null;
      if (!step) {  // linear interpolation (hydrograph)
        if (t <= arr[0].t_s) return arr[0][key];
        for (var i = 1; i < arr.length; i++) if (t <= arr[i].t_s) {
          var f = (t - arr[i - 1].t_s) / ((arr[i].t_s - arr[i - 1].t_s) || 1);
          return arr[i - 1][key] + f * (arr[i][key] - arr[i - 1][key]);
        }
        return arr[arr.length - 1][key];
      }
      var v = 0; for (var j = 0; j < arr.length; j++) if (arr[j].t_s <= t) v = arr[j][key]; return v;  // step (rain)
    }
    if (forc) {
      var f0 = Date.parse(forc.start), lastPost = 0;
      var fEnd = f0;
      (forc.inflow || []).concat(forc.rain || []).forEach(function (r) { fEnd = Math.max(fEnd, f0 + r.t_s * 1000); });
      var outEl = animCard.querySelector(".outsim");
      fcRegister(f0, fEnd, function (epoch) {
        var t = Math.max(0, (epoch - Date.parse(forc.start)) / 1000), now = Date.now();
        var last = (forc.inflow && forc.inflow.length) ? forc.inflow[forc.inflow.length - 1].t_s : 0;
        var rel = (epoch - Date.parse(forc.start)) / 1000;
        if (outEl) outEl.hidden = !(rel < -900 || rel > last + 900);
        if (now - lastPost > 60) {
          lastPost = now;
          if (frame && frame.dataset.loaded) { try { frame.contentWindow.postMessage({ type: "fluxos-set-time", t: t }, "*"); } catch (e) {} }
          if (popWin && !popWin.closed) { try { popWin.postMessage({ type: "fluxos-set-time", t: t }, "*"); } catch (e) {} }
        }
        if (nowEl) {
          var q = valAt(forc.inflow, "q_m3s", t), r = valAt(forc.rain, "mm_h", t, true);
          nowEl.textContent = stamp(forc.start, t / 3600) + " · " + (q == null ? "–" : Math.round(q)) + " m³/s" +
            (r ? " · " + r.toFixed(1) + " mm/h" : "");
        }
      });
    }
  }

  // ---- 3-D view in full screen: a panel on the right with the forecast rain, flow and sea level at
  // the Sado mouth (press and drag on any chart = move the shared clock; the three share one time
  // axis), the Lower / Median / Upper switch and pause.
  // The view is unlocked while in full screen (mouse and keys move the camera / walk at eye level).
  (function () {
    var rainSvg = document.querySelector("svg.rainstrip[data-cursor]");
    var flowSvg = document.querySelector(".animhyd:not(.rainhead):not(.tidehead) svg.chart[data-cursor]");
    var tideSvg = document.querySelector("svg.tidestrip[data-cursor]");   // sea level at the Sado mouth (tide + surge)
    if (!rainSvg && !flowSvg && !tideSvg) return;
    var TXT = {
      pause: { pt: "Pausa", en: "Pause", es: "Pausa" }, play: { pt: "Continuar", en: "Play", es: "Continuar" },
      hint: { pt: "Arraste nos gráficos para mudar a hora", en: "Drag on the charts to change the time", es: "Arrastre en los gráficos para cambiar la hora" },
      hide: { pt: "Esconder painel", en: "Hide panel", es: "Ocultar panel" }, show: { pt: "Chuva, caudal e maré", en: "Rain, flow & tide", es: "Lluvia, caudal y marea" }
    };
    function L(k) { var l = root.getAttribute("data-lang") || "pt"; return TXT[k][l] || TXT[k].pt; }
    var SC = { central: "ce", lower: "lo", upper: "up" };
    var COL = { lo: "#7fb2e5", ce: "#ffd54a", up: "#ff7a6b", tide: "#3fd0bd" };
    var WIN = { a: Infinity, b: -Infinity };   // one time axis for all the charts (the time lines line up)
    var simWin = null;
    try {
      var fj = JSON.parse(document.querySelector("#anim-card .anim-forcing").textContent);
      if (fj && fj.start && fj.inflow && fj.inflow.length) simWin = [Date.parse(fj.start), Date.parse(fj.start) + fj.inflow[fj.inflow.length - 1].t_s * 1000];
    } catch (e) {}
    function headOf(svg) {   // the strip's own title (keeps its language spans)
      var h = svg && svg.closest(".animhyd") && svg.closest(".animhyd").querySelector(".animhyd-head strong");
      return h ? h.innerHTML : "";
    }
    function inset(svg, kind) {
      var d; try { d = JSON.parse(svg.getAttribute("data-cursor")); } catch (e) { return null; }
      var box = document.createElement("div"); box.className = "fs-inset";
      box.innerHTML = '<div class="fs-h"><b>' + headOf(svg) + '</b><span class="fs-v"></span></div><canvas></canvas>';
      var cv = box.querySelector("canvas"), vEl = box.querySelector(".fs-v");
      var t = d.t.map(function (s) { return s * 1000; }), n = t.length;
      var step = n > 1 ? t[1] - t[0] : 3600e3;
      WIN.a = Math.min(WIN.a, kind === "rain" ? t[0] - step : t[0]);   // rain values are hourly totals ending at t
      WIN.b = Math.max(WIN.b, t[n - 1]);
      var ser = {}; (d.s || []).forEach(function (sr) { ser[sr.c] = sr; });
      var unit = (d.s && d.s[0] && d.s[0].u) || "", vmax = 0, vmin = 0;
      Object.keys(ser).forEach(function (k) { ser[k].v.forEach(function (v) { if (v != null && v > vmax) vmax = v; if (v != null && v < vmin) vmin = v; }); });
      vmax = vmax > 0 ? vmax * 1.1 : 1;
      var hw = [];   // sea level: range as on the page strip (at least -1..+1 m) and the high tides it marks
      if (kind === "tide") {
        vmin = Math.min(vmin, -1); vmax = Math.max(vmax / 1.1, 1);
        Array.prototype.forEach.call(svg.querySelectorAll("circle.hw"), function (cEl) {
          var cx = +cEl.getAttribute("cx");
          for (var i = 0; i < n; i++) if (Math.abs(d.x[i] - cx) < 0.15 && ser.tide && ser.tide.v[i] != null) { hw.push([t[i], ser.tide.v[i]]); break; }
        });
      }
      var P = { l: 34, r: 8, t: 6, b: 18 };
      function geom() {
        var w = cv.clientWidth, h = cv.clientHeight, dpr = window.devicePixelRatio || 1;
        if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
        return { w: w, h: h, dpr: dpr, x0: P.l, x1: w - P.r, y0: P.t, y1: h - P.b };
      }
      function X(g, e) { return g.x0 + (g.x1 - g.x0) * (e - WIN.a) / ((WIN.b - WIN.a) || 1); }
      function Y(g, v) { return g.y1 - (g.y1 - g.y0) * (v - vmin) / ((vmax - vmin) || 1); }
      function fmt(v) {
        if (v == null) return "–";
        if (kind === "tide") return (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(2) + " " + unit;
        return (unit === "mm/h" ? v.toFixed(1) : String(Math.round(v))) + " " + unit;
      }
      function valAt(k, e) {
        var s = ser[k]; if (!s) return null;
        if (kind === "rain") { for (var i = 0; i < n; i++) if (e > t[i] - step && e <= t[i]) return s.v[i]; return 0; }
        if (kind === "tide" && (e < t[0] || e > t[n - 1])) return null;   // no sea level outside its own window
        if (e <= t[0]) return s.v[0];
        for (var j = 1; j < n; j++) if (e <= t[j]) {
          if (s.v[j - 1] == null || s.v[j] == null) return s.v[e - t[j - 1] < t[j] - e ? j - 1 : j];
          var f = (e - t[j - 1]) / ((t[j] - t[j - 1]) || 1); return s.v[j - 1] + f * (s.v[j] - s.v[j - 1]);
        }
        return s.v[n - 1];
      }
      function draw(epoch) {
        if (!box.isConnected || !box.offsetParent) return;
        var g = geom(), c = cv.getContext("2d"), cur = kind === "tide" ? "tide" : (SC[SCN.cur] || "ce"), l = root.getAttribute("data-lang") || "pt";
        var ta = WIN.a, tb = WIN.b;
        c.setTransform(g.dpr, 0, 0, g.dpr, 0, 0); c.clearRect(0, 0, g.w, g.h);
        c.font = "10px system-ui,sans-serif"; c.textBaseline = "middle";
        if (kind === "flow" && simWin) {   // period simulated by FLUXOS (water moves only inside it)
          c.fillStyle = "rgba(120,160,220,.13)";
          var a = Math.max(g.x0, X(g, simWin[0])), b = Math.min(g.x1, X(g, simWin[1]));
          if (b > a) c.fillRect(a, g.y0, b - a, g.y1 - g.y0);
        }
        // days: a line at each Lisbon midnight, weekday + day under the axis
        c.strokeStyle = "rgba(255,255,255,.12)"; c.fillStyle = "#9fb0c8"; c.textAlign = "center";
        for (var e = ta - (ta % 3600e3); e <= tb; e += 3600e3) {
          var hh; try { hh = +new Date(e).toLocaleString("en-GB", { timeZone: "Europe/Lisbon", hour: "2-digit", hour12: false }); } catch (x) { hh = new Date(e).getUTCHours(); }
          if (hh % 24 !== 0) continue;
          var xm = X(g, e); c.beginPath(); c.moveTo(xm, g.y0); c.lineTo(xm, g.y1); c.stroke();
          var lab; try { lab = new Date(e + 12 * 3600e3).toLocaleDateString(LOCALE[l] || "pt-PT", { timeZone: "Europe/Lisbon", weekday: "short", day: "numeric" }); } catch (x) { lab = ""; }
          var xl = Math.min(g.x1 - 20, X(g, e + 12 * 3600e3)); if (xl > g.x0 + 10) c.fillText(lab, xl, g.h - 8);
        }
        c.textAlign = "right";
        if (kind === "tide") {   // top and bottom of the range, and the mean sea level (0) as a dashed line
          var sg = function (v) { return (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(1); };
          c.fillText(sg(vmax), g.x0 - 4, g.y0 + 4); c.fillText(sg(vmin), g.x0 - 4, g.y1 - 2); c.fillText("0", g.x0 - 4, Y(g, 0));
          c.strokeStyle = "rgba(255,255,255,.3)"; c.setLineDash([3, 3]); c.beginPath(); c.moveTo(g.x0, Y(g, 0)); c.lineTo(g.x1, Y(g, 0)); c.stroke(); c.setLineDash([]);
        } else { c.fillText(String(unit === "mm/h" ? +vmax.toFixed(1) : Math.round(vmax)), g.x0 - 4, g.y0 + 4); c.fillText("0", g.x0 - 4, g.y1); }
        c.strokeStyle = "rgba(255,255,255,.35)"; c.beginPath(); c.moveTo(g.x0, g.y1); c.lineTo(g.x1, g.y1); c.stroke();
        if (kind === "tide") {   // one series (not a scenario), high tides as dots
          if (ser.tide) {
            c.strokeStyle = COL.tide; c.lineWidth = 2; c.beginPath();
            var pen = false;
            for (var it = 0; it < n; it++) { var vt = ser.tide.v[it]; if (vt == null) { pen = false; continue; } var xt = X(g, t[it]), yt = Y(g, vt); if (pen) c.lineTo(xt, yt); else c.moveTo(xt, yt); pen = true; }
            c.stroke(); c.lineWidth = 1;
            c.fillStyle = COL.tide; hw.forEach(function (p) { c.beginPath(); c.arc(X(g, p[0]), Y(g, p[1]), 3, 0, 6.3); c.fill(); });
          }
        } else if (kind === "rain") {   // bars of the chosen scenario; the other two as faint outlines
          ["lo", "up", "ce"].filter(function (k) { return k !== cur; }).concat([cur]).forEach(function (k) {
            var s = ser[k]; if (!s) return;
            var on = k === cur;
            for (var i = 0; i < n; i++) {
              var v = s.v[i]; if (!v) continue;
              var xa = X(g, t[i] - step) + 0.5, xb = X(g, t[i]) - 0.5, y = Y(g, v);
              if (on) { c.fillStyle = "#5aa9ff"; c.fillRect(xa, y, Math.max(0.8, xb - xa), g.y1 - y); }
              else { c.strokeStyle = "rgba(255,255,255,.22)"; c.strokeRect(xa, y, Math.max(0.8, xb - xa), g.y1 - y); }
            }
          });
        } else {
          ["lo", "up", "ce"].forEach(function (k) {
            var s = ser[k]; if (!s || k === cur) return;
            c.strokeStyle = "rgba(255,255,255,.28)"; c.lineWidth = 1; line(s);
          });
          if (ser[cur]) { c.strokeStyle = COL[cur]; c.lineWidth = 2.2; line(ser[cur]); c.lineWidth = 1; }
        }
        function line(s) { c.beginPath(); for (var i = 0; i < n; i++) { var x = X(g, t[i]), y = Y(g, s.v[i] || 0); if (i) c.lineTo(x, y); else c.moveTo(x, y); } c.stroke(); }
        if (epoch >= ta && epoch <= tb) {   // the time line, with a handle to grab
          var xc = X(g, epoch);
          c.strokeStyle = "#fff"; c.lineWidth = 2; c.beginPath(); c.moveTo(xc, g.y0); c.lineTo(xc, g.y1); c.stroke(); c.lineWidth = 1;
          c.fillStyle = "#fff"; c.beginPath(); c.arc(xc, g.y0 + 4, 4.5, 0, 6.3); c.fill();
        }
        vEl.textContent = fmt(valAt(cur, epoch));
      }
      var drag = false;
      function seek(ev) {
        var g = geom(), r = cv.getBoundingClientRect();
        var f = Math.max(0, Math.min(1, (ev.clientX - r.left - g.x0) / ((g.x1 - g.x0) || 1)));
        fcSeek(WIN.a + f * (WIN.b - WIN.a));
      }
      cv.addEventListener("pointerdown", function (ev) { drag = true; fcHold(); try { cv.setPointerCapture(ev.pointerId); } catch (e) {} seek(ev); ev.preventDefault(); });
      cv.addEventListener("pointermove", function (ev) { if (drag) seek(ev); });
      ["pointerup", "pointercancel", "lostpointercapture"].forEach(function (k) { cv.addEventListener(k, function () { drag = false; }); });
      FC_FS.push(draw);
      box._draw = draw;
      return box;
    }
    var built = null, wasLocked = null;
    function build(wrap) {
      var p = document.createElement("div"); p.className = "fs-side";
      var bar = document.createElement("div"); bar.className = "fs-top";
      var sw = document.querySelector(".scnsw");
      if (sw) { sw = sw.cloneNode(true); sw.removeAttribute("id"); sw.classList.add("fs-scn"); bar.appendChild(sw); }
      var play = document.createElement("button"); play.type = "button"; play.className = "fs-play";
      function playLbl() { play.innerHTML = FC.paused ? '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M7 4.5v15l12.5-7.5z"/></svg>'
                                                   : '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M6 4h4.5v16H6zM13.5 4H18v16h-4.5z"/></svg>'; play.title = FC.paused ? L("play") : L("pause"); play.setAttribute("aria-label", play.title); }
      play.addEventListener("click", function () { FC.paused = !FC.paused; playLbl(); });
      playLbl(); bar.appendChild(play);
      var fold = document.createElement("button"); fold.type = "button"; fold.className = "fs-fold"; fold.innerHTML = "&#9660;";
      fold.addEventListener("click", function () { p.classList.toggle("folded"); fold.innerHTML = p.classList.contains("folded") ? "&#9664; " + L("show") : "&#9660;"; fold.title = p.classList.contains("folded") ? "" : L("hide"); });
      fold.title = L("hide");
      bar.appendChild(fold);
      if (window.innerWidth < 700 || window.innerHeight < 560) setTimeout(function () { fold.click(); }, 0);   // phones, upright or on their side: start folded
      p.appendChild(bar);
      var body = document.createElement("div"); body.className = "fs-body";
      [[rainSvg, "rain"], [flowSvg, "flow"], [tideSvg, "tide"]].forEach(function (a) { if (a[0]) { var b = inset(a[0], a[1]); if (b) body.appendChild(b); } });
      var hint = document.createElement("div"); hint.className = "fs-hint"; body.appendChild(hint);
      p.appendChild(body);
      ["pointerdown", "wheel", "keydown"].forEach(function (k) { p.addEventListener(k, function (e) { e.stopPropagation(); }); });
      wrap.appendChild(p);
      scnSwitch(p, function () { if (FC.epoch != null) FC_FS.forEach(function (f) { f(FC.epoch); }); });
      return { el: p, hint: hint, playLbl: playLbl, wrap: wrap };
    }
    function fsEl() { return document.fullscreenElement || document.webkitFullscreenElement || document.querySelector(".webglwrap.wg-fs"); }
    function onChange() {
      var el = fsEl();
      if (el && el.classList && el.classList.contains("webglwrap")) {
        if (!built || built.wrap !== el) built = build(el);
        built.hint.textContent = L("hint"); built.playLbl();
        wasLocked = el.classList.contains("locked");
        if (wasLocked) { el.classList.remove("locked"); sendLock(el); var lb = el.querySelector(".viewlock"); if (lb) lb.setAttribute("aria-pressed", "false"); }
        var fr = el.querySelector("iframe");
        setTimeout(function () { try { fr.contentWindow.focus(); } catch (e) {} if (FC.epoch != null) FC_FS.forEach(function (f) { f(FC.epoch); }); }, 250);
      } else if (built) {
        FC.paused = false;
        var w = built.wrap;
        if (wasLocked) { w.classList.add("locked"); sendLock(w); var lb2 = w.querySelector(".viewlock"); if (lb2) lb2.setAttribute("aria-pressed", "true"); }
        wasLocked = null;
      }
    }
    document.addEventListener("fullscreenchange", onChange);
    document.addEventListener("webkitfullscreenchange", onChange);
    document.addEventListener("fc-wgfs", onChange);
    window.addEventListener("resize", function () { if (built && FC.epoch != null) FC_FS.forEach(function (f) { f(FC.epoch); }); });
  })();

  var mapEl = document.getElementById("map");
  var dataEl = document.getElementById("map-data");
  if (mapEl && dataEl) {
    var cfg; try { cfg = JSON.parse(dataEl.textContent); } catch (e) { cfg = null; }
    if (cfg && cfg.scenarios && cfg.scenarios.length) loadLeaflet(function () { initMap(cfg); });
  } else initLayers();
  var amaps = document.querySelectorAll(".amap");
  if (amaps.length) loadLeaflet(function () { for (var k = 0; k < amaps.length; k++) initAnimMap(amaps[k]); });

  // ---- chart text: keep it legible (>= ~12 px on screen) whatever the chart's displayed width, and hide
  // labels that would then collide (time / value ticks go first; thresholds, titles and markers stay)
  function fitChart(svg) {
    var vb = svg.viewBox && svg.viewBox.baseVal, bx = svg.getBoundingClientRect();
    if (!vb || !vb.width || !bx.width || !bx.height) return;
    var sc = Math.min(bx.width / vb.width, bx.height / vb.height);   // real drawing scale (letterboxing included)
    var k = Math.min(1.8, Math.max(1, 12.5 / (15 * sc)));
    svg.style.setProperty("--fk", k.toFixed(3));
    var texts = [].slice.call(svg.querySelectorAll("text")).filter(function (t) { return !t.closest("g.now"); });
    texts.forEach(function (t) { t.style.visibility = ""; });
    var tick = function (t) { return !t.getAttribute("class") || t.classList.contains("t-lbl"); };
    texts.sort(function (a, b) { return (tick(a) ? 1 : 0) - (tick(b) ? 1 : 0); });   // stable: DOM order within a group
    var kept = [], sr = svg.getBoundingClientRect();
    texts.forEach(function (t) {
      var r = t.getBoundingClientRect();
      if (!r.width) return;
      var hit = kept.some(function (q) { return r.left < q.right + 4 && r.right + 4 > q.left && r.top < q.bottom && r.bottom > q.top; });
      var out = r.left < sr.left - 40 || r.right > sr.right + 40;   // far outside the chart box
      if ((hit || out) && tick(t)) { t.style.visibility = "hidden"; return; }
      kept.push(r);
    });
  }
  function fitCharts() { [].forEach.call(document.querySelectorAll("svg.chart"), fitChart); }
  if (window.ResizeObserver) {
    var chartRO = new ResizeObserver(function (es) { es.forEach(function (e) { fitChart(e.target); }); });
    [].forEach.call(document.querySelectorAll("svg.chart"), function (s) { chartRO.observe(s); });
  }
  var fitT; window.addEventListener("resize", function () { clearTimeout(fitT); fitT = setTimeout(function () { fitCharts(); nowLines(); }, 150); });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { fitCharts(); nowLines(); });
  fitCharts(); nowLines();
  var wcmaps = document.querySelectorAll(".wcmap");
  if (wcmaps.length) loadLeaflet(function () { for (var k = 0; k < wcmaps.length; k++) initCamMap(wcmaps[k]); });
  // hover label drawn on <body> (fixed position), so it is never clipped by a small map's box
  function outsideTip(marker, text) {
    var tip = null;
    function show() {
      var pe = marker.getElement && marker.getElement();
      if (!pe) return;
      if (!tip) { tip = document.createElement("div"); tip.className = "fc-outtip"; tip.textContent = text; document.body.appendChild(tip); }
      var r = pe.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
      var x = Math.max(6, Math.min(window.innerWidth - w - 6, r.left + r.width / 2 - w / 2));
      var y = r.top - h - 8; if (y < 6) y = r.bottom + 8;
      tip.style.left = x + "px"; tip.style.top = y + "px"; tip.style.visibility = "visible";
    }
    function hide() { if (tip) tip.style.visibility = "hidden"; }
    marker.on("mouseover", show); marker.on("mouseout", hide);
    marker.on("click", function () { if (tip && tip.style.visibility === "visible") hide(); else show(); });
    window.addEventListener("scroll", hide, true);
  }
  function initCamMap(el) {   // small inset: where the webcam is (and which way it looks)
    var L = window.L, lat = +el.getAttribute("data-lat"), lon = +el.getAttribute("data-lon");
    var map = L.map(el, { scrollWheelZoom: false, zoomControl: false, attributionControl: true, dragging: false, doubleClickZoom: false, boxZoom: false, keyboard: false }).setView([lat, lon], 13);
    addBasemaps(map);
    var v = el.getAttribute("data-view");
    if (v !== null) {
      var a = (+v) * Math.PI / 180, d = 0.006;
      L.polyline([[lat, lon], [lat + d * Math.cos(a), lon + d * Math.sin(a) / Math.cos(lat * Math.PI / 180)]],
                 { color: "#ffd54f", weight: 3, dashArray: "4 4" }).addTo(map);
    }
    var dot = L.circleMarker([lat, lon], { radius: 7, color: "#fff", weight: 2, fillColor: "#c62828", fillOpacity: 1 }).addTo(map);
    outsideTip(dot, el.getAttribute("data-name"));   // the inset is too small: label floats outside the map
    setTimeout(function () { map.invalidateSize(); }, 80);
    if (window.ResizeObserver) new ResizeObserver(function () { map.invalidateSize(); map.setView([lat, lon], 13); }).observe(el);
  }
  var gmaps = document.querySelectorAll(".gmap");
  if (gmaps.length) loadLeaflet(function () { for (var k = 0; k < gmaps.length; k++) initGaugeMap(gmaps[k]); });
  // ---- section 3: where forecast and measurement are compared (APA gauge + model river cells) ----
  function initGaugeMap(el) {
    var L = window.L, lat = +el.getAttribute("data-lat"), lon = +el.getAttribute("data-lon"), cells = [], dom = [];
    try { cells = JSON.parse(el.getAttribute("data-cells")) || []; } catch (e) {}
    try { dom = JSON.parse(el.getAttribute("data-bounds")) || []; } catch (e) {}
    var map = L.map(el, { scrollWheelZoom: false, zoomSnap: 0.25 }).setView([lat + 0.003, lon - 0.004], 13.75);
    addBasemaps(map);
    if (dom.length === 2 && dom[0][0] !== null) {
      L.rectangle(dom, { color: "#ffffff", weight: 1.5, dashArray: "6 4", fill: false, interactive: false }).addTo(map);
    }
    cells.forEach(function (ring) {
      L.polygon(ring, { color: "#ffb300", weight: 1, fillColor: "#ffd54f", fillOpacity: 0.45 }).addTo(map);
    });
    L.circleMarker([lat, lon], { radius: 8, color: "#fff", weight: 2, fillColor: "#c62828", fillOpacity: 1 }).addTo(map)
      .bindTooltip(el.getAttribute("data-name"), { permanent: true, direction: "top", offset: [0, -9] });
    var home = function () { map.setView([lat + 0.003, lon - 0.004], 13.75); };
    addRecenter(map, home);
    setTimeout(function () { map.invalidateSize(); }, 80);
    if (window.ResizeObserver) new ResizeObserver(function () { map.invalidateSize(); home(); }).observe(el);
  }

  var leafletQueue;  // (hoisted; must not be re-initialised after the first loadLeaflet call)
  function loadLeaflet(cb) {
    if (window.L) { cb(); return; }
    if (leafletQueue) { leafletQueue.push(cb); return; }
    leafletQueue = [cb];
    loadLeafletOnce(function () { var q = leafletQueue; for (var i = 0; i < q.length; i++) q[i](); });
  }
  function loadLeafletOnce(cb) {
    var css = document.createElement("link");
    css.rel = "stylesheet"; css.href = "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.css";
    css.integrity = "sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="; css.crossOrigin = "";
    document.head.appendChild(css);
    var s = document.createElement("script");
    s.src = "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.js";
    s.integrity = "sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="; s.crossOrigin = "";
    s.onload = function () { addExpandHook(); cb(); };
    document.head.appendChild(s);
  }
  // ---- every map gets an expand button (full screen with its title, slider and legend)
  var FS_TIP = { pt: "Expandir mapa", en: "Expand map", es: "Ampliar mapa" };
  var FS_OUT = { pt: "Sair do ecrã inteiro", en: "Exit full screen", es: "Salir de pantalla completa" };
  var FS_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/></svg>';
  var FS_SVG_OUT = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" d="M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5"/></svg>';
  function fsElement() { return document.fullscreenElement || document.webkitFullscreenElement || null; }
  function addExpandHook() {
    var L = window.L;
    if (!L || L.__fsHook) return;
    L.__fsHook = true;
    L.Map.addInitHook(function () {
      var map = this, el = map.getContainer();
      if (el.closest(".wcmap")) return;   // the webcam inset has its own enlarge button
      var box = el.closest(".animmap, .panel, #map-card") || el.parentNode;
      var c = L.control({ position: "topleft" });
      c.onAdd = function () {
        var b = L.DomUtil.create("a", "leaflet-bar mapfs");
        b.href = "#"; b.setAttribute("role", "button");
        function label() {
          var on = fsElement() === box || box.classList.contains("fs-fallback"), lg = root.getAttribute("data-lang") || "pt";
          b.innerHTML = on ? FS_SVG_OUT : FS_SVG; b.title = (on ? FS_OUT : FS_TIP)[lg]; b.setAttribute("aria-label", b.title);
        }
        function after() { label(); setTimeout(function () { map.invalidateSize(); }, 120); }
        L.DomEvent.on(b, "click", function (e) {
          L.DomEvent.stop(e);
          var req = box.requestFullscreen || box.webkitRequestFullscreen;
          if (fsElement() === box) { (document.exitFullscreen || document.webkitExitFullscreen).call(document); return; }
          if (box.classList.contains("fs-fallback")) { box.classList.remove("fs-fallback"); el.classList.remove("fs-target"); after(); return; }
          el.classList.add("fs-target");
          function fallback() { box.classList.add("fs-fallback"); after(); }   // no Fullscreen API (iPhone) or refused: whole-window overlay
          if (!req) { fallback(); return; }
          var done = false;
          function fb() { if (!done && fsElement() !== box) { done = true; fallback(); } }
          try { var pr = req.call(box); if (pr && pr.catch) pr.catch(fb); } catch (err) { fb(); }
          setTimeout(fb, 700);   // some embedded views neither grant nor refuse
        });
        document.addEventListener("fullscreenchange", function () { if (fsElement() !== box) el.classList.remove("fs-target"); after(); });
        document.addEventListener("webkitfullscreenchange", function () { if (fsElement() !== box) el.classList.remove("fs-target"); after(); });
        document.addEventListener("keydown", function (ev) {
          if (ev.key === "Escape" && box.classList.contains("fs-fallback")) { box.classList.remove("fs-fallback"); el.classList.remove("fs-target"); after(); }
        });
        label();
        return b;
      };
      c.addTo(map);
    });
  }
  // ---- animated maps: rain per sub-basin, flow per river reach ------------------------
  var RAMP = ["#f7fbff", "#c6dbef", "#6baed6", "#2171b5", "#08306b"];
  var FLOWRAMP = ["#ffffcc", "#a1dab4", "#41b6c4", "#2c7fb8", "#253494"];
  function hex(c) { return [parseInt(c.substr(1, 2), 16), parseInt(c.substr(3, 2), 16), parseInt(c.substr(5, 2), 16)]; }
  function ramp(stops, t) {
    t = Math.max(0, Math.min(1, t)); var x = t * (stops.length - 1), i = Math.min(Math.floor(x), stops.length - 2), f = x - i;
    var a = hex(stops[i]), b = hex(stops[i + 1]);
    return "rgb(" + [0, 1, 2].map(function (k) { return Math.round(a[k] + (b[k] - a[k]) * f); }).join(",") + ")";
  }
  function propId(p) { return p.hruId != null ? p.hruId : (p.segId != null ? p.segId : p.id); }
  function stamp(cycleIso, h) {
    var d = new Date(Date.parse(cycleIso) + h * 36e5), l = root.getAttribute("data-lang");
    try {
      return d.toLocaleString(LOCALE[l] || "en-GB", { timeZone: "Europe/Lisbon", weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
    } catch (e) { return d.toISOString().substr(0, 16).replace("T", " ") + " UTC"; }
  }

  // ---- One shared, always-running clock ---------------------------------------------------
  // Every animated element (rain map, reach-flow map, chart cursors, the 3-D flood viewer)
  // registers here and is driven by the same looping forecast time. No play buttons: it runs
  // all the time; dragging any slider just moves the shared clock, which then carries on.
  // (FC is defined further down with the shared-clock helpers; it is declared here because
  //  sections above register with it while the script is still running top to bottom)
  function fcRegister(t0, t1, set) {
    FC.subs.push({ t0: t0, t1: t1, set: set });
    var win = document.getElementById("clockwin");
    if (win && !FC.win) FC.win = [Date.parse(win.getAttribute("data-start")), Date.parse(win.getAttribute("data-end"))];
    if (FC.win) { FC.t0 = FC.win[0]; FC.t1 = FC.win[1]; }   // every component plays the same 72 h
    else {
      FC.t0 = FC.t0 == null ? t0 : Math.min(FC.t0, t0);
      FC.t1 = FC.t1 == null ? t1 : Math.max(FC.t1, t1);
    }
    if (FC.epoch == null) FC.epoch = FC.t0;
    if (!FC.started) { FC.started = true; requestAnimationFrame(fcTick); }
  }
  function fcSeek(epoch) { FC.epoch = epoch; fcApply(); }
  // While the mouse/finger is held on any time bar or chart, the clock stays where it is put;
  // it carries on only once released.
  function fcHold() { FC.hold = true; }
  function fcRelease() { FC.hold = false; }
  document.addEventListener("pointerdown", function (ev) {
    if (ev.target && ev.target.closest && ev.target.closest("input.slider")) fcHold();
  }, true);
  window.addEventListener("pointerup", fcRelease, true);
  window.addEventListener("pointercancel", fcRelease, true);
  window.addEventListener("blur", fcRelease);
  document.addEventListener("change", function (ev) { if (ev.target && ev.target.matches && ev.target.matches("input.slider")) fcRelease(); }, true);
  function fcApply() {
    for (var i = 0; i < FC.subs.length; i++) { try { FC.subs[i].set(FC.epoch); } catch (e) {} }
    cursorAll(FC.epoch);
    clockBadges(FC.epoch);
    for (var k = 0; k < FC_FS.length; k++) { try { FC_FS[k](FC.epoch); } catch (e) {} }
  }
  var FC_FS = [];   // full-screen 3-D panel charts (drawn on every clock step while shown)
  // date + time of the shown moment on every map and on the 3-D view (Lisbon time)
  var CB_LAST = null;
  function clockBadges(epoch) {
    var key = Math.floor(epoch / 60000) + root.getAttribute("data-lang");   // update once per minute of forecast time
    if (key === CB_LAST) return;
    CB_LAST = key;
    var l = root.getAttribute("data-lang"), txt = "";
    try { txt = new Date(epoch).toLocaleString(LOCALE[l] || "pt-PT", { timeZone: "Europe/Lisbon", weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }); } catch (e) {}
    var els = document.querySelectorAll(".clockbadge");
    for (var i = 0; i < els.length; i++) els[i].textContent = "🕒 " + txt;
  }
  function addClockBadge(map) {
    var L = window.L, c = L.control({ position: "topright" });
    c.onAdd = function () { return L.DomUtil.create("div", "clockbadge"); };
    c.addTo(map); CB_LAST = null;
    var el = c.getContainer(), corner = el.parentNode;   // first in the top-right corner, above the layer button
    if (corner && corner.firstChild !== el) corner.insertBefore(el, corner.firstChild);
    if (FC.epoch != null) clockBadges(FC.epoch);   // fill straight away, not only on the next tick
  }
  function fcTick(now) {
    var dt = FC.last ? Math.min(250, now - FC.last) : 0; FC.last = now;
    var span = FC.t1 - FC.t0;
    if (span > 0 && !document.hidden && !FC.hold && !FC.paused) {   // held = a time bar/chart is being dragged; paused = full-screen pause button
      FC.epoch += dt * FC.speed / FC.LOOP_MS * span;
      if (FC.epoch > FC.t1) FC.epoch = FC.t0;
      fcApply();
    }
    requestAnimationFrame(fcTick);
  }
  function nearest(epochs, e) {
    var b = 0; for (var i = 0; i < epochs.length; i++) if (epochs[i] <= e) b = i; return b;
  }
  function cursorAll(epochMs) {
    var svgs = document.querySelectorAll("svg.chart[data-cursor]");
    for (var i = 0; i < svgs.length; i++) cursorOn(svgs[i], epochMs);
  }
  // Vertical time cursor on a chart.
  function cursorOn(svg, epochMs) {
    var c; try { c = JSON.parse(svg.getAttribute("data-cursor")); } catch (e) { return; }
    var s = epochMs / 1000, n = c.t.length, line = svg.querySelector("line.cursor"), x = null;
    if (s >= c.t[0] && s <= c.t[n - 1]) {
      for (var i = 1; i < n; i++) if (s <= c.t[i]) { var f = (s - c.t[i - 1]) / ((c.t[i] - c.t[i - 1]) || 1); x = c.x[i - 1] + f * (c.x[i] - c.x[i - 1]); break; }
    }
    if (!line) {
      line = document.createElementNS("http://www.w3.org/2000/svg", "line");
      line.setAttribute("class", "cursor"); line.setAttribute("y1", c.y0); line.setAttribute("y2", c.y1);
      svg.appendChild(line);
    }
    line.style.display = x == null ? "none" : "";
    if (x != null) { line.setAttribute("x1", x); line.setAttribute("x2", x); }
  }
  // ---- basemaps: same choice on every map, remembered for the visit -------------------------
  var BASEMAPS = {
    "OpenStreetMap": ["https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "&copy; OpenStreetMap contributors" }],
    "Satélite / Satellite": ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      { maxZoom: 19, attribution: "Tiles &copy; Esri — Source: Esri, Maxar, Earthstar Geographics, GIS User Community" }],
    // Esri Light Gray Canvas (no key; CARTO's free tiles now return "API key required")
    "Claro / Light": ["https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
      { maxZoom: 19, maxNativeZoom: 16, attribution: "Tiles &copy; Esri — Esri, HERE, Garmin, &copy; OpenStreetMap contributors" },
      "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}"],
    "Topográfico / Topographic": ["https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
      { maxZoom: 17, attribution: "&copy; OpenStreetMap contributors, SRTM | &copy; OpenTopoMap (CC-BY-SA)" }]
  };
  var BASE_MAPS = [], BASE_SYNC = { busy: false };
  function addBasemaps(map) {
    var L = window.L, layers = {}, chosen = "Satélite / Satellite";   // satellite by default
    try { chosen = sessionStorage.getItem("fc-basemap-v2") || chosen; } catch (e) {}
    Object.keys(BASEMAPS).forEach(function (k) {
      var b = BASEMAPS[k], base = L.tileLayer(b[0], b[1]);
      layers[k] = b[2] ? L.layerGroup([base, L.tileLayer(b[2], { maxZoom: b[1].maxZoom, maxNativeZoom: b[1].maxNativeZoom })]) : base;   // optional label overlay
    });
    (layers[chosen] || layers["Satélite / Satellite"]).addTo(map);
    var ctl = L.control.layers(layers, null, { position: "topright", collapsed: true }).addTo(map);
    map.on("baselayerchange", function (ev) {   // the same basemap on every map of the page
      if (BASE_SYNC.busy) return;   // our own changes below fire this event again on the other maps
      BASE_SYNC.busy = true;
      try {
        try { sessionStorage.setItem("fc-basemap-v2", ev.name); } catch (e) {}
        BASE_MAPS.forEach(function (o) {
          if (o.map === map || o.map.hasLayer(o.layers[ev.name])) return;
          Object.keys(o.layers).forEach(function (k) { if (o.map.hasLayer(o.layers[k])) o.map.removeLayer(o.layers[k]); });
          o.layers[ev.name].addTo(o.map);
        });
      } finally { BASE_SYNC.busy = false; }
    });
    BASE_MAPS.push({ map: map, layers: layers });
    return ctl;
  }
  // overlay label in the three site languages (the inactive ones are hidden by the page CSS)
  function tri(pt, es, en) {
    return '<span lang="pt">' + pt + '</span><span lang="es">' + es + '</span><span lang="en">' + en + "</span>";
  }
  // Reference layers shared by the rain and flow maps: sub-basin limits and the model river network
  // (dashed), switched with tick boxes that are always visible on the map (bottom left).
  var REF_STYLE = {   // readable on the satellite default and on the street basemaps
    basin: { color: "#ffd54f", weight: 2.4, opacity: 0.95, fill: false },
    basins: { color: "#ffffff", weight: 0.9, opacity: 0.75, fill: false },
    rivers: { color: "#4fc3f7", weight: 1.6, opacity: 0.95, dashArray: "5 4", lineCap: "butt" }
  };
  var REF_FILE = { basin: "basin.geojson", basins: "hrus.geojson", rivers: "rivers.geojson" };
  var REF_LABEL = {
    basin: ["Bacia hidrográfica", "Cuenca hidrográfica", "River basin"],
    basins: ["Sub-bacias", "Subcuencas", "Sub-basins"],
    rivers: ["Rede hidrográfica", "Red hidrográfica", "River network"]
  };
  // ⌖ button under the zoom buttons: back to the area of interest
  function addRecenter(map, home) {
    var L = window.L, c = L.control({ position: "topleft" });
    c.onAdd = function () {
      var b = L.DomUtil.create("a", "leaflet-bar recenter");
      b.href = "#"; b.setAttribute("role", "button"); b.innerHTML = "⌖";
      b.title = { pt: "Recentrar na área", en: "Recentre on the area", es: "Recentrar en el área" }[root.getAttribute("data-lang")] || "Recentrar";
      L.DomEvent.on(b, "click", function (e) { L.DomEvent.stop(e); home(); });
      return b;
    };
    c.addTo(map);
  }
  function refLayers(map, geoSrc, show, onBasin) {
    var L = window.L, base = geoSrc.replace(/[^\/]*$/, ""), keys = ["basin", "basins", "rivers"];
    var box = L.control({ position: "bottomright" });   // right side, above the map credits
    box.onAdd = function () {
      var div = L.DomUtil.create("div", "reftoggles");
      div.innerHTML = keys.map(function (k) {
        return '<label><input type="checkbox" data-ref="' + k + '"' + (show[k] ? " checked" : "") + '><i class="rt-' + k + '"></i>' +
          tri(REF_LABEL[k][0], REF_LABEL[k][1], REF_LABEL[k][2]) + "</label>";
      }).join("");
      L.DomEvent.disableClickPropagation(div); L.DomEvent.disableScrollPropagation(div);
      return div;
    };
    box.addTo(map);
    keys.forEach(function (k) {
      fetch(base + REF_FILE[k]).then(function (r) { return r.ok ? r.json() : null; })
        .then(function (g) {
          var cb = box.getContainer().querySelector('input[data-ref="' + k + '"]');
          if (!g) { cb.parentNode.style.display = "none"; return; }
          var lyr = L.geoJSON(g, { style: REF_STYLE[k], interactive: false });
          if (k === "basin" && onBasin) onBasin(lyr.getBounds());   // the whole basin sets the map view
          if (cb.checked) lyr.addTo(map);
          cb.addEventListener("change", function () { if (cb.checked) lyr.addTo(map); else map.removeLayer(lyr); });
        }).catch(function () {});
    });
    return box;
  }
  // fit a map to its area leaving room on the right for the tick-box panel (nothing hides the basin)
  // (also clear of the zoom buttons on the left, the clock badge on top and the tile credits at the bottom)
  // The tick-box panel sits bottom-right: keep either a strip on the right or a strip at the bottom
  // free for it, whichever shows the basin larger (narrow phone maps: the bottom strip).
  function fitClear(map, bounds, box) {
    var L = window.L, el = box && box.getContainer();
    var w = el ? el.offsetWidth : 160, h = el ? el.offsetHeight : 70;
    var att = map.attributionControl && map.attributionControl.getContainer();
    var cr = (att ? att.offsetHeight : 18) + 8, tl = [46, 40];
    var size = map.getSize(), opts = [];
    [[w + 14, cr], [14, cr + h + 6]].forEach(function (br) {   // panel on the right / at the bottom
      var aw = size.x - tl[0] - br[0], ah = size.y - tl[1] - br[1];
      if (aw > 40 && ah > 40) opts.push({ br: br, z: map.getBoundsZoom(bounds, false, L.point(tl[0] + br[0], tl[1] + br[1])) });
    });
    opts.sort(function (a, b) { return b.z - a.z; });
    if (opts.length) map.fitBounds(bounds, { paddingTopLeft: tl, paddingBottomRight: opts[0].br, animate: false });
    else map.fitBounds(bounds, { padding: [6, 6], animate: false });   // tiny map: the whole basin first
  }


  // ONE scenario for the whole page: every Lower / Median / Upper switch is linked, and every map,
  // chart and the 3-D viewer follows the chosen scenario.
  function scnSwitch(box, onPick) { SCN.subs.push(onPick); if (SCN.cur !== "central") onPick(SCN.cur); }
  function setScenario(k) {
    SCN.cur = k;
    Array.prototype.forEach.call(document.querySelectorAll(".scnsw .seg"), function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-scn") === k ? "true" : "false");
    });
    for (var i = 0; i < SCN.subs.length; i++) { try { SCN.subs[i](k); } catch (e) {} }
    document.documentElement.setAttribute("data-scn", k);
  }
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest ? ev.target.closest(".scnsw .seg") : null;
    if (b && !b.disabled) setScenario(b.getAttribute("data-scn"));
  });
  function initAnimMap(el) {
    var kind = el.getAttribute("data-kind"), box = el.parentNode;
    var slider = box.querySelector(".slider"), label = box.querySelector(".tlabel"), rampEl = box.querySelector(".ramp");
    Promise.all([fetch(el.getAttribute("data-src")).then(function (r) { return r.json(); }),
                 fetch(el.getAttribute("data-geo")).then(function (r) { return r.json(); })]).then(function (res) {
      var d = res[0], geo = res[1], L = window.L;
      if (kind === "rain" && d.lats) { gridRain(el, box, d, geo, slider, label, rampEl); return; }
      var ids = kind === "rain" ? d.hru_ids : d.seg_ids, vals = kind === "rain" ? d.mm : d.q_median;
      if (kind === "flow" && d.scenarios && d.scenarios.central) vals = d.scenarios.central.q_median;
      var hours = kind === "rain" ? d.end_hours : d.hours, col = {};
      for (var i = 0; i < ids.length; i++) col[ids[i]] = i;
      var vmax = 0, allVals = [vals];
      if (kind === "flow" && d.scenarios) allVals = Object.keys(d.scenarios).map(function (k) { return d.scenarios[k].q_median; });
      allVals.forEach(function (vv) { vv.forEach(function (row) { row.forEach(function (v) { if (v > vmax) vmax = v; }); }); });
      vmax = kind === "rain" ? Math.max(vmax, 2) : Math.max(vmax, 1);
      var map = L.map(el, { scrollWheelZoom: false, zoomSnap: 0.25 });
      addBasemaps(map);
      var t = 0;
      function colourOf(v) { return kind === "rain" ? ramp(RAMP, v / vmax) : ramp(FLOWRAMP, Math.log1p(v) / Math.log1p(vmax)); }
      function styleOf(f) {
        var j = col[propId(f.properties)], v = j == null ? 0 : vals[t][j];
        if (kind === "rain") return { fillColor: colourOf(v), fillOpacity: v > 0.05 ? 0.75 : 0.15, color: "#334", weight: 0.6 };
        return { color: colourOf(v), weight: 1.5 + 6 * Math.log1p(v) / Math.log1p(vmax), opacity: 0.95, lineCap: "round" };
      }
      var layer = L.geoJSON(geo, {
        style: styleOf,
        onEachFeature: function (f, lyr) {
          lyr.bindTooltip(function () {
            var j = col[propId(f.properties)], v = j == null ? 0 : vals[t][j];
            var lg = root.getAttribute("data-lang");
            var word = kind === "rain" ? { pt: "Sub-bacia ", en: "Sub-basin ", es: "Subcuenca " } : { pt: "Troço ", en: "Reach ", es: "Tramo " };
            return (word[lg] || word.pt) + propId(f.properties) + ": " + v.toFixed(kind === "rain" ? 1 : 0) + (kind === "rain" ? " mm" : " m³/s");
          }, { sticky: true });
        }
      }).addTo(map);
      map.fitBounds(layer.getBounds(), { padding: [6, 6] });
      var home1 = layer.getBounds(), refBox = null;
      refBox = refLayers(map, el.getAttribute("data-geo"), { basin: true, basins: false, rivers: false },
                         function (b) { home1 = b; fitClear(map, home1, refBox); });
      fitClear(map, home1, refBox);
      addRecenter(map, function () { fitClear(map, home1, refBox); });
      addClockBadge(map);
      if (window.ResizeObserver) new ResizeObserver(function () { map.invalidateSize(); fitClear(map, home1, refBox); }).observe(el);
      slider.max = String(hours.length - 1);
      function draw() {
        layer.setStyle(styleOf);
        var h = hours[t], h0 = kind === "rain" ? (t > 0 ? hours[t - 1] : 0) : h;
        label.textContent = kind === "rain" ? stamp(d.cycle, h0) + " → " + stamp(d.cycle, h).split(" ").pop() + "  (+" + h + " h)" : stamp(d.cycle, h) + "  (+" + h + " h)";
        slider.value = String(t);
      }
      rampEl.innerHTML = '<span>0</span><i style="background:linear-gradient(90deg,' + (kind === "rain" ? RAMP : FLOWRAMP).join(",") + ')"></i><span>' +
        (kind === "rain" ? vmax.toFixed(1) : Math.round(vmax)) + " " + rampEl.getAttribute("data-unit") + (kind === "rain" ? "" : " (log)") + "</span>";
      var ep = hours.map(function (h) { return Date.parse(d.cycle) + h * 36e5; });
      slider.addEventListener("input", function () { fcSeek(ep[+slider.value]); });
      fcRegister(ep[0], ep[ep.length - 1], function (e) { var n = nearest(ep, e); if (n !== t || !box._drawn) { t = n; box._drawn = 1; draw(); } });
      if (kind === "flow" && d.scenarios) scnSwitch(box, function (k) { if (d.scenarios[k]) { vals = d.scenarios[k].q_median; draw(); } });
    }).catch(function (e) { console.error("map failed:", e); box.style.display = "none"; });
  }

  // Rain on the native forecast grid; sub-basin outlines drawn on top for orientation.
  function gridRain(el, box, d, geo, slider, label, rampEl) {
    var MM = d.scenarios ? (d.scenarios.central || d.scenarios[Object.keys(d.scenarios)[0]]).mm : d.mm;
    var L = window.L, T = MM.length, vmax = 0;
    (d.scenarios ? Object.keys(d.scenarios).map(function (k) { return d.scenarios[k].mm; }) : [MM]).forEach(function (mm) {
      mm.forEach(function (g) { g.forEach(function (r) { r.forEach(function (v) { if (v != null && v > vmax) vmax = v; }); }); });
    });
    vmax = Math.max(vmax, 2);
    var map = L.map(el, { scrollWheelZoom: false, zoomSnap: 0.25 });
    addBasemaps(map);
    var cells = [];
    for (var y = 0; y < d.lats.length; y++) for (var x = 0; x < d.lons.length; x++) {
      var la = d.lats[y], lo = d.lons[x];
      var r = L.rectangle([[la - d.dlat / 2, lo - d.dlon / 2], [la + d.dlat / 2, lo + d.dlon / 2]],
        { stroke: true, color: "rgba(255,255,255,0.25)", weight: 0.4, fillOpacity: 0 }).addTo(map);
      (function (yy, xx, rr) { rr.bindTooltip(function () { var v = MM[t][yy][xx]; return v == null ? "–" : v.toFixed(1) + " mm"; }, { sticky: true }); })(y, x, r);
      cells.push([y, x, r]);
    }
    var home0 = L.geoJSON(geo).getBounds(), refBox = null;
    map.fitBounds(home0, { padding: [6, 6] });
    refBox = refLayers(map, el.getAttribute("data-geo"), { basin: true, basins: false, rivers: false },
                       function (b) { home0 = b; fitClear(map, home0, refBox); });
    fitClear(map, home0, refBox);
    addRecenter(map, function () { fitClear(map, home0, refBox); });
    addClockBadge(map);
    if (window.ResizeObserver) new ResizeObserver(function () { map.invalidateSize(); fitClear(map, home0, refBox); }).observe(el);
    var t = 0;
    slider.max = String(T - 1);
    function draw() {
      for (var i = 0; i < cells.length; i++) {
        var v = MM[t][cells[i][0]][cells[i][1]];
        cells[i][2].setStyle(v == null ? { fillOpacity: 0, opacity: 0 } :
          { fillColor: ramp(RAMP, 0.15 + 0.85 * v / vmax), fillOpacity: v > 0.05 ? 0.62 : 0, opacity: 1 });
      }
      var h = d.end_hours[t], h0 = t > 0 ? d.end_hours[t - 1] : 0;
      label.textContent = stamp(d.cycle, h0) + " → " + stamp(d.cycle, h).split(" ").pop() + "  (+" + h + " h)";
      slider.value = String(t);
    }
    rampEl.innerHTML = '<span>0</span><i style="background:linear-gradient(90deg,' + RAMP.join(",") + ')"></i><span>' +
      vmax.toFixed(1) + " " + rampEl.getAttribute("data-unit") + "</span>";
    var ep = d.end_hours.map(function (h) { return Date.parse(d.cycle) + h * 36e5; });
    slider.addEventListener("input", function () { fcSeek(ep[+slider.value]); });
    fcRegister(ep[0], ep[ep.length - 1], function (e) { var n = nearest(ep, e); if (n !== t || !box._drawn) { t = n; box._drawn = 1; draw(); } });
    if (d.scenarios) scnSwitch(box, function (k) { if (d.scenarios[k]) { MM = d.scenarios[k].mm; draw(); } });
  }

  // Building outlines on the flood map (tick box): each one takes the colour of the water depth the
  // model has there at the time shown. Outlines load once, on the first tick; colours per scenario.
  var BLD_COL = [null, "#ffe45c", "#ff9100", "#e0004d"];
  function buildingLayer(map, cfg) {
    var CREDIT = "© OpenStreetMap, Microsoft (ODbL)";
    var L = window.L, T = cfg.bldText, on = false, geo = null, polys = null, group = null, cache = {}, want = null, last = [];
    map.createPane("bld"); map.getPane("bld").style.zIndex = 450;   // above the water images
    var canvas = L.canvas({ pane: "bld", padding: 0.3 });
    var box = L.control({ position: "bottomright" });
    box.onAdd = function () {
      var div = L.DomUtil.create("div", "reftoggles bldtoggle");
      div.innerHTML = '<label><input type="checkbox"><i class="bk bk0"></i><span>' + T.bo_box + "</span></label>";
      L.DomEvent.disableClickPropagation(div); L.DomEvent.disableScrollPropagation(div);
      return div;
    };
    box.addTo(map);
    var cb = box.getContainer().querySelector("input"), key = document.createElement("div");   // colour key: under the map
    key.className = "depthlegend bldkey"; key.hidden = true;
    key.innerHTML = "<strong>" + T.bo_box + ":</strong>" + [1, 2, 3, 0].map(function (c) {
      return '<span><i style="background:' + (BLD_COL[c] || "#fff") + '"></i>' + T["bo_" + c] + "</span>"; }).join("");
    var after = document.querySelector("#map-card .depthlegend.dp");
    if (after) after.parentNode.insertBefore(key, after.nextSibling);
    function dry() {   // light lines on the satellite picture, dark ones on the street maps
      var sat = true;
      try { sat = /^Sat/.test(sessionStorage.getItem("fc-basemap-v2") || "Sat"); } catch (e) {}
      var near = map.getZoom() >= 15.5;   // whole town in view: faint, so the flooded ones stand out
      return { color: sat ? "#ffffff" : "#37424d", weight: near ? 0.9 : 0.5, opacity: near ? 0.8 : 0.35, fill: true, fillOpacity: 0 };
    }
    function style(c) { var near = map.getZoom() >= 15.5; return c ? { color: near ? "#3a0010" : BLD_COL[c], weight: near ? 1 : 2, opacity: 0.95, fill: true, fillColor: BLD_COL[c], fillOpacity: 0.9 } : dry(); }
    function get(url) { return fetch(url).then(function (r) { if (!r.ok) throw new Error(url); return r.json(); }); }
    function build() {
      group = L.layerGroup();
      polys = geo.b.map(function (b, i) {
        var pts = [];
        for (var k = 0; k + 1 < b[1].length; k += 2) pts.push([b[1][k], b[1][k + 1]]);
        last[i] = 0;
        var p = L.polygon(pts, Object.assign({ renderer: canvas, pane: "bld", smoothFactor: 0.5 }, dry()));
        p.bindPopup(function () { return "<strong>" + (cfg.bldUse[b[0]] || cfg.bldUse.unknown) + "</strong><br>" + T["bo_" + last[i]]; });
        return p.addTo(group);
      });
    }
    function paint(all) {
      if (!on || !polys || !want) return;
      var d = want.url ? cache[want.url] : null;
      if (want.url && !d) return;
      var cls = {}, k = want.frame;
      if (d && d.v === geo.v && k !== "none") Object.keys(d.b).forEach(function (i) { cls[i] = k === "max" ? d.b[i][0] : +(d.b[i][1].charAt(k) || 0); });
      polys.forEach(function (p, i) {
        var c = cls[i] || 0;
        if (c === last[i] && !all) return;
        last[i] = c; p.setStyle(style(c)); if (c) p.bringToFront();
      });
    }
    function load() {
      if (!on) return;
      var jobs = [];
      if (!geo) jobs.push(get(cfg.outlines).then(function (g) { if (!geo) { geo = g; build(); } }));
      if (want && want.url && !cache[want.url]) { var u = want.url; jobs.push(get(u).then(function (d) { cache[u] = d; })); }
      Promise.all(jobs).then(function () { if (on && !map.hasLayer(group)) { group.addTo(map); map.attributionControl.addAttribution(CREDIT); } paint(false); })
        .catch(function () { cb.checked = on = false; key.hidden = true; });
    }
    cb.addEventListener("change", function () {
      on = cb.checked; key.hidden = !on;
      if (on) load(); else if (group) { map.removeLayer(group); map.attributionControl.removeAttribution(CREDIT); }
    });
    map.on("baselayerchange", function () { setTimeout(function () { paint(true); }, 0); });
    var wasNear = null;
    map.on("zoomend", function () { var n = map.getZoom() >= 15.5; if (n !== wasNear) { wasNear = n; paint(true); } });
    return function (url, frame) {   // frame number, "max" or "none"
      want = { url: url || null, frame: frame };
      if (on) { if (geo && (!url || cache[url])) paint(false); else load(); }
    };
  }

  // Layer buttons above the 3-D view when the page has no flood depth map: what is draped on the 3-D
  // ground, and its legend. The scenario buttons are the page's own (scnSwitch).
  function initLayers() {
    var ctl = document.getElementById("flood-ctl"), box = document.getElementById("flood-legends");
    if (!ctl || !box) return;
    var lk = ctl.querySelector(".lkbtn"), segs = ctl.querySelectorAll(".lyr .seg"), layer = "depth", likely = false;
    function show() {
      sendLayer(likely ? "likelihood" : layer);
      if (lk) lk.setAttribute("aria-pressed", likely ? "true" : "false");
      Array.prototype.forEach.call(segs, function (b) { b.setAttribute("aria-pressed", !likely && b.getAttribute("data-layer") === layer ? "true" : "false"); });
      Array.prototype.forEach.call(box.querySelectorAll(".depthlegend"), function (el) {
        el.hidden = el.classList.contains("lk") ? !likely : likely || !el.classList.contains("ly-" + layer);
      });
    }
    Array.prototype.forEach.call(segs, function (b) {
      b.addEventListener("click", function () { layer = b.getAttribute("data-layer"); likely = false; show(); });
    });
    if (lk) lk.addEventListener("click", function () { likely = !likely; show(); });
    scnSwitch(ctl, function () { if (likely) { likely = false; } show(); });   // likelihood covers all three scenarios
  }

  function initMap(cfg) {
    var fb = document.getElementById("map-fallback"); if (fb) fb.style.display = "none";
    var L = window.L; if (!L) return;
    var card = document.getElementById("map-card");
    var map = L.map("map", { scrollWheelZoom: false, zoomSnap: 0.25 });
    addBasemaps(map);
    var overlay = null, current = null, scn = null, frame = -1, mode = "time", shownSrc = null;
    // Opening view: the simulated area fills the map. A small box (the 2 m town grid, 4 km) is fitted
    // to the map's longer side and centred on the simulated water (the river and the town), so that
    // sits in the middle of the map both ways and only hills at the top or bottom of the box are left
    // out; a large domain (the 20 m backup) is shown whole.
    var focus = null, moved = false;
    function fit(bb) {
      var b = L.latLngBounds(bb), small = (b.getEast() - b.getWest()) < 0.08;
      if (small) map.setView(focus || b.getCenter(), map.getBoundsZoom(b, true) - 0.25, { animate: false });   // one snap out: the whole width shows
      else map.fitBounds(b, { animate: false });
    }
    // centre of the water drawn in a map image (its non-transparent pixels), as a position on the map
    function findFocus(src, bb) {
      var im = new Image();
      im.onload = function () {
        try {
          var n = 200, c = document.createElement("canvas"); c.width = c.height = n;
          var g = c.getContext("2d"); g.drawImage(im, 0, 0, n, n);
          var a = g.getImageData(0, 0, n, n).data, x0 = n, x1 = -1, y0 = n, y1 = -1;
          for (var y = 0; y < n; y++) for (var x = 0; x < n; x++) if (a[(y * n + x) * 4 + 3] > 40) {
            if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
          }
          if (x1 < 0) return;
          var b = L.latLngBounds(bb), fx = (x0 + x1 + 1) / 2 / n, fy = (y0 + y1 + 1) / 2 / n;
          focus = L.latLng(b.getNorth() - fy * (b.getNorth() - b.getSouth()), b.getWest() + fx * (b.getEast() - b.getWest()));
          if (!moved && current) fit(current);
        } catch (e) {}
      };
      im.src = src;
    }
    map.on("dragstart zoomstart", function (e) { if (e.originalEvent || e.type === "dragstart") moved = true; });
    var slider = card.querySelector(".mapanim .slider"), label = card.querySelector(".mapanim .tlabel"),
        maxBtn = card.querySelector(".mapanim .maxbtn"), anim = card.querySelector(".mapanim"),
        lgDepth = card.querySelector(".depthlegend.dp"), lgLk = card.querySelector(".depthlegend.lk");
    var maxWord = { pt: "Profundidade máxima", en: "Maximum depth", es: "Profundidad máxima" };
    function setImage(src, b) {
      if (src === shownSrc) return;
      var bb = [[b.south, b.west], [b.north, b.east]];
      var next = L.imageOverlay(src, bb, { opacity: 0.85 }).addTo(map), prev = overlay;
      // remove the previous image only once the new one has loaded (no blank frame = no flicker)
      if (prev) {
        var done = false, drop = function () { if (!done) { done = true; if (map.hasLayer(prev)) map.removeLayer(prev); } };
        next.once("load", drop); next.once("error", drop); setTimeout(drop, 4000);
      }
      overlay = next; shownSrc = src;
      if (!current) { fit(bb); findFocus(src, bb); }
      current = bb;
    }
    var bld = cfg.outlines ? buildingLayer(map, cfg) : function () {};
    var layer = "depth", lgLy = card.querySelectorAll(".depthlegend.ly");
    function showLegend() {
      if (lgDepth) lgDepth.hidden = layer !== "depth" || mode === "lk";
      Array.prototype.forEach.call(lgLy, function (el) { el.hidden = !el.classList.contains("ly-" + layer) || mode === "lk"; });
    }
    function show() {
      if (!scn) return;
      sendLayer(mode === "lk" ? "likelihood" : layer);
      bld(scn.buildings, mode === "max" || layer !== "depth" || !scn.frames.length ? "max" : card._outside ? "none" : Math.max(0, frame));
      if (layer !== "depth" && scn.layers && scn.layers[layer]) {   // static decision layer
        setImage(scn.layers[layer], scn); anim.hidden = true; showLegend();
        if (overlay) overlay.setOpacity(0.85);
        return;
      }
      anim.hidden = !scn.frames.length; showLegend();
      if (mode === "max" || !scn.frames.length) {
        setImage(scn.image, scn);
        label.textContent = (maxWord[root.getAttribute("data-lang")] || maxWord.pt) + (scn.area != null ? " · " + scn.area + " km²" : "");
        return;
      }
      var f = scn.frames[Math.max(0, frame)];
      setImage(f.image, scn);
      label.textContent = stamp(f.t, 0) + (f.km2 != null ? " · " + f.km2 + " km²" : "");
      slider.value = String(Math.max(0, frame));
    }
    addRecenter(map, function () { moved = false; if (current) fit(current); });
    addClockBadge(map);
    var ctl = document.getElementById("flood-ctl") || card;   // shared bar for 3.1 map + 3.2 animation
    var lkBtn = ctl.querySelector(".lkbtn");
    function select(id) {
      if (lkBtn) lkBtn.setAttribute("aria-pressed", id === "likelihood" ? "true" : "false");
      if (id === "likelihood" && cfg.likelihood) {
        mode = "lk"; shownSrc = null; setImage(cfg.likelihood.image, cfg.likelihood); sendLayer("likelihood"); bld(null, "none");
        anim.hidden = true; if (lgLk) lgLk.hidden = false; if (lgDepth) lgDepth.hidden = true;
        return;
      }
      for (var i = 0; i < cfg.scenarios.length; i++) if (cfg.scenarios[i].id === id) scn = cfg.scenarios[i];
      if (!scn) scn = cfg.scenarios[0];
      if (lgLk) lgLk.hidden = true; if (lgDepth) lgDepth.hidden = false;
      anim.hidden = false;
      slider.max = String(Math.max(0, scn.frames.length - 1));
      if (mode === "lk") mode = "time";
      show();
    }
    // Frames follow the page's shared clock (same time as the rain/flow maps and the 3-D viewer).
    var all = [];
    cfg.scenarios.forEach(function (s) { s.frames.forEach(function (f) { all.push(Date.parse(f.t)); }); });
    if (all.length) {
      all.sort(function (x, y) { return x - y; });
      var outWord = { pt: "fora do período simulado pelo FLUXOS", en: "outside the period simulated by FLUXOS", es: "fuera del periodo simulado por FLUXOS" };
      fcRegister(all[0], all[all.length - 1], function (e) {
        if (mode !== "time" || layer !== "depth" || !scn || !scn.frames.length) return;
        var ep = scn.frames.map(function (f) { return Date.parse(f.t); });
        var outside = e < ep[0] - 900e3 || e > ep[ep.length - 1] + 900e3;
        if (overlay) overlay.setOpacity(outside ? 0.15 : 0.85);
        var n = nearest(ep, e);
        if (n !== frame || outside !== card._outside) { frame = n; card._outside = outside; show(); }
        if (outside) label.textContent = stamp(new Date(e).toISOString(), 0) + " · " + (outWord[root.getAttribute("data-lang")] || outWord.pt);
      });
    }
    slider.addEventListener("input", function () {
      if (!scn || !scn.frames.length) return;
      mode = "time"; maxBtn.setAttribute("aria-pressed", "false");
      fcSeek(Date.parse(scn.frames[+slider.value].t));
    });
    maxBtn.addEventListener("click", function () {
      mode = mode === "max" ? "time" : "max";
      maxBtn.setAttribute("aria-pressed", mode === "max" ? "true" : "false");
      shownSrc = null; show();
    });
    Array.prototype.forEach.call(ctl.querySelectorAll(".lyr .seg"), function (b) {
      b.addEventListener("click", function () {
        layer = b.getAttribute("data-layer"); shownSrc = null;
        Array.prototype.forEach.call(ctl.querySelectorAll(".lyr .seg"), function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
        if (mode === "lk") mode = "time";
        if (lkBtn) lkBtn.setAttribute("aria-pressed", "false");
        show();
      });
    });
    var P = { lower: "p10", central: "p50", upper: "p90" };
    scnSwitch(card, function (k) { shownSrc = null; select(P[k] || "p50"); });
    if (lkBtn) lkBtn.addEventListener("click", function () {
      shownSrc = null;
      if (lkBtn.getAttribute("aria-pressed") === "true") select(P[SCN.cur] || "p50"); else select("likelihood");
    });
    function refit() { map.invalidateSize(); if (current) fit(current); }
    setTimeout(refit, 100); setTimeout(refit, 800);
    if (window.ResizeObserver) new ResizeObserver(refit).observe(document.getElementById("map"));
    select((cfg.scenarios.filter(function (x) { return x.id === "p50"; })[0] || cfg.scenarios[0]).id);  // default: median
  }

  // ---- forecast-updates time bar: run used -> results -> NOW -> next run -> new results ----------
  (function () {
    var box = document.querySelector(".fctiming");
    if (!box) return;
    var items = [].slice.call(box.querySelectorAll(".tl-legend li[data-t]"));
    var bar = box.querySelector(".tl-bar"), past = box.querySelector(".tl-past"), nowEl = box.querySelector(".tl-now");
    var W = {
      pt: { ago: "há ", in: "daqui a ", now: "agora", late: "atrasada: esperada há ", h: " h", m: " min" },
      en: { ago: "", agoS: " ago", in: "in ", now: "now", late: "late: expected ", lateS: " ago", h: " h", m: " min" },
      es: { ago: "hace ", in: "dentro de ", now: "ahora", late: "con retraso: prevista hace ", h: " h", m: " min" }
    };
    var LOC = { pt: "pt-PT", en: "en-GB", es: "es-ES" };
    items.forEach(function (li) {   // markers on the bar
      var d = document.createElement("span"); d.className = "tl-mark " + li.className; d.textContent = li.getAttribute("data-n");
      li._mark = d; bar.appendChild(d);
    });
    function dur(ms, w) {
      var min = Math.round(Math.abs(ms) / 60000), h = Math.floor(min / 60), m = min % 60;
      return h ? h + w.h + (m && h < 10 ? " " + m + w.m : "") : m + w.m;
    }
    function draw() {
      var l = root.getAttribute("data-lang"); var w = W[l] || W.pt;
      var now = Date.now(), ts = items.map(function (li) { return Date.parse(li.getAttribute("data-t")); });
      var t0 = Math.min.apply(null, ts.concat([now])), t1 = Math.max.apply(null, ts.concat([now + 30 * 60000]));
      var pos = function (t) { return (100 * (t - t0) / (t1 - t0)).toFixed(2) + "%"; };
      items.forEach(function (li, i) {
        var t = ts[i], diff = t - now, future = diff > 0, expected = li.className.indexOf("next") >= 0;
        li._mark.style.left = pos(t);
        li.classList.toggle("is-future", future); li._mark.classList.toggle("is-future", future);
        var clock = "";
        try { clock = new Date(t).toLocaleString(LOC[l] || "pt-PT", { timeZone: "Europe/Lisbon", weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }); } catch (e) {}
        var rel = future ? w.in + dur(diff, w)
                : (expected ? w.late + dur(diff, w) + (w.lateS || "") : w.ago + dur(diff, w) + (w.agoS || ""));
        li.classList.toggle("is-late", !future && expected);
        li.querySelector(".tl-when").textContent = (expected ? "≈ " : "") + clock + " · " + rel;
      });
      past.style.width = pos(now);
      nowEl.style.left = pos(now);
      var nowClock = "";
      try { nowClock = new Date(now).toLocaleTimeString(LOC[l] || "pt-PT", { timeZone: "Europe/Lisbon", hour: "2-digit", minute: "2-digit" }); } catch (e) {}
      nowEl.querySelector("span").textContent = w.now + " " + nowClock;
    }
    draw();
    setInterval(draw, 60000);
    new MutationObserver(draw).observe(root, { attributes: true, attributeFilter: ["data-lang"] });
  })();

  // ---- hover read-out on every time-series chart: vertical line + values of each series ------
  (function () {
    var tip = document.createElement("div");
    tip.className = "charttip"; tip.hidden = true; document.body.appendChild(tip);
    var LOC = { pt: "pt-PT", en: "en-GB", es: "es-ES" };
    function fmtNum(v, u) {
      if (v === null || v === undefined) return "–";
      var l = root.getAttribute("data-lang");
      try { return v.toLocaleString(LOC[l] || "pt-PT", { maximumFractionDigits: 2 }) + (u ? " " + u : ""); } catch (e) { return v + " " + u; }
    }
    function attach(svg) {
      var d; try { d = JSON.parse(svg.getAttribute("data-cursor")); } catch (e) { return; }
      if (!d || !d.s || !d.x || d.x.length < 2) return;
      var NS = "http://www.w3.org/2000/svg";
      var ln = document.createElementNS(NS, "line");
      ln.setAttribute("class", "hoverl"); ln.setAttribute("y1", d.y0); ln.setAttribute("y2", d.y1); ln.style.display = "none";
      svg.appendChild(ln);
      function move(ev) {
        var m = svg.getScreenCTM(); if (!m) return;
        var x = (ev.clientX - m.e) / m.a;
        if (x < d.x[0] - 20 || x > d.x[d.x.length - 1] + 20) { hide(); return; }
        var i = 0, best = Infinity;
        for (var k = 0; k < d.x.length; k++) { var dd = Math.abs(d.x[k] - x); if (dd < best) { best = dd; i = k; } }
        ln.setAttribute("x1", d.x[i]); ln.setAttribute("x2", d.x[i]); ln.style.display = "";
        var l = root.getAttribute("data-lang"), when = "";
        try { when = new Date(d.t[i] * 1000).toLocaleString(LOC[l] || "pt-PT", { timeZone: "Europe/Lisbon", weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }); } catch (e) {}
        var rows = d.s.map(function (sr) {
          var lab = sr.l[l] || sr.l.pt || sr.l.en || "";
          return '<div class="ct-row"><i class="ct-k ' + sr.c + '"></i><span>' + lab + '</span><b>' + fmtNum(sr.v[i], sr.u) + "</b></div>";
        }).join("");
        tip.innerHTML = '<div class="ct-t">' + when + "</div>" + rows;
        tip.hidden = false;
        var w = tip.offsetWidth, h = tip.offsetHeight, px = ev.clientX + 14, py = ev.clientY - h - 12;
        if (px + w > window.innerWidth - 8) px = ev.clientX - w - 14;
        if (py < 8) py = ev.clientY + 16;
        tip.style.left = px + "px"; tip.style.top = py + "px";
      }
      function hide() { if (!drag) { ln.style.display = "none"; tip.hidden = true; } }
      // press and drag on a chart = move the shared clock (every chart, map and the 3-D view follow)
      var drag = false;
      function seekAt(ev) {
        var m = svg.getScreenCTM(); if (!m) return;
        var x = (ev.clientX - m.e) / m.a, i = 0, best = Infinity;
        for (var k = 0; k < d.x.length; k++) { var dd = Math.abs(d.x[k] - x); if (dd < best) { best = dd; i = k; } }
        // interpolate between neighbouring samples so dragging is smooth
        var j = x > d.x[i] ? Math.min(i + 1, d.x.length - 1) : Math.max(i - 1, 0), t = d.t[i];
        if (j !== i && d.x[j] !== d.x[i]) t = d.t[i] + (d.t[j] - d.t[i]) * Math.max(0, Math.min(1, (x - d.x[i]) / (d.x[j] - d.x[i])));
        fcSeek(t * 1000);
      }
      svg.addEventListener("pointermove", function (ev) { move(ev); if (drag) seekAt(ev); });
      svg.addEventListener("pointerdown", function (ev) {
        drag = true; fcHold(); try { svg.setPointerCapture(ev.pointerId); } catch (e) {}
        move(ev); seekAt(ev); ev.preventDefault();
      });
      function endDrag(ev) { if (!drag) return; drag = false; try { svg.releasePointerCapture(ev.pointerId); } catch (e) {} }
      svg.addEventListener("pointerup", endDrag);
      svg.addEventListener("pointercancel", endDrag);
      svg.addEventListener("pointerleave", hide);
      svg.style.cursor = "ew-resize";
      svg.style.touchAction = "pan-y";
    }
    Array.prototype.forEach.call(document.querySelectorAll("svg.chart[data-cursor]"), attach);
    window.addEventListener("scroll", function () { tip.hidden = true; }, { passive: true });
  })();

  // ---- section 4: "full details" links pick the scenario; 📷 opens a mini-map of the place ------
  Array.prototype.forEach.call(document.querySelectorAll(".detbtn[data-scn]"), function (a) {
    a.addEventListener("click", function () { setScenario(a.getAttribute("data-scn")); });
  });
  Array.prototype.forEach.call(document.querySelectorAll(".snapbtn"), function (b) {
    b.addEventListener("click", function () {
      var tr = b.closest("tr"), nxt = tr.nextElementSibling;
      if (nxt && nxt.classList.contains("snaprow")) { nxt.remove(); b.setAttribute("aria-pressed", "false"); return; }
      var L = window.L; if (!L) return;
      var row = document.createElement("tr"); row.className = "snaprow";
      var td = document.createElement("td"); td.colSpan = tr.children.length;
      var el = document.createElement("div"); el.className = "snapmap";
      td.appendChild(el); row.appendChild(td); tr.parentNode.insertBefore(row, tr.nextSibling);
      b.setAttribute("aria-pressed", "true");
      var lat = +b.getAttribute("data-lat"), lon = +b.getAttribute("data-lon");
      var map = L.map(el, { scrollWheelZoom: false, zoomControl: true, attributionControl: true }).setView([lat, lon], 17);
      L.tileLayer(BASEMAPS["Satélite / Satellite"] ? BASEMAPS["Satélite / Satellite"][0] : "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                  BASEMAPS["Satélite / Satellite"] ? BASEMAPS["Satélite / Satellite"][1] : { maxZoom: 19, attribution: "Tiles © Esri" }).addTo(map);
      try { L.imageOverlay(b.getAttribute("data-img"), JSON.parse(b.getAttribute("data-bounds")), { opacity: 0.75 }).addTo(map); } catch (e) {}
      addRecenter(map, function () { map.setView([lat, lon], 17); });
      L.circleMarker([lat, lon], { radius: 7, color: "#fff", weight: 2, fillColor: "#c62828", fillOpacity: 1 }).addTo(map)
        .bindTooltip(b.getAttribute("data-name"), { permanent: true, direction: "top", offset: [0, -8] });
      setTimeout(function () { map.invalidateSize(); }, 50);
    });
  });

  // ---- computational mesh (grid icon after the layer buttons of 4.2): the model's cells drawn over the
  // satellite image. The grid is square in UTM; over a few km its lines are straight in latitude /
  // longitude to within centimetres, so they are interpolated between the four corners.
  Array.prototype.forEach.call(document.querySelectorAll(".meshmap"), function (el) {
    var det = el.closest("details"), dlg = el.closest("dialog"), done = false;
    function init() {
      if (done) return;
      done = true;
      loadLeaflet(function () {
        var L = window.L, m = JSON.parse(el.getAttribute("data-mesh")), nx = m.nx, ny = m.ny;
        var hint = el.parentNode.querySelector(".meshhint");
        function ll(i, j) {
          var u = i / nx, v = j / ny, a = (1 - u) * (1 - v), b = u * (1 - v), c = (1 - u) * v, d = u * v;
          return [a * m.sw[0] + b * m.se[0] + c * m.nw[0] + d * m.ne[0], a * m.sw[1] + b * m.se[1] + c * m.nw[1] + d * m.ne[1]];
        }
        // cell index of a point (the grid is a parallelogram in latitude / longitude to this accuracy)
        var e1 = [m.se[0] - m.sw[0], m.se[1] - m.sw[1]], e2 = [m.nw[0] - m.sw[0], m.nw[1] - m.sw[1]];
        var det2 = e1[0] * e2[1] - e1[1] * e2[0];
        function ij(lat, lon) {
          var a = lat - m.sw[0], b = lon - m.sw[1];
          return [(a * e2[1] - b * e2[0]) / det2 * nx, (e1[0] * b - e1[1] * a) / det2 * ny];
        }
        var map = L.map(el, { scrollWheelZoom: false, zoomSnap: 0.25, maxZoom: 22 });
        var sat = BASEMAPS["Satélite / Satellite"];
        L.tileLayer(sat[0], { maxZoom: 22, maxNativeZoom: 19, attribution: sat[1].attribution }).addTo(map);
        L.control.scale({ imperial: false }).addTo(map);
        L.polygon([m.sw, m.se, m.ne, m.nw], { color: "#fff", weight: 2, fill: false, interactive: false }).addTo(map);
        var grid = L.polyline([], { color: "#ffd54a", weight: 1, opacity: 0.9, interactive: false, renderer: L.canvas() }).addTo(map);
        // start on the town reach (the gauge of the page, when it is inside the grid), else the grid centre
        var c0 = ll(nx / 2, ny / 2), gm = document.querySelector(".gmap[data-lat]");
        if (gm) {
          var gl = [+gm.getAttribute("data-lat"), +gm.getAttribute("data-lon")], gf = ij(gl[0], gl[1]);
          if (gf[0] > 0 && gf[0] < nx && gf[1] > 0 && gf[1] < ny) c0 = gl;
        }
        function home() { map.setView(c0, 19.5); }
        function draw() {
          var b = map.getBounds(), c = [b.getSouthWest(), b.getSouthEast(), b.getNorthWest(), b.getNorthEast()];
          var i0 = Infinity, i1 = -Infinity, j0 = Infinity, j1 = -Infinity;
          c.forEach(function (p) { var f = ij(p.lat, p.lng); i0 = Math.min(i0, f[0]); i1 = Math.max(i1, f[0]); j0 = Math.min(j0, f[1]); j1 = Math.max(j1, f[1]); });
          i0 = Math.max(0, Math.floor(i0) - 1); i1 = Math.min(nx, Math.ceil(i1) + 1);
          j0 = Math.max(0, Math.floor(j0) - 1); j1 = Math.min(ny, Math.ceil(j1) + 1);
          var px = map.latLngToLayerPoint(ll(0, 0)).distanceTo(map.latLngToLayerPoint(ll(1, 0)));
          if (i1 <= i0 || j1 <= j0 || px < 4) { grid.setLatLngs([]); if (hint) hint.hidden = !(px < 4); return; }
          if (hint) hint.hidden = true;
          var segs = [], i, j;
          for (i = i0; i <= i1; i++) segs.push([ll(i, j0), ll(i, j1)]);
          for (j = j0; j <= j1; j++) segs.push([ll(i0, j), ll(i1, j)]);
          grid.setLatLngs(segs);
        }
        addRecenter(map, home);
        map.on("moveend zoomend", draw);
        home();
        setTimeout(function () { map.invalidateSize(); draw(); }, 60);
        if (window.ResizeObserver) new ResizeObserver(function () { map.invalidateSize(); }).observe(el);
      });
    }
    if (dlg) {   // opened by the grid icon; closed by its button, Esc or a click outside it
      Array.prototype.forEach.call(document.querySelectorAll(".meshbtn"), function (b) {
        b.addEventListener("click", function () {
          if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
          init();
        });
      });
      var x = dlg.querySelector(".meshclose");
      if (x) x.addEventListener("click", function () { dlg.close ? dlg.close() : dlg.removeAttribute("open"); });
      dlg.addEventListener("click", function (ev) { if (ev.target === dlg && dlg.close) dlg.close(); });
      return;
    }
    if (det) det.addEventListener("toggle", function () { if (det.open) init(); });
    if (!det || det.open) init();
  });

  // ---- auto-refresh: every 5 min check whether a newer version of this page exists (new forecast or
  // new layout) and reload only then, keeping the scroll position; never while the chat is open.
  (function () {
    var EVERY_MS = 5 * 60 * 1000;
    function stamp(html) {
      var a = (html.match(/assets\/app\.js\?v=([\w]+)/) || [])[1] || "";
      var u = (html.match(/data-updated="([^"]*)"/) || [])[1] || "";
      return a + "|" + u;
    }
    var mine = stamp(document.documentElement.outerHTML);
    try {   // restore the scroll position after an automatic reload
      var y = sessionStorage.getItem("fc-autoreload-y");
      if (y !== null) { sessionStorage.removeItem("fc-autoreload-y"); window.addEventListener("load", function () { window.scrollTo(0, +y); }); }
    } catch (e) {}
    setInterval(function () {
      var chat = document.getElementById("chat-panel");
      if (chat && !chat.hidden) return;
      fetch(location.pathname + "?_=" + Date.now(), { cache: "no-store", credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.text() : null; })
        .then(function (html) {
          if (!html || stamp(html) === mine || stamp(html) === "|") return;
          try { sessionStorage.setItem("fc-autoreload-y", String(window.scrollY)); } catch (e) {}
          location.reload();
        }).catch(function () {});
    }, EVERY_MS);
  })();
})();
