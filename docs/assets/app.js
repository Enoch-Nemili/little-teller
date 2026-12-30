import { MODELS, TALKS, LOSS } from "./data.js";

const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)], still = matchMedia("(prefers-reduced-motion: reduce)").matches;
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const NS = "http://www.w3.org/2000/svg", svg = (tag, at) => { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); return e; };

/* ---- the blackboard ---- */
(() => {
  const board = $("#board"), lines = $("#lines"), slider = $("#lessons"), told = $("#told"), cv = $("#dust"), g = cv.getContext("2d"), bits = [];
  const SAY = ["I will not file a dispute nobody asked for.", "I will ask when the amount doesn't match.", "I will leave it alone when they say so.", "I will do both jobs, not just the first."], rows = [];
  let W = 0, H = 0, dpr = 1, raf = 0, playing = false, on = true, last = 0, at = 0, seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;

  const size = () => {
    const small = innerWidth < 760, n = small ? 7 : 2 * Math.max(4, Math.min(9, Math.floor((innerHeight - 600) / 43)));
    lines.replaceChildren(); rows.length = 0; seed = 7;
    for (let i = 0; i < n; i++) { const d = el("div", "", SAY[i % SAY.length]); d.style.setProperty("--r", `${(rnd() - 0.5) * 1.1}deg`); lines.append(d); rows.push(d); }
    dpr = Math.min(2, devicePixelRatio || 1); W = board.clientWidth; H = board.clientHeight; cv.width = W * dpr; cv.height = H * dpr; g.setTransform(dpr, 0, 0, dpr, 0, 0); show(false);
  };

  // The real practice-mistakes curve from training round 2.
  const L = LOSS["teller-2"].valid, X = n => 44 + 366 * n / 1440, Y = v => 160 - 138 * Math.min(v, 1.1) / 1.1, chalk = $("#curve");
  chalk.append(svg("path", { d: "M44 12 C43 60 45 110 44 161 C150 159 290 162 412 160", stroke: "#f4f2e8", "stroke-width": 3 }));
  const label = (x, y, t, a) => { const e = svg("text", { x, y, "text-anchor": a || "start" }); e.textContent = t; chalk.append(e); return e; };
  label(52, 24, "mistakes in practice"); label(412, 184, "lessons", "end");
  const line = svg("path", { stroke: "#ffe27a", "stroke-width": 5 }), dot = svg("circle", { r: 7, fill: "#ffe27a" }), num = label(0, 0, ""); chalk.append(line, dot);
  const lossAt = n => { let i = L.findIndex(p => p[0] >= n); if (i <= 0) return L[Math.max(i, 0)][1]; const [a, b] = [L[i - 1], L[i]]; return a[1] + (b[1] - a[1]) * (n - a[0]) / (b[0] - a[0]); };

  function show(dusty = true) {
    const k = at / 1440 * rows.length;
    rows.forEach((d, i) => d.style.setProperty("--w", `${Math.max(0, Math.min(1, k - i)) * 100}%`));
    let d = `M${X(0)} ${Y(L[0][1])}`; for (const [n, v] of L) if (n && n <= at) d += ` L${X(n)} ${Y(v)}`; const v = lossAt(at); d += ` L${X(at)} ${Y(v)}`;
    line.setAttribute("d", d); dot.setAttribute("cx", X(at)); dot.setAttribute("cy", Y(v)); num.setAttribute("x", Math.min(X(at) + 12, 372)); num.setAttribute("y", Y(v) - 12); num.textContent = at < 60 ? "" : v.toFixed(2);
    $("#count").textContent = Math.round(at).toLocaleString("en-US"); slider.value = at;
    told.textContent = at < 5 ? "It knows plenty about the world and nothing about this job." : at < 300 ? "It's picking up how the job goes: look first, then answer." : at < 1000 ? "It rarely slips on practice questions now. Practice isn't the test, though." : at < 1440 ? "The last lessons barely change anything." : "School's over after 61 minutes. Now the real tests, below.";
    const r = rows[Math.min(rows.length - 1, Math.floor(k))];
    if (dusty && r && !still && at < 1440) { const b = r.getBoundingClientRect(), o = board.getBoundingClientRect(), f = document.createRange(); f.selectNodeContents(r); puff(b.left - o.left + f.getBoundingClientRect().width * (k % 1), b.top - o.top + b.height * 0.6, 2); }
  }
  function puff(x, y, n) { for (let i = 0; i < n; i++) bits.push({ x, y, vx: (Math.random() - 0.5) * 34, vy: 12 + Math.random() * 40, a: 1, r: 0.6 + Math.random() * 1.7 }); }

  // Falling dust sits on its own small layer so your drawing stays put.
  const air = cv.cloneNode(); air.id = "air"; air.style.cssText = "position:absolute;inset:0;width:100%;height:100%;z-index:4;pointer-events:none"; cv.after(air); const q = air.getContext("2d");
  const tick = now => {
    raf = requestAnimationFrame(tick); const dt = Math.min(0.05, (now - last) / 1000); last = now; if (!on) return;
    if (playing) { at = Math.min(1440, at + dt * (still ? 1e5 : 175)); show(); if (at >= 1440) stop(); }
    if (air.width !== W * dpr || air.height !== H * dpr) { air.width = W * dpr; air.height = H * dpr; }
    if (!bits.length && !air.dirty) return; q.setTransform(dpr, 0, 0, dpr, 0, 0); q.clearRect(0, 0, W, H); air.dirty = bits.length > 0; q.fillStyle = "#f4f2e8";
    for (const b of bits) { b.x += b.vx * dt; b.y += b.vy * dt; b.vx *= 0.97; b.a -= dt * 0.9; if (b.a > 0) { q.globalAlpha = b.a * 0.7; q.fillRect(b.x, b.y, b.r, b.r); } } q.globalAlpha = 1;
    for (let i = bits.length - 1; i >= 0; i--) if (bits[i].a <= 0) bits.splice(i, 1);
  };
  const stop = () => { playing = false; $("#play").textContent = at >= 1440 ? "Practise again" : "Practise"; };
  $("#play").onclick = () => { if (playing) return stop(); if (at >= 1440) at = 0; playing = true; $("#play").textContent = "Pause"; };
  slider.oninput = () => { stop(); at = +slider.value; show(); };

  // Draw on the board with chalk.
  let pen = null;
  const stroke = (a, b) => { const n = Math.hypot(b[0] - a[0], b[1] - a[1]); g.fillStyle = "#f4f2e8"; for (let i = 0; i < n * 2.6; i++) { const k = Math.random(), s = Math.random() * 1.8; g.globalAlpha = 0.28 + Math.random() * 0.6; g.fillRect(a[0] + (b[0] - a[0]) * k + (Math.random() - 0.5) * 5, a[1] + (b[1] - a[1]) * k + (Math.random() - 0.5) * 5, s, s); } g.globalAlpha = 1; };
  const pos = e => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  cv.onpointerdown = e => { if (e.pointerType === "touch") return; pen = pos(e); cv.setPointerCapture(e.pointerId); };
  cv.onpointermove = e => { if (!pen) return; const p = pos(e); stroke(pen, p); if (Math.random() < 0.4) puff(p[0], p[1], 1); pen = p; };
  cv.onpointerup = cv.onpointercancel = () => { pen = null; };
  $("#wipe").onclick = () => {
    stop(); const t0 = performance.now(), from = at, f = t => { const k = still ? 1 : Math.min(1, (t - t0) / 650), x = W * k; g.save(); g.globalCompositeOperation = "destination-out"; g.globalAlpha = 0.95; g.fillRect(0, 0, x, H); g.restore(); at = from * (1 - k); show(false); if (!still) puff(x, H * Math.random(), 5); if (k < 1) requestAnimationFrame(f); else { at = 0; show(false); } }; requestAnimationFrame(f);
  };
  let w0 = 0; const fit = () => { if (innerWidth !== w0) { w0 = innerWidth; size(); } }; addEventListener("resize", fit); fit(); document.fonts?.ready.then(() => { w0 = 0; fit(); });
  new IntersectionObserver(([e]) => { on = e.isIntersecting; }).observe(board); requestAnimationFrame(t => { last = t; tick(t); });
  if (still) { at = 1440; show(false); } else { playing = true; $("#play").textContent = "Pause"; }
})();

/* ---- marking real answers ---- */
(() => {
  const tabs = $("#talks"), TICK = ["M8 34 L24 52 L62 8"], CROSS = ["M14 10 L56 52", "M56 8 L12 54"];
  const show = i => {
    const t = TALKS[i]; [...tabs.children].forEach((b, j) => { b.setAttribute("aria-selected", j === i); b.tabIndex = j === i ? 0 : -1; });
    $("#cust").replaceChildren(...t.says.map(s => el("p", "", s)));
    $("#sheets").replaceChildren(...t.answers.map((a, m) => {
      const s = el("article", m === 2 ? "sheet us" : "sheet"); s.style.setProperty("--d", `${0.15 + m * 0.22}s`); s.append(el("h3", "", MODELS[m]));
      a.turns.forEach(q => { s.append(el("p", "st", q.steps.length ? `It ${q.steps.join(", then ")}.` : "It didn't look anything up."), el("p", "", q.a)); });
      const v = svg("svg", { viewBox: "0 0 70 62", role: "img", "aria-label": a.ok ? "Marked right" : "Marked wrong" }); (a.ok ? TICK : CROSS).forEach(d => v.append(svg("path", { d, pathLength: 1 }))); s.append(v); return s;
    }));
    $("#note").textContent = t.note;
  };
  TALKS.forEach((t, i) => { const b = el("button", "", t.title); b.type = "button"; b.setAttribute("role", "tab"); b.onclick = () => show(i); b.onkeydown = e => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (d) { const j = (i + d + TALKS.length) % TALKS.length; show(j); tabs.children[j].focus(); } }; tabs.append(b); });
  show(1);
})();

/* ---- the race runs in real time: 1.0 and 4.7 seconds ---- */
$("#go").onclick = () => {
  const T = [0.99, 4.74], go = $("#go"), t0 = performance.now(), ids = [["#r1", "#t1"], ["#r2", "#t2"]]; go.disabled = true;
  const f = t => { const s = (t - t0) / 1000; let done = true; ids.forEach(([r, l], i) => { const k = Math.min(1, s / T[i]), e = $(r), w = e.parentNode.clientWidth - e.offsetWidth; e.style.transform = `translateX(${w * k}px)`; $(l).textContent = `${Math.min(s, T[i]).toFixed(1)} s`; done &&= k === 1; }); if (done) { go.disabled = false; go.textContent = "Race again"; } else requestAnimationFrame(f); };
  requestAnimationFrame(f);
};

/* ---- the report card fills in ---- */
$$("td[data-v]").forEach(td => { const { v, n } = td.dataset; td.append(v, el("span", "", ` of ${n}`), el("i")); });
const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.querySelectorAll("td[data-v]").forEach(td => { td.lastChild.style.width = `${100 * td.dataset.v / td.dataset.n}%`; }); io.unobserve(e.target); } }), { threshold: 0.2 });
$$("tbody tr").forEach(r => io.observe(r));
