// Building Structure – web app. The calculation engine is the rcstruct Python
// package, run in the browser with Pyodide. Projects are saved to a GitHub
// repository (via the GitHub REST API) or to this browser.

const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
// Built-in settings; web/config.js (optional) can override them.
const CFG = {
  pyodide: "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/",
  defaultRepo: { owner: "Macie-miracle", repo: "Building_Structure_Projects", branch: "main", dir: "projects" },
  ...(window.RCS_CONFIG || {}),
};
if (!CFG.pyodide.endsWith("/")) CFG.pyodide += "/";
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

// ---------------------------------------------------------------- engine
let pyCall = null;
async function loadEngine() {
  // try the configured address first, then a mirror (some networks block one CDN)
  const urls = [...new Set([CFG.pyodide, "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/", "https://pyodide-cdn2.iodide.io/v0.26.4/full/"])];
  let base = null;
  for (const u of urls) {
    try {
      await new Promise((ok, fail) => { const s = document.createElement("script"); s.src = u + "pyodide.js"; s.onload = ok; s.onerror = fail; document.head.append(s); });
      base = u; break;
    } catch { console.warn("Pyodide not reachable at " + u); }
  }
  if (!base) throw new Error("could not download the Python runtime (Pyodide). Check the internet connection, or whether a firewall or browser extension blocks " + urls.join(" and "));
  const py = await window.loadPyodide({ indexURL: base });
  const man = await (await fetch("py/manifest.json", { cache: "no-store" })).json();
  await Promise.all(man.files.map(async f => {
    const txt = await (await fetch("py/" + f + "?v=" + man.version)).text();
    const path = "/home/pyodide/" + f;
    py.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
    py.FS.writeFile(path, txt);
  }));
  py.runPython("import sys; sys.path.insert(0, '/home/pyodide')");
  pyCall = py.runPython("from rcstruct.webapi import call\ncall");
}
function api(name, args = {}) {
  if (!pyCall) throw new Error("The calculation engine is still loading.");
  const r = JSON.parse(pyCall(name, JSON.stringify(args)));
  if (r.error) throw new Error(r.error);
  return r.result;
}

// ---------------------------------------------------------------- storage
const SETTINGS_KEY = "rcs.settings";
const defaults = { mode: "browser", gh: { owner: "", repo: "", branch: "main", dir: "projects", token: "" }, ...{} };
function loadSettings() {
  let s = {};
  try { s = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}"); } catch { }
  const d = CFG.defaultRepo || {};
  const gh = { owner: d.owner || "", repo: d.repo || "", branch: d.branch || "main", dir: d.dir || "projects", token: "", ...(s.gh || {}) };
  return { mode: s.mode || (gh.token ? "github" : "browser"), gh };
}
let settings = loadSettings();
function saveSettings() { try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings)); } catch { } }

const b64enc = str => { const bytes = new TextEncoder().encode(str); let bin = ""; for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000)); return btoa(bin); };
const b64dec = b64 => new TextDecoder().decode(Uint8Array.from(atob(b64.replace(/\s/g, "")), c => c.charCodeAt(0)));

const github = {
  shas: {},
  url(path) { const g = settings.gh; return `https://api.github.com/repos/${encodeURIComponent(g.owner)}/${encodeURIComponent(g.repo)}/contents/${path.split("/").map(encodeURIComponent).join("/")}`; },
  headers(extra = {}) { return { Accept: "application/vnd.github+json", Authorization: `Bearer ${settings.gh.token}`, "X-GitHub-Api-Version": "2022-11-28", ...extra }; },
  path(name) { return (settings.gh.dir ? settings.gh.dir.replace(/\/+$/, "") + "/" : "") + name; },
  async check(r) { if (!r.ok) { let m = r.statusText; try { m = (await r.json()).message || m; } catch { } throw new Error(`GitHub ${r.status}: ${m}`); } return r; },
  async list() {
    const r = await fetch(this.url(settings.gh.dir || "") + `?ref=${encodeURIComponent(settings.gh.branch)}`, { headers: this.headers(), cache: "no-store" });
    if (r.status === 404) return [];
    await this.check(r);
    const items = (await r.json()).filter(f => f.type === "file" && f.name.endsWith(".rcs.json"));
    items.forEach(f => this.shas[f.name] = f.sha);
    return items.map(f => ({ name: f.name, detail: `${(f.size / 1024).toFixed(0)} kB` }));
  },
  async load(name) {
    const r = await this.check(await fetch(this.url(this.path(name)) + `?ref=${encodeURIComponent(settings.gh.branch)}`, { headers: this.headers(), cache: "no-store" }));
    const meta = await r.json();
    this.shas[name] = meta.sha;
    if (meta.content) return JSON.parse(b64dec(meta.content));
    const raw = await this.check(await fetch(this.url(this.path(name)) + `?ref=${encodeURIComponent(settings.gh.branch)}`, { headers: this.headers({ Accept: "application/vnd.github.raw+json" }), cache: "no-store" }));
    return JSON.parse(await raw.text());
  },
  async save(name, data, retry = true) {
    const body = { message: `Save project ${name}`, content: b64enc(JSON.stringify(data, null, 1)), branch: settings.gh.branch };
    if (this.shas[name]) body.sha = this.shas[name];
    const r = await fetch(this.url(this.path(name)), { method: "PUT", headers: this.headers({ "Content-Type": "application/json" }), body: JSON.stringify(body) });
    if ((r.status === 409 || r.status === 422) && retry) {
      const m = await fetch(this.url(this.path(name)) + `?ref=${encodeURIComponent(settings.gh.branch)}`, { headers: this.headers(), cache: "no-store" });
      if (m.ok) { this.shas[name] = (await m.json()).sha; return this.save(name, data, false); }
      delete this.shas[name]; return this.save(name, data, false);
    }
    await this.check(r);
    this.shas[name] = (await r.json()).content.sha;
  },
  async test() {
    const g = settings.gh;
    const r = await fetch(`https://api.github.com/repos/${encodeURIComponent(g.owner)}/${encodeURIComponent(g.repo)}`, { headers: this.headers() });
    await this.check(r);
    const j = await r.json();
    if (!j.permissions || !j.permissions.push) throw new Error("the token can read but not write this repository");
    return j.full_name;
  },
};
const browserStore = {
  prefix: "rcs.project:",
  async list() { const out = []; for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (k.startsWith(this.prefix)) out.push({ name: k.slice(this.prefix.length), detail: "this browser" }); } return out.sort((a, b) => a.name.localeCompare(b.name)); },
  async load(name) { return JSON.parse(localStorage.getItem(this.prefix + name)); },
  async save(name, data) { try { localStorage.setItem(this.prefix + name, JSON.stringify(data)); } catch (e) { throw new Error("browser storage is full; connect GitHub or download the file (" + e.message + ")"); } },
};
const store = () => settings.mode === "github" && settings.gh.token ? github : browserStore;
const storeLabel = () => store() === github ? `GitHub · ${settings.gh.owner}/${settings.gh.repo}/${settings.gh.dir} (${settings.gh.branch})` : "This browser";
const fileName = s => (String(s).replace(/[^A-Za-z0-9 _.-]/g, "").trim().replace(/^\.+/, "") || "project").replace(/(\.rcs\.json)?$/, ".rcs.json");

// ---------------------------------------------------------------- app state
let current = null; // {name, data, summary, dirty}
function setStatus(msg, cls = "") { const b = $("#loading"); b.textContent = msg; b.className = "banner " + cls; b.style.display = msg ? "block" : "none"; }
function updateHeader() {
  $("#current").textContent = current ? `${current.name.replace(".rcs.json", "")}${current.dirty ? " • unsaved" : ""}` : "";
  $("#saveBtn").disabled = !current; $("#exportBtn").disabled = !current;
}
function goto(tab) {
  $$("#tabs button").forEach(x => x.classList.toggle("on", x.dataset.t === tab));
  $$("main > section").forEach(s => s.classList.toggle("on", s.id === tab));
  if (tab === "model") draw();
  if (tab === "newproject") npUpdate();
  if (tab === "detail2d" && current && !dtLast && $("#dtEl").value && Object.keys(current.data.load_cases || {}).length) renderDetail();
}
$$("#tabs button").forEach(b => b.onclick = () => goto(b.dataset.t));
$$("[data-goto]").forEach(b => b.onclick = () => goto(b.dataset.goto));

async function saveCurrent() {
  if (!current) return;
  $("#saveBtn").disabled = true; setStatus("Saving to " + storeLabel() + "…");
  try { await store().save(current.name, current.data); current.dirty = false; setStatus(""); refreshList(); }
  catch (e) { setStatus("Save failed: " + e.message, "err"); }
  updateHeader();
}
$("#saveBtn").onclick = saveCurrent;

function openProject(name, data, dirty = false) {
  current = { name, data, dirty, summary: api("summary", { project: data }) };
  built = false; showProject(); updateHeader(); goto("workspace");
}
function replaceData(data) { current.data = data; current.summary = api("summary", { project: data }); current.dirty = true; built = false; showProject(); updateHeader(); }

async function refreshList() {
  $("#storeTitle").textContent = "Projects – " + (store() === github ? "GitHub" : "this browser");
  $("#storeNote").innerHTML = store() === github ? esc(storeLabel()) : 'Saved only in this browser. <a href="#" id="connectGh">Connect GitHub</a> to save projects to the repository.';
  const cg = $("#connectGh"); if (cg) cg.onclick = e => { e.preventDefault(); openSettings(); };
  try {
    const files = await store().list();
    $("#plist").innerHTML = files.length ? files.map(f => `<button data-n="${esc(f.name)}" class="${current && current.name === f.name ? "on" : ""}"><span>${esc(f.name.replace(".rcs.json", ""))}</span><span class="muted small">${esc(f.detail)}</span></button>`).join("") : '<span class="muted">No projects yet.</span>';
    $$("#plist button").forEach(b => b.onclick = async () => {
      setStatus("Opening " + b.dataset.n + "…");
      try { openProject(b.dataset.n, await store().load(b.dataset.n)); setStatus(""); } catch (e) { setStatus("Could not open: " + e.message, "err"); }
    });
  } catch (e) { $("#plist").innerHTML = `<span class="bad">${esc(e.message)}</span>`; }
}
$("#refreshList").onclick = refreshList;

$("#makeSample").onclick = () => {
  try { const code = $("#sampleCode").value; openProject(fileName(`Sample 5-storey ${code}`), api("sample", { code }), true); }
  catch (e) { setStatus(e.message, "err"); }
};
$("#importFile").onchange = async e => {
  const f = e.target.files[0]; if (!f) return;
  try { openProject(fileName(f.name.replace(/\.json$/, "")), JSON.parse(await f.text()), true); } catch (err) { setStatus("Import failed: " + err.message, "err"); }
  e.target.value = "";
};
$("#exportBtn").onclick = () => {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(current.data, null, 1)], { type: "application/json" }));
  a.download = current.name; a.click(); URL.revokeObjectURL(a.href);
};

// ---------------------------------------------------------------- settings dialog
function openSettings() {
  const g = settings.gh;
  $("#ghOwner").value = g.owner; $("#ghRepo").value = g.repo; $("#ghBranch").value = g.branch; $("#ghDir").value = g.dir; $("#ghToken").value = g.token;
  $$("#settings input[name=mode]").forEach(r => r.checked = r.value === settings.mode);
  $("#ghTest").textContent = "";
  $("#settings").showModal();
}
$("#settingsBtn").onclick = openSettings;
$("#settingsSave").onclick = async e => {
  e.preventDefault();
  const mode = ($$("#settings input[name=mode]").find(r => r.checked) || {}).value || "browser";
  const next = { mode, gh: { owner: $("#ghOwner").value.trim(), repo: $("#ghRepo").value.trim(), branch: $("#ghBranch").value.trim() || "main", dir: $("#ghDir").value.trim().replace(/^\/+|\/+$/g, ""), token: $("#ghToken").value.trim() } };
  const prev = settings; settings = next;
  if (mode === "github") {
    $("#ghTest").textContent = "Checking access…"; $("#ghTest").className = "small muted";
    try { const full = await github.test(); $("#ghTest").textContent = "Connected to " + full; }
    catch (err) { $("#ghTest").textContent = err.message; $("#ghTest").className = "small bad"; settings = prev; return; }
  }
  github.shas = {}; saveSettings(); $("#settings").close(); refreshList();
};

// ---------------------------------------------------------------- New Project tab
const npForm = $("#npForm");
let floorOv = {}; // key -> {name, height}
let customX = [], customY = [];
let lastPreview = null, lastKeys = "", lastCustom = { x: "", y: "" };
const fmtLen = (v, u) => u === "mm" ? Math.round(v).toLocaleString("en") : (+v).toFixed(2);
const fmtElev = (v, u) => (Math.abs(v) < 1e-9 ? "" : v > 0 ? "+" : "−") + fmtLen(Math.abs(v), u) + " " + u;
function npProps() {
  const f = Object.fromEntries(new FormData(npForm).entries());
  const floors = Object.entries(floorOv).map(([key, o]) => ({ key, name: o.name || "", height: o.height ?? "" }));
  return { ...f, floors, x_custom: customX, y_custom: customY };
}
function npUpdate() {
  if (!pyCall) { $("#npStatus").textContent = "Waiting for the calculation engine…"; return; }
  let pv; try { pv = api("new_project_preview", { props: npProps() }); } catch (e) { $("#npStatus").textContent = e.message; return; }
  lastPreview = pv;
  const u = pv.unit;
  $$("#npForm .u").forEach(el => el.textContent = u);
  // field errors
  $$("#npForm .err").forEach(el => el.textContent = pv.errors[el.dataset.for] || "");
  $$("#npForm [name]").forEach(el => el.classList.toggle("bad", !!pv.errors[el.name]));
  renderSchedule(pv); renderCustom(pv, "x"); renderCustom(pv, "y");
  const n = Object.keys(pv.errors).length;
  $("#npStatus").innerHTML = n ? `<span class="bad">${n} ${n === 1 ? "entry needs" : "entries need"} attention</span>` : '<span class="ok">Ready to create</span>';
  drawPlan(pv); drawElevation(pv);
}
const npUpdateSoon = debounce(npUpdate, 120);
npForm.addEventListener("input", e => {
  if (e.target.dataset.floor) {
    const k = e.target.dataset.floor, fld = e.target.dataset.field;
    floorOv[k] = { ...(floorOv[k] || {}), [fld]: e.target.value };
  } else if (e.target.dataset.span) {
    const [ax, i] = e.target.dataset.span.split(":"); (ax === "x" ? customX : customY)[+i] = e.target.value;
  }
  npUpdateSoon();
});
function renderSchedule(pv) {
  const u = pv.unit, rows = pv.floors.slice().reverse();
  const keys = rows.map(r => r.key).join(",");
  if (keys !== lastKeys) {
    lastKeys = keys;
    $("#schedBody").innerHTML = rows.map(r => r.key === "ROOF"
      ? `<tr class="roof"><td>Roof</td><td>–</td><td class="elev" data-elev="ROOF"></td></tr>`
      : `<tr><td><input data-floor="${r.key}" data-field="name" value="${esc((floorOv[r.key] || {}).name || "")}" placeholder="${esc(r.default_name)}"></td>
         <td><span class="unit-in"><input data-floor="${r.key}" data-field="height" value="${esc((floorOv[r.key] || {}).height ?? "")}" placeholder="${esc(r.height ?? "")}"><i class="u">${u}</i></span><div class="err" data-for="floors.${r.key}"></div></td>
         <td class="elev" data-elev="${r.key}"></td></tr>`).join("") || '<tr><td colspan="3" class="muted">Enter the floor configuration.</td></tr>';
  }
  rows.forEach(r => {
    const cell = $(`#schedBody [data-elev="${r.key}"]`); if (cell) cell.textContent = r.elevation === undefined ? "–" : fmtElev(r.elevation, u);
    const h = $(`#schedBody input[data-floor="${r.key}"][data-field="height"]`);
    if (h && !(floorOv[r.key] || {}).height) h.placeholder = r.height ?? "";
    const er = $(`#schedBody .err[data-for="floors.${r.key}"]`); if (er) er.textContent = pv.errors["floors." + r.key] || "";
    if (h) h.classList.toggle("bad", !!pv.errors["floors." + r.key]);
  });
  $$("#schedBody .u").forEach(el => el.textContent = u);
}
function renderCustom(pv, ax) {
  const box = $(ax === "x" ? "#xCustom" : "#yCustom");
  if (npForm.elements[ax + "_mode"].value !== "custom") { box.innerHTML = ""; lastCustom[ax] = ""; return; }
  const spans = pv.grid[ax + "_spans"], arr = ax === "x" ? customX : customY;
  const sig = spans.map(s => s.from + s.to).join(",") + pv.unit;
  if (sig !== lastCustom[ax]) {
    lastCustom[ax] = sig;
    box.innerHTML = spans.map((s, i) => `<label>${esc(s.from)}–${esc(s.to)}<span class="unit-in"><input data-span="${ax}:${i}" value="${esc(arr[i] ?? "")}" placeholder="${esc(npForm.elements[ax + "_span"].value)}"><i class="u">${pv.unit}</i></span><span class="err" data-for="${ax}_custom.${i}"></span></label>`).join("");
  }
  spans.forEach((s, i) => {
    const er = box.querySelector(`[data-for="${ax}_custom.${i}"]`); if (er) er.textContent = pv.errors[`${ax}_custom.${i}`] || "";
    const inp = box.querySelector(`[data-span="${ax}:${i}"]`); if (inp) { inp.classList.toggle("bad", !!pv.errors[`${ax}_custom.${i}`]); inp.placeholder = npForm.elements[ax + "_span"].value; }
  });
}
function svgEl(w, h, body) { return `<svg viewBox="0 0 ${w} ${h}" xmlns="http://www.w3.org/2000/svg" role="img">${body}</svg>`; }
function dimLine(x1, y1, x2, y2, text, vertical = false) {
  const t = 4, mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
  const ticks = vertical ? `<line x1="${x1 - t}" y1="${y1}" x2="${x1 + t}" y2="${y1}"/><line x1="${x2 - t}" y1="${y2}" x2="${x2 + t}" y2="${y2}"/>`
    : `<line x1="${x1}" y1="${y1 - t}" x2="${x1}" y2="${y1 + t}"/><line x1="${x2}" y1="${y2 - t}" x2="${x2}" y2="${y2 + t}"/>`;
  const label = vertical ? `<text x="${mx - 6}" y="${my}" text-anchor="middle" transform="rotate(-90 ${mx - 6} ${my})">${esc(text)}</text>` : `<text x="${mx}" y="${my - 5}" text-anchor="middle">${esc(text)}</text>`;
  return `<g stroke="var(--dim)" stroke-width="1"><line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>${ticks}</g>${label}`;
}
function drawPlan(pv) {
  const g = pv.grid, u = pv.unit;
  if (!g.x_lines.length || !g.y_lines.length || !(g.x_total > 0) || !(g.y_total > 0)) { $("#planPrev").innerHTML = '<p class="muted">Enter at least one span in each direction.</p>'; return; }
  const W = 640, padL = 90, padR = 40, padT = 90, padB = 40;
  const sc = Math.min((W - padL - padR) / g.x_total, 420 / g.y_total);
  const H = padT + padB + g.y_total * sc;
  const ox = g.origin[0], oy = g.origin[1];
  const X = x => padL + (x - ox) * sc, Y = y => padT + (g.y_total - (y - oy)) * sc;
  const ext = 18, r = 11;
  let s = "";
  for (const l of g.x_lines) { const x = X(l.position); s += `<line x1="${x}" y1="${Y(oy + g.y_total) - ext}" x2="${x}" y2="${Y(oy) + ext}" stroke="var(--grid)" stroke-dasharray="6 3 1 3"/><circle cx="${x}" cy="${Y(oy) + ext + r}" r="${r}" fill="var(--panel)" stroke="var(--grid)"/><text x="${x}" y="${Y(oy) + ext + r + 4}" text-anchor="middle">${esc(l.label)}</text>`; }
  for (const l of g.y_lines) { const y = Y(l.position); s += `<line x1="${X(ox) - ext}" y1="${y}" x2="${X(ox + g.x_total) + ext}" y2="${y}" stroke="var(--grid)" stroke-dasharray="6 3 1 3"/><circle cx="${X(ox + g.x_total) + ext + r}" cy="${y}" r="${r}" fill="var(--panel)" stroke="var(--grid)"/><text x="${X(ox + g.x_total) + ext + r}" y="${y + 4}" text-anchor="middle">${esc(l.label)}</text>`; }
  // span dimensions (top) and overall (above)
  const yd1 = padT - 40, yd2 = padT - 70;
  g.x_spans.forEach((sp, i) => { s += dimLine(X(g.x_lines[i].position), yd1, X(g.x_lines[i + 1].position), yd1, fmtLen(sp.length, u)); });
  s += dimLine(X(ox), yd2, X(ox + g.x_total), yd2, `${fmtLen(g.x_total, u)} ${u}`);
  const xd1 = padL - 40, xd2 = padL - 70;
  g.y_spans.forEach((sp, i) => { s += dimLine(xd1, Y(g.y_lines[i].position), xd1, Y(g.y_lines[i + 1].position), fmtLen(sp.length, u), true); });
  s += dimLine(xd2, Y(oy), xd2, Y(oy + g.y_total), `${fmtLen(g.y_total, u)} ${u}`, true);
  s += `<text x="${X(ox) + 4}" y="${Y(oy) - 6}" fill="var(--dim)" style="font-size:11px">origin (${fmtLen(ox, u)}, ${fmtLen(oy, u)})</text>`;
  $("#planPrev").innerHTML = svgEl(W + 10, H + 20, s) + `<p class="small muted">Overall ${fmtLen(g.x_total, u)} ${u} × ${fmtLen(g.y_total, u)} ${u} · ${g.x_lines.length} grid lines along X, ${g.y_lines.length} along Y</p>`;
}
function drawElevation(pv) {
  const fl = pv.floors, u = pv.unit;
  if (!fl.length || fl.some(f => f.elevation === undefined)) { $("#elevPrev").innerHTML = '<p class="muted">Enter the floor configuration.</p>'; return; }
  const zmin = fl[0].elevation, zmax = fl[fl.length - 1].elevation, span = Math.max(zmax - zmin, 1e-6);
  const W = 640, padT = 20, padB = 30, bx0 = 170, bx1 = 470;
  const sc = Math.min(28 * 1.0 * (fl.length) / span, 380 / span) || 1;
  const H = padT + padB + span * sc, Y = z => padT + (zmax - z) * sc;
  const g0 = fl.find(f => f.key === "GF").elevation;
  let s = `<rect x="${bx0}" y="${Y(zmax)}" width="${bx1 - bx0}" height="${(zmax - zmin) * sc}" fill="var(--bg)" stroke="var(--line)"/>`;
  s += `<line x1="${bx0 - 4}" y1="${Y(g0)}" x2="${bx1 + 4}" y2="${Y(g0)}" stroke="#8a6d3b" stroke-width="2"/>`;
  fl.forEach(f => {
    const y = Y(f.elevation), roof = f.key === "ROOF";
    s += `<line x1="${bx0}" y1="${y}" x2="${bx1}" y2="${y}" stroke="${roof ? "var(--accent)" : "var(--grid)"}" stroke-width="${roof ? 3 : 1.5}"/>`;
    s += `<text x="${bx0 - 10}" y="${y + 4}" text-anchor="end"${roof ? ' style="font-weight:600"' : ""}>${esc(f.name)}</text>`;
    s += `<path d="M${bx1 + 8},${y} l6,-6 h-12 z" fill="var(--grid)"/><text x="${bx1 + 22}" y="${y + 4}">${esc(fmtElev(f.elevation, u) || "0.00 " + u)}</text>`;
  });
  $("#elevPrev").innerHTML = svgEl(W, H + 10, s);
}
npForm.addEventListener("submit", async e => {
  e.preventDefault();
  let res; try { res = api("new_project_create", { props: npProps() }); } catch (err) { $("#npStatus").textContent = err.message; return; }
  if (!res.project) { npUpdate(); const first = $("#npForm .err:not(:empty)"); if (first) first.scrollIntoView({ block: "center" }); return; }
  const name = fileName(res.project.info.name);
  try {
    if ((await store().list()).some(f => f.name === name)) {
      const el = $('#npForm .err[data-for="name"]');
      el.textContent = `A project saved as ${name} already exists in ${storeLabel()}. Choose another name.`;
      el.scrollIntoView({ block: "center" }); return;
    }
  } catch (err) { $("#npStatus").textContent = "Could not check existing projects: " + err.message; return; }
  openProject(name, res.project, true);
  await saveCurrent();
});
$("#npCancel").onclick = () => { npForm.reset(); floorOv = {}; customX = []; customY = []; lastKeys = ""; lastCustom = { x: "", y: "" }; npUpdate(); goto(current ? "workspace" : "projects"); };

// ---------------------------------------------------------------- workspace
function traceCards(list, el) {
  el.innerHTML = list.map(t => `<div class="card"><h2>${esc(t.title)} <span class="muted">(${esc(t.code)})</span></h2>
    <pre class="trace">${esc(t.lines.join("\n"))}${t.checks.length ? "\n" + t.checks.map(c => `<span class="${c.includes("FAIL") ? "bad" : "ok"}">${esc(c)}</span>`).join("\n") : ""}</pre></div>`).join("");
}
const showError = (el, e) => el.innerHTML = `<div class="card bad">${esc(e.message)}</div>`;
function showProject() {
  const p = current.summary;
  const kinds = Object.entries(p.elements).map(([k, n]) => `<span class="pill">${esc(k.replace("_", " "))}: ${n}</span>`).join("") || '<span class="muted">none yet</span>';
  const info = p.info;
  $("#summary").innerHTML = `<h2>${esc(info.name)}</h2>
    <table>
    ${info.number ? `<tr><th>Number</th><td>${esc(info.number)}</td></tr>` : ""}
    ${info.location ? `<tr><th>Location</th><td>${esc(info.location)}</td></tr>` : ""}
    ${info.building_type ? `<tr><th>Building type</th><td>${esc(info.building_type)}</td></tr>` : ""}
    ${info.description ? `<tr><th>Description</th><td>${esc(info.description)}</td></tr>` : ""}
    <tr><th>File</th><td>${esc(current.name)} <span class="muted small">(${esc(storeLabel())})</span></td></tr>
    <tr><th>Codes</th><td>${esc(p.codes.concrete)} · loads ${esc(p.codes.loads)}</td></tr>
    <tr><th>Display units</th><td><select id="unitSel"><option ${p.units === "SI" ? "selected" : ""}>SI</option><option ${p.units === "Imperial" ? "selected" : ""}>Imperial</option></select></td></tr>
    <tr><th>Levels</th><td>${p.levels.slice().reverse().map(l => `${esc(l.name)} <span class="muted">${esc(l.elevation)}</span>`).join("<br>")}</td></tr>
    <tr><th>Grid</th><td>${p.grid.map(g => `X: ${g.x.map(esc).join(", ")}<br>Y: ${g.y.map(esc).join(", ")}`).join("")}</td></tr>
    <tr><th>Elements</th><td>${kinds}</td></tr>
    <tr><th>Loads</th><td>${p.load_cases.length} load cases, ${p.combinations.length} combinations</td></tr></table>`;
  $("#unitSel").onchange = e => replaceData(api("set_units", { project: current.data, system: e.target.value }));
  const errs = p.issues.filter(i => i.severity === "error").length;
  $("#issues").innerHTML = p.issues.length ? `<p>${errs} errors, ${p.issues.length - errs} warnings</p><div class="scroll"><table>${p.issues.slice(0, 80).map(i => `<tr><td class="${i.severity === "error" ? "bad" : "warn"}">${i.severity}</td><td>${esc(i.element || "")}</td><td>${esc(i.message)}</td></tr>`).join("")}</table></div>` : '<span class="ok">No problems found.</span>';
  $("#cases").innerHTML = p.load_cases.length ? `<table><tr><th>Name</th><th>Type</th><th>Description</th></tr>${p.load_cases.map(c => `<tr><td>${esc(c.name)}</td><td>${esc(c.category)}</td><td>${esc(c.description)}</td></tr>`).join("")}</table>` : '<span class="muted">No load cases yet.</span>';
  const states = [...new Set(p.combinations.map(c => c.limit_state))];
  $("#lsFilter").innerHTML = '<option value="">all</option>' + states.map(s => `<option>${esc(s)}</option>`).join("");
  renderCombos();
  $("#lvlFilter").innerHTML = '<option value="">all</option>' + p.geometry.levels.map(l => `<option value="${l.z}">${esc(l.name)}</option>`).join("");
  refreshList();
  loadForm();
  frameForm();
  diagData = null; detailList();
  pileInit();
  if ($("#model").classList.contains("on")) draw();
}
function renderCombos() {
  if (!current) return;
  const ls = $("#lsFilter").value;
  const rows = current.summary.combinations.filter(c => !ls || c.limit_state === ls);
  $("#combos").innerHTML = rows.length ? `<table><tr><th>Name</th><th>Limit state</th><th>Combination</th><th>Clause</th></tr>${rows.map(c => `<tr><td>${esc(c.name)}</td><td>${esc(c.limit_state)}</td><td>${esc(c.text)}</td><td class="muted">${esc(c.clause)}</td></tr>`).join("")}</table>` : '<span class="muted">No combinations.</span>';
}
$("#lsFilter").onchange = renderCombos;

// ---------------------------------------------------------------- loads by design code
let ldForm = null;
const ldInputs = { slab_thickness: "#ldH", gamma_c: "#ldGc", finishes: "#ldFin", services: "#ldSrv", partitions: "#ldPar", wind_q: "#ldWq", wind_cp: "#ldWcp" };
function ldSetStatus(msg, cls = "") { $("#ldStatus").textContent = msg; $("#ldStatus").className = "small " + cls; }
function loadForm(code = null) {
  if (!current || !pyCall) return;
  try { ldForm = api("loads_form", { project: current.data, code }); } catch (e) { ldSetStatus(e.message, "bad"); return; }
  const pr = ldForm.props, t = ldForm.tables;
  $$("#ldCodes button").forEach(b => b.classList.toggle("on", b.dataset.code === pr.code));
  const stored = current.data.defaults && current.data.defaults.load_setup;
  const applied = stored && stored.code === pr.code;
  $("#ldTitle").textContent = t.title + (applied ? "" : ". Not applied yet: click Apply to define the loads with this code.");
  for (const [k, sel] of Object.entries(ldInputs)) $(sel).value = pr[k] ?? "";
  $("#ldGc").title = t.gamma_c_clause; $("#ldPar").title = t.partitions_clause;
  const elev = Object.fromEntries(current.summary.levels.map(l => [l.name, l.elevation]));
  $("#ldLevels").innerHTML = pr.levels.slice().reverse().map(r => `<tr data-name="${esc(r.name)}"><td>${esc(r.name)}</td><td class="muted">${esc(elev[r.name] || "")}</td>
    <td><select>${Object.entries(t.uses).map(([k, u]) => `<option value="${k}" ${k === r.use ? "selected" : ""}>${esc(u.label)}</option>`).join("")}</select></td>
    <td><input value="${esc(r.qk)}" inputmode="decimal"></td><td class="muted small">${esc(t.uses[r.use].clause)}</td></tr>`).join("");
  $$("#ldLevels tr").forEach(tr => {
    const sel = tr.querySelector("select"), inp = tr.querySelector("input");
    sel.onchange = () => { const u = t.uses[sel.value]; inp.value = u.qk; tr.cells[4].textContent = u.clause; };
  });
  $("#ldApply").disabled = false;
  ldSetStatus("");
  if (ldForm.notes.length) traceCards(ldForm.notes, $("#ldNotes"));
  else $("#ldNotes").innerHTML = '<p class="muted">Click <b>Apply loads and generate combinations</b> to see the load calculation notes.</p>';
}
$$("#ldCodes button").forEach(b => b.onclick = () => loadForm(b.dataset.code));
$("#ldApply").onclick = () => {
  if (!current || !ldForm) return;
  const props = { code: ldForm.props.code };
  for (const [k, sel] of Object.entries(ldInputs)) props[k] = $(sel).value.trim();
  props.levels = $$("#ldLevels tr").map(tr => ({ name: tr.dataset.name, use: tr.querySelector("select").value, qk: tr.querySelector("input").value.trim() }));
  let r;
  try { r = api("loads_apply", { project: current.data, props }); }
  catch (e) { ldSetStatus(e.message.replace(/^ValueError: /, ""), "bad"); return; }
  replaceData(r.project);
  ldSetStatus(`Applied: ${current.summary.load_cases.length} load cases, ${current.summary.combinations.length} combinations. Click Save to keep them.`, "ok");
};
$("#regen").onclick = () => current && replaceData(api("regenerate", { project: current.data }));

// ---------------------------------------------------------------- materials / detailing / codes
let codes = null;
function initCodeTabs() {
  codes = api("codes");
  const opts = Object.keys(codes.grades).map(c => `<option>${esc(c)}</option>`).join("");
  $("#mCode").innerHTML = opts; $("#dCode").innerHTML = opts;
  $("#mCode").value = $("#dCode").value = "BS8110";
  mNote(); dExp();
  $("#catalogue").innerHTML = Object.entries(codes.catalogue).map(([area, items]) => `<h3 style="margin:12px 0 4px;font-size:14px;text-transform:capitalize">${esc(area)}</h3><table>${items.map(i => `<tr><td style="width:110px" class="${i.status === "available" ? "ok" : i.status === "profile" ? "" : "muted"}">${esc(i.status)}</td><td>${esc(i.id)}</td><td class="muted">${esc(i.title)}</td></tr>`).join("")}</table>`).join("");
}
function mNote() { $("#mNote").textContent = $("#mCode").value === "BS8110" ? "BS 8110 uses cube strength fcu." : "Cylinder strength (f'c / fck)."; }
$("#mCode").onchange = mNote;
$("#mGo").onclick = () => { try { traceCards(api("material", { code: $("#mCode").value, fc: +$("#mFc").value, fy: +$("#mFy").value, units: $("#mUnits").value }), $("#mOut")); } catch (e) { showError($("#mOut"), e); } };
function dExp() { $("#dExp").innerHTML = codes.exposures[$("#dCode").value].map(x => `<option>${esc(x)}</option>`).join(""); }
$("#dCode").onchange = dExp;
$("#dGo").onclick = () => { try { traceCards(api("detailing", { code: $("#dCode").value, element: $("#dEl").value, exposure: $("#dExp").value, fc: +$("#dFc").value, fy: +$("#dFy").value, bar: +$("#dBar").value }), $("#dOut")); } catch (e) { showError($("#dOut"), e); } };

// ---------------------------------------------------------------- 3D view
const COLORS = { column: 0x4f8fd6, beam: 0x8fb8e3, slab: 0xb8c4d0, wall: 0xc9a46a, retaining_wall: 0xa8794a, footing: 0x7d8a99, pile_cap: 0x7d8a99, pile: 0x5b6776, raft: 0x7d8a99, water_tank: 0x3fb7c9, stair: 0xd09b5b };
let THREE, Orbit, renderer, scene, camera, controls, built = false, meshes = [], diagGroup = null, diagData = null, selectedId = null;
async function initThree() {
  if (THREE) return true;
  try { THREE = await import("three"); Orbit = (await import("./vendor/OrbitControls.js")).OrbitControls; }
  catch (e) { $("#view").innerHTML = '<div style="color:#fff;padding:20px">The 3D view could not start: ' + esc(e.message) + '</div>'; return false; }
  renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true }); renderer.setPixelRatio(devicePixelRatio);
  $("#view").prepend(renderer.domElement);
  scene = new THREE.Scene(); scene.background = new THREE.Color(0x0f1720);
  camera = new THREE.PerspectiveCamera(45, 1, 0.1, 5000); camera.up.set(0, 0, 1);
  controls = new Orbit(camera, renderer.domElement);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x334455, 1.1));
  const d = new THREE.DirectionalLight(0xffffff, 1.2); d.position.set(50, -80, 120); scene.add(d);
  new ResizeObserver(resize).observe($("#view"));
  // click to select an element (for 2D Detail)
  let down = null;
  renderer.domElement.addEventListener("pointerdown", e => down = [e.clientX, e.clientY]);
  renderer.domElement.addEventListener("pointerup", e => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
    const r = renderer.domElement.getBoundingClientRect();
    const ray = new THREE.Raycaster(); ray.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1), camera);
    const hit = ray.intersectObjects(meshes.filter(m => m.visible && m.userData.id), true)[0];
    let o = hit && hit.object; while (o && !o.userData.id) o = o.parent;
    selectElement(o ? o.userData.id : null);
  });
  (function loop() { requestAnimationFrame(loop); controls.update(); renderer.render(scene, camera); })();
  return true;
}
function resize() { const r = $("#view").getBoundingClientRect(); if (!r.width) return; renderer.setSize(r.width, r.height); camera.aspect = r.width / r.height; camera.updateProjectionMatrix(); }
function mat(kind, extra = {}) {
  const mode = $("#viewMode").value;
  const base = { color: COLORS[kind] ?? 0xaaaaaa, roughness: .8, ...extra };
  if (mode === "transparent") Object.assign(base, { transparent: true, opacity: kind === "slab" ? .18 : .35, depthWrite: false });
  else if (mode === "solid" && ghosted()) Object.assign(base, { transparent: true, opacity: kind === "slab" ? .22 : .5, depthWrite: false });
  if (mode === "wire") base.wireframe = true;
  return new THREE.MeshStandardMaterial(base);
}
function prism(outline, z0, h, m) { const s = new THREE.Shape(outline.map(([x, y]) => new THREE.Vector2(x, y))); const mesh = new THREE.Mesh(new THREE.ExtrudeGeometry(s, { depth: h, bevelEnabled: false }), m); mesh.position.z = z0; return mesh; }
function segment(a, b, w, d, m) { const len = Math.hypot(b[0] - a[0], b[1] - a[1]); const mesh = new THREE.Mesh(new THREE.BoxGeometry(len, w, d), m); mesh.position.set((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2); mesh.rotation.z = Math.atan2(b[1] - a[1], b[0] - a[0]); return mesh; }
function addLine(pts, color, group = null) { const ln = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts.map(p => new THREE.Vector3(...p))), new THREE.LineBasicMaterial({ color })); (group || scene).add(ln); if (!group) meshes.push(ln); return ln; }
function centreLine(e) {
  if (e.shape === "box" || e.shape === "cylinder") { const c = e.center, h = e.size[2] / 2; return [[c[0], c[1], c[2] - h], [c[0], c[1], c[2] + h]]; }
  if (e.shape === "segment" || e.shape === "ramp") return [e.a, e.b];
  if (e.shape === "prism") return [...e.outline.map(p => [p[0], p[1], e.top]), [e.outline[0][0], e.outline[0][1], e.top]];
  if (e.shape === "tank") return [...e.outline.map(p => [p[0], p[1], e.bottom]), [e.outline[0][0], e.outline[0][1], e.bottom]];
  return null;
}
function build() {
  meshes.forEach(m => scene.remove(m)); meshes = [];
  const g = current.summary.geometry, mode = $("#viewMode").value;
  for (const e of g.elements) {
    let m;
    if (mode === "line") { const pts = centreLine(e); if (!pts) continue; m = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts.map(p => new THREE.Vector3(...p))), new THREE.LineBasicMaterial({ color: COLORS[e.kind] ?? 0xaaaaaa })); }
    else {
      const mt = e.disconnected ? new THREE.MeshStandardMaterial({ color: 0xd9342b }) : mat(e.kind);
      if (e.shape === "box") { m = new THREE.Mesh(new THREE.BoxGeometry(...e.size), mt); m.position.set(...e.center); m.rotation.z = (e.rotation || 0) * Math.PI / 180; }
      else if (e.shape === "cylinder") { m = new THREE.Mesh(new THREE.CylinderGeometry(e.radius, e.radius, e.size[2], 20), mt); m.rotation.x = Math.PI / 2; m.position.set(...e.center); }
      else if (e.shape === "segment" || e.shape === "ramp") m = segment(e.a, e.b, e.width, e.depth, mt);
      else if (e.shape === "prism") m = prism(e.outline, e.top - e.thickness, e.thickness, mt);
      else if (e.shape === "tank") {
        m = new THREE.Group(); m.add(prism(e.outline, e.bottom - e.base, e.base, mat("water_tank")));
        for (let i = 0; i < e.outline.length; i++) { const a = e.outline[i], b = e.outline[(i + 1) % e.outline.length]; m.add(segment([...a, (e.bottom + e.top) / 2], [...b, (e.bottom + e.top) / 2], e.wall, e.top - e.bottom, mat("wall"))); }
        m.add(prism(e.outline, e.bottom, e.water, new THREE.MeshStandardMaterial({ color: 0x3fb7c9, transparent: true, opacity: .45 })));
      } else continue;
      if (mode === "solid" && m.isMesh) { const edges = new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry), new THREE.LineBasicMaterial({ color: 0x1b2a3a, transparent: true, opacity: .35 })); m.add(edges); }
    }
    m.userData = { kind: e.kind, id: e.id, z: e.center ? e.center[2] : (e.a ? e.a[2] : e.top ?? e.bottom) };
    scene.add(m); meshes.push(m);
  }
  for (const l of g.grid) addLine([[l.a[0], l.a[1], 0], [l.b[0], l.b[1], 0]], 0x50657a);
  if (!g.elements.length && g.grid.length) {  // new project: show level planes as outlines
    const xs = g.grid.flatMap(l => [l.a[0], l.b[0]]), ys = g.grid.flatMap(l => [l.a[1], l.b[1]]);
    const x0 = Math.min(...xs) + 2, x1 = Math.max(...xs) - 2, y0 = Math.min(...ys) + 2, y1 = Math.max(...ys) - 2;
    for (const lv of g.levels) { const ln = addLine([[x0, y0, lv.z], [x1, y0, lv.z], [x1, y1, lv.z], [x0, y1, lv.z], [x0, y0, lv.z]], lv.name === "Roof" ? 0x6aa5dc : 0x9fb3c8); ln.userData = { kind: "level", z: lv.z }; }
    for (const l of g.grid) for (const lv of [g.levels[0], g.levels[g.levels.length - 1]]) addLine([[l.a[0], l.a[1], lv.z], [l.b[0], l.b[1], lv.z]], 0x50657a);
  }
  const kinds = [...new Set(g.elements.map(e => e.kind))];
  const loose = g.elements.filter(e => e.disconnected).map(e => e.mark || e.id);
  $("#legend").innerHTML = (kinds.length ? kinds.map(k => `<span class="pill"><span style="color:#${(COLORS[k] ?? 0xaaaaaa).toString(16).padStart(6, "0")}">■</span> ${esc(k.replace("_", " "))}</span>`).join("") : '<span class="muted small">Grid and levels only – no elements yet. Use <b>Generate frame</b> on the Workspace tab, or open a sample building.</span>') + (loose.length ? ` <span class="pill bad">Disconnected piles: ${loose.map(esc).join(", ")}</span>` : "");
  if (!built) resetView();
  built = true; filter(); highlight(); drawDiagram();
}
function resetView() {
  const g = current.summary.geometry; let [cx, cy] = g.center; let ext = g.extent;
  if (!g.elements.length && g.grid.length) { const xs = g.grid.flatMap(l => [l.a[0], l.b[0]]), ys = g.grid.flatMap(l => [l.a[1], l.b[1]]); cx = (Math.min(...xs) + Math.max(...xs)) / 2; cy = (Math.min(...ys) + Math.max(...ys)) / 2; ext = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)); }
  const top = Math.max(...g.levels.map(l => l.z), 3); const r = Math.max(ext, top) * 1.6;
  controls.target.set(cx, cy, top / 3); camera.position.set(cx + r * 0.8, cy - r, top / 3 + r * 0.7); controls.update();
}
function filter() {
  const zmax = parseFloat($("#lvlFilter").value);
  const piles = $("#showPiles").checked; // affects the 3D view only, never drawings or quantities
  meshes.forEach(m => { if (m.userData.kind) m.visible = (isNaN(zmax) || m.userData.z <= zmax + 0.01) && (piles || m.userData.kind !== "pile"); });
  if (diagGroup) diagGroup.children.forEach(o => { if (o.userData.z !== undefined) o.visible = isNaN(zmax) || o.userData.z <= zmax + 0.01; });
}
function highlight() {
  meshes.forEach(m => {
    if (!m.userData.id || !m.material || !m.material.emissive) return;
    m.material.emissive.setHex(m.userData.id === selectedId ? 0xff8800 : 0x000000);
    m.material.emissiveIntensity = m.userData.id === selectedId ? .6 : 0;
  });
}
function selectElement(id) {
  selectedId = id; highlight();
  if (id && $("#dtEl").querySelector(`option[value="${CSS.escape(id)}"]`)) { $("#dtEl").value = id; $("#diagInfo").textContent = `Selected ${$("#dtEl").selectedOptions[0].textContent}. Open the 2D Detail tab to see its reinforcement.`; dtLast = null; }
}

// -- diagrams --------------------------------------------------------------------
function textSprite(text, color = "#ffffff", size = 0.35) {
  const c = document.createElement("canvas"), ctx = c.getContext("2d"); const fs = 48;
  ctx.font = `600 ${fs}px system-ui, sans-serif`; const w = Math.ceil(ctx.measureText(text).width) + 16;
  c.width = w; c.height = fs + 16; ctx.font = `600 ${fs}px system-ui, sans-serif`;
  ctx.fillStyle = "rgba(15,23,32,.75)"; ctx.fillRect(0, 0, c.width, c.height);
  ctx.fillStyle = color; ctx.textBaseline = "middle"; ctx.fillText(text, 8, c.height / 2);
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false }));
  sp.scale.set(size * c.width / c.height, size, 1); sp.renderOrder = 10; return sp;
}
const fmtK = (v, unit, dp = 1) => `${(v / 1000).toFixed(dp)} ${unit}`;
function ribbon(a, b, vals, dir, scale, color, group, z) {
  // filled diagram in the plane through a–b spanned by dir
  const n = vals.length, pts = [], geo = new THREE.BufferGeometry(), pos = [];
  for (let i = 0; i < n; i++) { const t = i / (n - 1); const p = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]; pts.push([p, [p[0] + dir[0] * vals[i] * scale, p[1] + dir[1] * vals[i] * scale, p[2] + dir[2] * vals[i] * scale]]); }
  for (let i = 0; i < n - 1; i++) { const [p0, q0] = pts[i], [p1, q1] = pts[i + 1]; pos.push(...p0, ...q0, ...q1, ...p0, ...q1, ...p1); }
  geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  const mesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color, transparent: true, opacity: .45, side: THREE.DoubleSide, depthWrite: false }));
  mesh.userData.z = z; group.add(mesh);
  const ln = addLine(pts.map(p => p[1]), color, group); ln.userData.z = z;
  return pts;
}
function arrow(from, dir, len, color, group, z) {
  const v = new THREE.Vector3(...dir).normalize();
  const h = new THREE.ArrowHelper(v, new THREE.Vector3(...from), len, color, Math.min(len * .3, .5), Math.min(len * .18, .3));
  h.userData.z = z; group.add(h); return h;
}
function label(text, at, color, group, z) { if (!$("#diagValues").checked) return; const s = textSprite(text, color); s.position.set(...at); s.userData.z = z; group.add(s); }
function loadDiagrams(result) {
  if (!current || !pyCall) return;
  try { diagData = api("diagrams", { project: current.data, result: result || null }); }
  catch (e) { diagData = null; $("#diagInfo").textContent = e.message; return; }
  const sel = $("#diagResult"); const cur = diagData.result;
  sel.innerHTML = (diagData.cases.length ? `<optgroup label="Load cases">${diagData.cases.map(n => `<option>${esc(n)}</option>`).join("")}</optgroup>` : "") +
    (diagData.combinations.length ? `<optgroup label="Combinations">${diagData.combinations.map(n => `<option>${esc(n)}</option>`).join("")}</optgroup>` : "");
  if (cur) sel.value = cur;
}
function drawDiagram() {
  if (!scene) return;
  if (diagGroup) scene.remove(diagGroup);
  diagGroup = new THREE.Group(); scene.add(diagGroup);
  const kind = $("#diagKind").value;
  if (!kind) { $("#diagInfo").textContent = ""; return; }
  if (!diagData || diagData.result !== $("#diagResult").value) loadDiagrams($("#diagResult").value);
  const D = diagData;
  if (!D || !D.result) { $("#diagInfo").textContent = "No loads yet: apply loads on the Loads & combinations tab."; return; }
  const ext = current.summary.geometry.extent || 10, k = +$("#diagScale").value, mx = D.max;
  const sc = (m) => m ? k * ext * 0.06 / m : 0;
  let info = `${D.result}: ${D.describe}`;
  const up = [0, 0, 1];
  if (kind === "M" || kind === "V" || kind === "d") {
    const m = kind === "M" ? mx.M : kind === "V" ? mx.V : mx.d, s = sc(m);
    for (const b of D.beams) {
      const vals = b[kind]; if (!vals) continue;
      const sign = kind === "V" ? 1 : -1; // moments and deflection drawn on the tension / deflected side
      const pts = ribbon(b.a, b.b, vals.map(v => sign * v), up, s, kind === "M" ? 0xff6b6b : kind === "V" ? 0x5bd17a : 0xd77bff, diagGroup, b.a[2]);
      let i = 0; vals.forEach((v, j) => { if (Math.abs(v) > Math.abs(vals[i])) i = j; });
      if (Math.abs(vals[i]) > m * 0.25) label(kind === "d" ? `${(vals[i] * 1000).toFixed(1)} mm` : fmtK(vals[i], kind === "M" ? "kNm" : "kN"), pts[i][1], "#ffffff", diagGroup, b.a[2]);
    }
    if (kind !== "d") {  // column bending / shear from lateral loads
      const mc = kind === "M" ? mx.Mc : mx.Vc, s2 = sc(mc);
      for (const c of D.columns) {
        if (!c.Mx) continue;
        const dir = Math.abs(c.Vx) >= Math.abs(c.Vy) ? [1, 0, 0] : [0, 1, 0];
        const vals = kind === "M" ? (dir[0] ? c.My : c.Mx) : [dir[0] ? c.Vx : c.Vy, dir[0] ? c.Vx : c.Vy];
        if (!vals.some(v => Math.abs(v) > 1)) continue;
        ribbon(c.a, c.b, vals, dir, s2, kind === "M" ? 0xffa94d : 0x5bd17a, diagGroup, c.b[2]);
      }
    }
    info += kind === "M" ? ` · max beam M ${fmtK(mx.M, "kNm")}` + (mx.Mc ? ` · max column M ${fmtK(mx.Mc, "kNm")}` : "") :
      kind === "V" ? ` · max beam V ${fmtK(mx.V, "kN")}` : ` · max deflection ${(mx.d * 1000).toFixed(2)} mm (elastic, gross section)`;
  } else if (kind === "N") {
    const s = sc(mx.N);
    for (const c of D.columns) {
      if (!c.N) continue;
      ribbon(c.a, c.b, c.N, [1, 0, 0], s, c.N[0] >= 0 ? 0x4dabf7 : 0xff6b6b, diagGroup, c.b[2]);
      if (Math.abs(c.N[0]) > mx.N * 0.3) label(fmtK(c.N[0], "kN", 0), [c.a[0] + c.N[0] * s, c.a[1], (c.a[2] + c.b[2]) / 2], c.N[0] >= 0 ? "#9fd0ff" : "#ffb3b3", diagGroup, c.b[2]);
    }
    info += ` · max axial ${fmtK(mx.N, "kN", 0)} (blue compression, red tension)`;
  } else if (kind === "R") {
    for (const r of D.reactions) {
      const [fx, fy, fz] = r.F;
      if (Math.abs(fz) > 1) { const L = 0.5 + 2.5 * k * Math.abs(fz) / (mx.R || 1); arrow([r.pos[0], r.pos[1], r.pos[2] - L - 0.1], [0, 0, Math.sign(fz) || 1], L, 0x4dabf7, diagGroup, r.pos[2]); label(fmtK(fz, "kN", 0), [r.pos[0], r.pos[1], r.pos[2] - L - 0.5], "#9fd0ff", diagGroup, r.pos[2]); }
      if (Math.abs(fx) > 1 || Math.abs(fy) > 1) { const L = 0.4 + 1.5 * k * Math.hypot(fx, fy) / (mx.Rh || 1); arrow([r.pos[0], r.pos[1], r.pos[2]], [fx, fy, 0], L, 0xffd43b, diagGroup, r.pos[2]); }
    }
    const s = D.sum_reactions;
    info += ` · ΣFz = ${fmtK(s[2], "kN", 0)}` + (Math.abs(s[0]) + Math.abs(s[1]) > 1 ? `, ΣFx = ${fmtK(s[0], "kN")}, ΣFy = ${fmtK(s[1], "kN")}` : "");
  } else if (kind === "loads") {
    for (const al of D.area_loads) {
      const o = al.outline, n = 3;
      for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
        const u = (i + .5) / n, v = (j + .5) / n;
        const x = o[0][0] + (o[1][0] - o[0][0]) * u + (o[3][0] - o[0][0]) * v, y = o[0][1] + (o[1][1] - o[0][1]) * u + (o[3][1] - o[0][1]) * v;
        const L = 0.3 + 0.9 * k * al.q / (mx.q || 1); arrow([x, y, al.z + L + 0.05], [0, 0, -1], L, 0xff922b, diagGroup, al.z);
      }
      const cx = (o[0][0] + o[2][0]) / 2, cy = (o[0][1] + o[2][1]) / 2;
      label(`${(al.q / 1000).toFixed(2)} kN/m²`, [cx, cy, al.z + 1.6 * k], "#ffd8a8", diagGroup, al.z);
    }
    for (const pl of D.point_loads) { const F = pl.F, m = Math.hypot(...F); if (m < 1) continue; const L = 0.6 + 2 * k * m / (mx.P || 1); arrow([pl.pos[0] - F[0] / m * L, pl.pos[1] - F[1] / m * L, pl.pos[2] - F[2] / m * L], F, L, 0xffd43b, diagGroup, pl.pos[2]); label(fmtK(m, "kN"), [pl.pos[0] - F[0] / m * L, pl.pos[1] - F[1] / m * L, pl.pos[2] + .4], "#fff3bf", diagGroup, pl.pos[2]); }
    info += ` · ${D.area_loads.length} loaded slab panels` + (D.point_loads.length ? `, ${D.point_loads.length} point loads` : "") + ` · beam UDL from slabs up to ${fmtK(mx.w, "kN/m")}`;
  } else if (kind === "T") {
    info = "Torsion is not computed by the simplified frame analysis (it is zero for gravity loads on this regular grid). The FEM solver of the next phase will report it.";
  }
  $("#diagInfo").textContent = info;
  filter();
}
$("#lvlFilter").onchange = filter; $("#showPiles").onchange = filter; $("#resetView").onclick = () => current && built && resetView();
$("#viewMode").onchange = () => { if (current && THREE) build(); };
// solid elements are faded while a force diagram is shown, so the diagram inside them stays visible
const ghosted = () => ["N", "V", "M", "d", "T"].includes($("#diagKind").value);
let wasGhost = false;
$("#diagKind").onchange = () => { if (THREE && current && $("#viewMode").value === "solid" && ghosted() !== wasGhost) build(); else drawDiagram(); wasGhost = ghosted(); }; $("#diagScale").oninput = drawDiagram; $("#diagValues").onchange = drawDiagram;
$("#diagResult").onchange = () => { loadDiagrams($("#diagResult").value); drawDiagram(); };
async function draw() { if (!current) return; if (!(await initThree())) return; resize(); if (!built) { diagData = null; build(); } }

// ---------------------------------------------------------------- frame generator
let fgForm = null;
const fgIn = { column_b: "#fgCb", column_h: "#fgCh", beam_b: "#fgBb", beam_h: "#fgBh", slab_t: "#fgSt", footing_size: "#fgFs", footing_t: "#fgFt", footing_depth: "#fgFd" };
function frameForm() {
  if (!current || !pyCall) return;
  try { fgForm = api("frame_form", { project: current.data }); } catch (e) { $("#fgStatus").textContent = e.message; return; }
  for (const [k, s] of Object.entries(fgIn)) $(s).value = fgForm[k];
  for (const [k, s] of [["concrete", "#fgConc"], ["rebar", "#fgRebar"], ["exposure", "#fgExpo"]]) $(s).innerHTML = fgForm.options[k].map(o => `<option ${o === fgForm[k] ? "selected" : ""}>${esc(o)}</option>`).join("");
  $("#fgGb").checked = !!fgForm.ground_beams;
  $("#fgGo").disabled = false; $("#fgGo").textContent = fgForm.existing ? "Regenerate frame" : "Generate frame";
  $("#fgStatus").textContent = fgForm.existing ? `${fgForm.existing} generated elements in the model.` : ""; $("#fgStatus").className = "small muted";
}
$("#fgGo").onclick = () => {
  const props = { concrete: $("#fgConc").value, rebar: $("#fgRebar").value, exposure: $("#fgExpo").value, ground_beams: $("#fgGb").checked };
  for (const [k, s] of Object.entries(fgIn)) props[k] = $(s).value.trim();
  let r; try { r = api("frame_generate", { project: current.data, props }); } catch (e) { $("#fgStatus").textContent = e.message.replace(/^ValueError: /, ""); $("#fgStatus").className = "small bad"; return; }
  replaceData(r.project);
  const c = r.count; $("#fgStatus").textContent = `Generated ${c.column} columns, ${c.beam} beams, ${c.slab} slabs and ${c.footing} footings. See the 3D model tab; click Save to keep them.`; $("#fgStatus").className = "small ok";
};

// ---------------------------------------------------------------- 2D detail
let dtLast = null; // {id, svg, design}
const KIND_LABEL = { beam: "Beams", column: "Columns", slab: "Slabs", footing: "Footings" };
function detailList() {
  const sel = $("#dtEl"); if (!sel) return;
  dtLast = null;
  $("#sheet").innerHTML = '<p class="muted" style="padding:20px">Choose an element and press <b>Design and detail</b>.</p>'; $("#dtNotes").innerHTML = "";
  if (!current || !pyCall) return;
  let els = [];
  try { els = api("detail_elements", { project: current.data }); } catch (e) { $("#dtInfo").textContent = e.message; return; }
  const keep = sel.value;
  const groups = {};
  els.forEach(e => (groups[e.kind] = groups[e.kind] || []).push(e));
  sel.innerHTML = Object.keys(KIND_LABEL).filter(k => groups[k]).map(k => `<optgroup label="${KIND_LABEL[k]}">${groups[k].map(e => `<option value="${esc(e.id)}">${esc(e.mark)}${e.level ? " – " + esc(e.level) : ""}</option>`).join("")}</optgroup>`).join("");
  if (keep && els.some(e => e.id === keep)) sel.value = keep;
  const n = els.length, hasLoads = Object.keys(current.data.load_cases || {}).length > 0;
  $("#dtDesign").disabled = !n;
  $("#dtInfo").innerHTML = !n ? 'No beams, columns, slabs or footings yet. Use <b>Generate frame</b> on the Workspace tab, or open a sample building on the Projects tab.'
    : !hasLoads ? 'Apply loads on the <b>Loads</b> tab first; the reinforcement is designed from the analysis results.'
    : `${n} elements can be detailed. Pick one (or click it in the 3D model) and press <b>Design and detail</b>.`;
  if (!n) $("#sheet").innerHTML = '<p class="muted" style="padding:20px">Nothing to detail yet.</p>';
}
function fmtNum(v) { if (v === null || v === undefined) return "∞"; const a = Math.abs(v); return a >= 100 ? v.toFixed(0) : a >= 10 ? v.toFixed(1) : v.toFixed(2); }
function renderDetail() {
  const id = $("#dtEl").value; if (!id || !current) return;
  $("#dtInfo").textContent = "Designing and drawing…"; $("#dtInfo").className = "small muted";
  setTimeout(() => {
    let r;
    try { r = api("detail", { project: current.data, element: id }); }
    catch (e) { dtLast = null; $("#dtInfo").textContent = e.message.replace(/^ValueError: /, ""); $("#dtInfo").className = "small bad"; $("#sheet").innerHTML = ""; $("#dtNotes").innerHTML = ""; return; }
    dtLast = { id, svg: r.svg, design: r.design };
    const d = r.design, fails = d.checks.filter(c => !c.ok);
    $("#sheet").innerHTML = r.svg;
    $("#dtInfo").innerHTML = `<b>${esc(d.kind[0].toUpperCase() + d.kind.slice(1))} ${esc(d.mark)}</b> designed to ${esc(d.code_label)}: ` +
      (fails.length ? `<span class="bad">${fails.length} check${fails.length > 1 ? "s" : ""} failed (${fails.map(c => esc(c.name)).join("; ")})</span>` : '<span class="ok">all checks pass</span>') +
      `. Steel ${d.totals.reduce((s, t) => s + t.mass, 0).toFixed(1)} kg.`;
    $("#dtInfo").className = "small";
    const rows = d.checks.map(c => `<tr><td>${esc(c.name)}</td><td>${fmtNum(c.demand)} ${esc(c.op)} ${fmtNum(c.capacity)} ${esc(c.unit)}</td><td>${c.util === null ? "–" : c.util.toFixed(2)}</td><td class="${c.ok ? "ok" : "bad"}">${c.ok ? "OK" : "FAIL"}</td><td class="muted">${esc(c.clause)}</td></tr>`).join("");
    $("#dtNotes").innerHTML = `<div class="card"><h2>Design calculation (${esc(d.code_label)})</h2><pre class="trace">${esc(d.trace.join("\n"))}</pre>` +
      (d.warnings.length ? `<p class="warn small">${d.warnings.map(esc).join("<br>")}</p>` : "") + `</div>` +
      `<div class="card"><h2>Design checks</h2><table><tr><th>Check</th><th>Demand vs capacity</th><th>η</th><th></th><th>Clause</th></tr>${rows}</table></div>`;
  }, 30);
}
function download(name, text, type) {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
$("#dtDesign").onclick = renderDetail;
$("#dtEl").onchange = () => { if (dtLast) renderDetail(); };
$("#dtPrint").onclick = () => { if (!dtLast) renderDetail(); setTimeout(() => window.print(), dtLast ? 0 : 400); };
$("#dtSvg").onclick = () => { if (!dtLast) return renderDetail(); download(`${dtLast.design.kind}-${dtLast.design.mark}.svg`, dtLast.svg, "image/svg+xml"); };
$("#dtDxf").onclick = () => {
  if (!dtLast) return renderDetail();
  try { const r = api("detail_dxf", { project: current.data, element: dtLast.id }); download(r.name, r.dxf, "application/dxf"); }
  catch (e) { $("#dtInfo").textContent = e.message; $("#dtInfo").className = "small bad"; }
};

// ---------------------------------------------------------------- piles
let pf = null; // {form, inputs, last: {result, svg, key}, dirtyKey}
const SOIL_TYPES = ["fill", "clay", "silt", "sand", "gravel", "rock", "peat"];
const numOrNull = v => { const t = String(v ?? "").trim(); if (t === "") return null; const n = parseFloat(t); return isFinite(n) ? n : null; };
const pfKey = () => JSON.stringify(pfRead());
function stdList(id, list) { $(id).innerHTML = list.map(s => `<option value="${esc(s.label)}"></option>`).join(""); }
function stdId(kind, label) { const l = pf.form.standards[kind]; const m = l.find(s => s.label === label) || l.find(s => s.label.toLowerCase().includes(String(label).toLowerCase())); return m ? m.id : null; }
function stdLabel(kind, id) { const m = pf.form.standards[kind].find(s => s.id === id); return m ? m.label : ""; }
function pileInit(support = null, fid = null) {
  if (!current || !pyCall || !$("#pfSup")) return;
  let f;
  try { f = api("pile_form", { project: current.data, support, fid }); }
  catch (e) { $("#pfInfo").textContent = e.message; $("#pfDesign").disabled = true; return; }
  pf = { form: f, inputs: f.inputs, last: null };
  const sups = f.supports;
  $("#pfSup").innerHTML = sups.map(s => `<option value="${esc(s.id)}">${esc(s.mark)}${s.grid ? " – grid " + esc(s.grid) : ""}</option>`).join("");
  $("#pfIds").innerHTML = f.foundations.map(x => `<option value="${esc(x.id)}">${esc(x.support)} · rev ${x.revision} · ${esc(x.status)}${x.stale ? " · recalculation required" : ""}</option>`).join("");
  stdList("#pfGeoList", f.standards.geotech); stdList("#pfStrList", f.standards.structural); stdList("#pfCapList", f.standards.cap);
  $("#pfConc").innerHTML = f.concretes.map(c => `<option>${esc(c)}</option>`).join("");
  $("#pfRebar").innerHTML = f.rebars.map(c => `<option>${esc(c)}</option>`).join("");
  $("#pfDes").innerHTML = f.steel_catalogue.map(c => `<option>${esc(c)}</option>`).join("");
  pfFill(f.inputs);
  const ok = sups.length && f.has_loads;
  $("#pfDesign").disabled = !ok; $("#pfApply").disabled = true;
  const stale = f.foundations.filter(x => x.stale).map(x => x.id);
  $("#pfInfo").innerHTML = !sups.length ? "No columns at the lowest level yet. Use <b>Generate frame</b> on the Workspace tab."
    : !f.has_loads ? "Apply loads on the <b>Loads</b> tab first: pile loads come from the column reactions."
    : `Design the piles and cap for one column. ${f.foundations.length} saved pile foundation${f.foundations.length === 1 ? "" : "s"}` +
      (stale.length ? ` – <span class="warn">recalculation required for ${stale.map(esc).join(", ")} (inputs or loads changed since the saved revision)</span>.` : ".");
  $("#pfResults").innerHTML = ""; $("#pfNote").innerHTML = ""; $("#pfSheetCard").style.display = "none"; pfBadge();
}
function pfFill(I) {
  $("#pfSup").value = I.support || ""; $("#pfId").value = I.foundation_id || "";
  $("#pfGeo").value = stdLabel("geotech", I.standards.geotech); $("#pfStr").value = stdLabel("structural", I.standards.structural); $("#pfCap").value = stdLabel("cap", I.standards.cap);
  $$("[data-std]").forEach(el => el.value = I.standards[el.dataset.std] ?? "");
  $$("[data-soil]").forEach(el => el.value = I.soil[el.dataset.soil] ?? "");
  $$("[data-pile]").forEach(el => {
    let v = I.pile[el.dataset.pile];
    if (v !== null && v !== undefined && v !== "") { if ("mm" in el.dataset) v = +(v * 1000).toFixed(1); if ("cm2" in el.dataset) v = +(v * 1e4).toFixed(2); if ("cm4" in el.dataset) v = +(v * 1e8).toFixed(0); }
    el.value = v ?? "";
  });
  $$("[data-c]").forEach(el => el.value = I.constraints[el.dataset.c] ?? "");
  $$("[data-l]").forEach(el => el.value = I.layout[el.dataset.l] ?? "");
  $("#pfPos").value = (I.layout.positions || []).map(p => `${p[0]}, ${p[1]}`).join("\n");
  pfLayers(); pfExtra(); pfCustom(); pfShape(); pfSoilSvg();
}
const visible = el => !el.closest("[data-shapes]") || el.closest("[data-shapes]").style.display !== "none";
function pfRead() {
  const I = JSON.parse(JSON.stringify(pf.inputs));
  I.support = $("#pfSup").value; I.foundation_id = $("#pfId").value.trim() || I.foundation_id;
  I.standards.geotech = stdId("geotech", $("#pfGeo").value) || I.standards.geotech;
  I.standards.structural = stdId("structural", $("#pfStr").value) || I.standards.structural;
  I.standards.cap = stdId("cap", $("#pfCap").value) || I.standards.cap;
  $$("[data-std]").forEach(el => I.standards[el.dataset.std] = el.dataset.std === "custom_fs" ? numOrNull(el.value) : el.value);
  $$("[data-soil]").forEach(el => I.soil[el.dataset.soil] = numOrNull(el.value));
  $$("[data-pile]").forEach(el => {
    if (!visible(el)) return;
    const k = el.dataset.pile;
    if (el.tagName === "SELECT" || k === "sizes") { I.pile[k] = el.value; return; }
    let v = numOrNull(el.value);
    if (v !== null) { if ("mm" in el.dataset) v /= 1000; if ("cm2" in el.dataset) v /= 1e4; if ("cm4" in el.dataset) v /= 1e8; }
    I.pile[k] = v;
  });
  $$("[data-c]").forEach(el => I.constraints[el.dataset.c] = el.tagName === "SELECT" || ["bars", "construction"].includes(el.dataset.c) ? el.value : numOrNull(el.value));
  $$("[data-l]").forEach(el => I.layout[el.dataset.l] = el.dataset.l === "mode" ? el.value : numOrNull(el.value));
  const pos = $("#pfPos").value.split("\n").map(l => l.split(/[,;\s]+/).filter(Boolean).map(Number)).filter(p => p.length === 2 && p.every(isFinite));
  I.layout.positions = I.layout.mode === "manual" && pos.length ? pos : null;
  return I;
}
function pfShape() {
  const sh = $("#pfShape").value;
  $$("#piles [data-shapes]").forEach(el => el.style.display = el.dataset.shapes.split(" ").includes(sh) ? "" : "none");
  $("#pfSizesL").textContent = { circular: "Diameters to try (mm)", square: "Sides to try (mm)", rectangular: "Widths w to try (mm)", hollow_circular: "Outside diameters to try (mm)" }[sh] || "Sizes";
  const man = $("#pfMode").value === "manual";
  $$("#piles [data-manual]").forEach(el => el.style.display = man ? "" : "none");
  const custom = stdId("geotech", $("#pfGeo").value) === "custom";
  $("#pfFsL").style.display = custom ? "" : "none";
  const flags = ["geotech", "structural", "cap"].filter(k => stdId(k, $({ geotech: "#pfGeo", structural: "#pfStr", cap: "#pfCap" }[k]).value) === "custom");
  $("#pfStdNote").innerHTML = flags.length ? `<span class="warn">Other / Custom standard selected for ${flags.join(", ")}: the checks run with the nearest built-in method and are flagged for manual verification.</span>` : "Pick each standard from the list (type to search). Edition, part, national annex and amendments are recorded on the drawing and the calculation note.";
}
function pfLayers() {
  const L = pf.inputs.soil.layers;
  $("#pfLayers").innerHTML = L.map((l, i) => `<tr data-i="${i}">
    <td><input class="nm" data-k="name" value="${esc(l.name)}"></td>
    <td><select data-k="type">${SOIL_TYPES.map(t => `<option ${t === l.type ? "selected" : ""}>${t}</option>`).join("")}</select></td>
    ${["thickness", "gamma", "gamma_sat", "cu", "phi", "spt_n", "ucs"].map(k => `<td><input data-k="${k}" inputmode="decimal" value="${l[k] ?? ""}"></td>`).join("")}
    <td><input type="checkbox" data-k="nsf" ${l.nsf ? "checked" : ""}></td>
    <td style="white-space:nowrap"><button class="ghost" data-a="up" title="Move up">↑</button><button class="ghost" data-a="down" title="Move down">↓</button><button class="ghost" data-a="split" title="Split into two layers">Split</button><button class="ghost" data-a="del" title="Delete">✕</button></td></tr>`).join("");
}
function pfSoilSvg() { try { $("#pfSoilSvg").innerHTML = api("pile_soil_svg", { soil: pf.inputs.soil }); } catch (e) { $("#pfSoilSvg").textContent = e.message; } }
const pfSoilSoon = debounce(pfSoilSvg, 200);
function pfCombos() {
  if (pf.last) return pf.last.result.combos.filter(c => !pf.inputs.loads.custom.some(u => u.name === c.name)).map(c => ({ name: c.name, kind: c.kind }));
  return (current.summary.combinations || []).filter(c => ["ULS", "SLS"].includes(c.limit_state)).map(c => ({ name: c.name, kind: c.limit_state }));
}
function pfExtra() {
  const ex = pf.inputs.loads.extra || {};
  const rows = pfCombos();
  $("#pfExtra").innerHTML = rows.length ? rows.map(c => `<tr data-n="${esc(c.name)}"><td>${esc(c.name)}</td><td class="small">${c.kind === "ULS" ? "factored" : "service"}</td>${["N", "Hx", "Hy", "Mx", "My", "T"].map(k => `<td><input data-k="${k}" inputmode="decimal" value="${(ex[c.name] || {})[k] ?? ""}"></td>`).join("")}</tr>`).join("")
    : '<tr><td colspan="8" class="muted">No combinations yet.</td></tr>';
}
function pfCustom() {
  const cu = pf.inputs.loads.custom || [];
  $("#pfCustom").innerHTML = cu.map((c, i) => `<tr data-i="${i}"><td><input data-k="name" value="${esc(c.name || "")}"></td><td><select data-k="kind"><option value="ULS" ${c.kind !== "SLS" ? "selected" : ""}>ULS (factored)</option><option value="SLS" ${c.kind === "SLS" ? "selected" : ""}>SLS (service)</option></select></td>${["N", "Hx", "Hy", "Mx", "My", "T"].map(k => `<td><input data-k="${k}" inputmode="decimal" value="${c[k] ?? ""}"></td>`).join("")}<td><button class="ghost" data-a="del">✕</button></td></tr>`).join("") || '<tr><td colspan="9" class="muted small">None. Use this for loads not in the model, e.g. a wall line load or a tank.</td></tr>';
}
function pfBadge() {
  const b = $("#pfBadge");
  if (!pf || !pf.last) { b.innerHTML = ""; return; }
  const stale = pf.last.key !== pfKey();
  const st = pf.last.result.status;
  b.innerHTML = (stale ? '<span class="badge STALE">Recalculation required</span> ' : "") + `<span class="badge ${st}">${st}</span>` + (pf.last.saved && !stale ? ` <span class="small muted">saved rev ${pf.last.revision}</span>` : "");
  $("#pfSheet").style.opacity = stale ? .45 : 1;
  $("#pfApply").disabled = stale;
}
function pfChanged() { pf.inputs = pfRead(); pfShape(); pfBadge(); }
$("#piles").addEventListener("input", e => {
  if (!pf) return;
  const t = e.target;
  const tr = t.closest("#pfLayers tr");
  if (tr) {
    const l = pf.inputs.soil.layers[+tr.dataset.i], k = t.dataset.k;
    l[k] = k === "nsf" ? t.checked : (k === "name" || k === "type") ? t.value : numOrNull(t.value);
    pfSoilSoon(); pfBadge(); return;
  }
  const ex = t.closest("#pfExtra tr");
  if (ex) { const n = ex.dataset.n, E = pf.inputs.loads.extra; E[n] = E[n] || {}; E[n][t.dataset.k] = numOrNull(t.value); pfBadge(); return; }
  const cu = t.closest("#pfCustom tr");
  if (cu && cu.dataset.i !== undefined) { const c = pf.inputs.loads.custom[+cu.dataset.i]; c[t.dataset.k] = ["name", "kind"].includes(t.dataset.k) ? t.value : numOrNull(t.value); pfBadge(); return; }
  if (t.dataset.soil) { pf.inputs.soil[t.dataset.soil] = numOrNull(t.value); pfSoilSoon(); }
  if (t.id === "pfId" || t.id === "pfSup") return;
  pfChanged();
});
$("#piles").addEventListener("change", e => { if (pf && e.target.tagName === "SELECT" && !e.target.closest("tr") && e.target.id !== "pfSup") pfChanged(); });
$("#pfLayers").addEventListener("click", e => {
  const a = e.target.dataset.a; if (!a) return;
  const L = pf.inputs.soil.layers, i = +e.target.closest("tr").dataset.i;
  if (a === "up" && i > 0) [L[i - 1], L[i]] = [L[i], L[i - 1]];
  if (a === "down" && i < L.length - 1) [L[i + 1], L[i]] = [L[i], L[i + 1]];
  if (a === "split") { const t = (L[i].thickness || 2) / 2; L[i].thickness = t; L.splice(i + 1, 0, { ...L[i], name: L[i].name + " (lower)" }); }
  if (a === "del" && L.length > 1) L.splice(i, 1);
  pfLayers(); pfSoilSvg(); pfBadge();
});
$("#pfAddLayer").onclick = () => { pf.inputs.soil.layers.push({ name: "New layer", type: "sand", thickness: 3, gamma: 19, gamma_sat: 20, cu: null, phi: 32, spt_n: null, ucs: null, E: null, nsf: false }); pfLayers(); pfSoilSvg(); pfBadge(); };
$("#pfAddCombo").onclick = () => { pf.inputs.loads.custom.push({ name: `USER${pf.inputs.loads.custom.length + 1}`, kind: "ULS", N: 0, Hx: 0, Hy: 0, Mx: 0, My: 0, T: 0 }); pfCustom(); pfBadge(); };
$("#pfCustom").addEventListener("click", e => { if (e.target.dataset.a === "del") { pf.inputs.loads.custom.splice(+e.target.closest("tr").dataset.i, 1); pfCustom(); pfBadge(); } });
$("#pfSup").onchange = () => { const fid = $("#pfId").value.trim(); pileInit($("#pfSup").value, null); if (fid && !pf.form.foundations.some(x => x.id === fid)) { $("#pfId").value = fid; pf.inputs.foundation_id = fid; } };
$("#pfId").onchange = () => { const fid = $("#pfId").value.trim(); if (pf.form.foundations.some(x => x.id === fid)) pileInit(null, fid); else pf.inputs.foundation_id = fid; };
function pfStatus(msg, cls = "") { $("#pfStatus").textContent = msg; $("#pfStatus").className = "small " + cls; }
function chkRows(list) { return list.map(c => `<tr><td>${esc(c.name)}</td><td>${fmtNum(c.demand)} ${esc(c.op)} ${fmtNum(c.capacity)} ${esc(c.unit)}</td><td>${c.util === null ? "–" : c.util.toFixed(2)}</td><td class="${c.ok ? "ok" : "bad"}">${c.ok ? "OK" : "FAIL"}</td><td class="muted small">${esc(c.clause)}</td></tr>`).join(""); }
function pfDesign(option, done = "") {
  if (!pf) return;
  pf.inputs = pfRead();
  if (option !== undefined) pf.inputs.option = option;
  pfStatus("Designing piles and cap…", "muted");
  setTimeout(() => {
    let r;
    try { r = api("pile_design", { project: current.data, inputs: pf.inputs }); }
    catch (e) { pfStatus(e.message.replace(/^ValueError: /, ""), "bad"); return; }
    pf.last = { result: r.result, svg: r.svg, key: pfKey(), saved: r.saved, revision: r.revision };
    pfStatus(done, done ? "ok" : ""); pfRender(); pfExtra(); pfBadge();
  }, 30);
}
function pfRender() {
  const r = pf.last.result, L = r.layout, P = r.pile, k = 1e3;
  const opts = r.options.map(o => `<tr class="${o.key === r.selected ? "sel" : ""}"><td><input type="radio" name="pfOpt" value="${esc(o.key)}" ${o.key === r.selected ? "checked" : ""} ${o.length ? "" : "disabled"}></td><td>${esc(o.section)}</td><td>${o.length ?? "–"}</td><td>${o.n}</td><td>${esc(o.cap)}</td><td>${o.settlement ?? "–"}</td><td>${o.volume ?? "–"}</td><td class="${o.ok ? "" : "bad"}">${esc(o.govern || "")}${o.util !== null ? ` (${o.util})` : ""}</td></tr>`).join("");
  const reac = r.combos.map(c => `<tr><td>${esc(c.name)}</td><td>${c.kind}</td><td>${(c.N / k).toFixed(0)}</td>${c.P.map((p, i) => `<td>${(p / k).toFixed(0)}</td>`).join("")}</tr>`).join("");
  const groups = [...new Set(r.checks.map(c => c.group))];
  $("#pfResults").innerHTML = `
  <div class="card"><h2>Result – ${esc(r.foundation_id)} under ${esc(r.support.mark)}</h2>
    <p><span class="badge ${r.status}">${r.status}</span> ${L.n} No. ${esc(P.geo.label)} ${esc(P.installation)} ${esc(P.material)} piles, ${P.L.toFixed(1)} m long (cut-off ${P.cut_el.toFixed(2)} m, toe ${P.toe_el.toFixed(2)} m);
    cap ${L.Lc.toFixed(2)} × ${L.Bc.toFixed(2)} × ${L.h.toFixed(2)} m. Resistance ${(P.Rc / k).toFixed(0)} kN compression, ${(P.Rt / k).toFixed(0)} kN tension (${esc(P.basis)} loads).
    Governing: pile ${esc(r.governing.pile)} under ${esc(r.governing.combo)} – ${esc(r.governing.check)}.</p>
    ${r.flags.length ? `<p class="warn small">${r.flags.map(esc).join("<br>")}</p>` : ""}
  </div>
  <div class="card"><h2>Options compared</h2><p class="small muted">Pick a row to use that option; the cap and drawings are redesigned for it.</p>
    <div class="scroll"><table class="pf-opt"><tr><th></th><th>Section</th><th>Length (m)</th><th>Piles</th><th>Cap L × B × h (m)</th><th>Settlement (mm)</th><th>Concrete (m³)</th><th>Governing check (η)</th></tr>${opts}</table></div></div>
  <div class="card"><h2>Pile-head reactions (kN, + = compression)</h2><div class="scroll"><table><tr><th>Combination</th><th></th><th>N</th>${L.piles.map(q => `<th>${esc(q.id)}</th>`).join("")}</tr>${reac}</table></div></div>
  <div class="card"><h2>Checks</h2><table><tr><th>Check</th><th>Demand vs capacity</th><th>η</th><th></th><th>Basis</th></tr>${groups.map(g => `<tr class="sec"><th colspan="5">${esc(g)}</th></tr>` + chkRows(r.checks.filter(c => c.group === g))).join("")}</table></div>`;
  $$("input[name=pfOpt]").forEach(el => el.onchange = () => pfDesign(el.value));
  $("#pfSheetCard").style.display = ""; $("#pfSheet").innerHTML = pf.last.svg;
  $("#pfNote").innerHTML = `<div class="card"><h2>Calculation note</h2>${r.note.map(s => `<h3 class="small" style="margin:12px 0 4px">${esc(s.title)}</h3><pre class="trace">${esc(s.lines.join("\n"))}</pre>` +
    (s.checks && s.checks.length ? `<table>${chkRows(s.checks)}</table>` : "")).join("")}</div>`;
}
$("#pfDesign").onclick = () => pfDesign(null);
$("#pfApply").onclick = () => {
  if (!pf || !pf.last) return;
  try {
    const r = api("pile_apply", { project: current.data, inputs: pf.inputs });
    const fid = pf.inputs.foundation_id;
    replaceData(r.project);
    pileInit(null, fid);
    pfDesign(undefined, `Saved ${fid} revision ${r.revision}: cap and ${r.piles.length} piles added to the model` + (r.disconnected.length ? `; disconnected piles: ${r.disconnected.join(", ")}` : "") + ". Save the project to keep it.");
  } catch (e) { pfStatus(e.message, "bad"); }
};
$("#pfPrint").onclick = () => { document.body.classList.add("print-piles"); setTimeout(() => { window.print(); document.body.classList.remove("print-piles"); }, 50); };
$("#pfSvg").onclick = () => { if (pf && pf.last) download(`pile-foundation-${pf.last.result.foundation_id}.svg`, pf.last.svg, "image/svg+xml"); };
$("#pfDxf").onclick = () => { try { const r = api("pile_dxf", { project: current.data, inputs: pf.inputs }); download(r.name, r.dxf, "application/dxf"); } catch (e) { pfStatus(e.message, "bad"); } };

// ---------------------------------------------------------------- boot
window.addEventListener("beforeunload", e => { if (current && current.dirty) { e.preventDefault(); e.returnValue = ""; } });
updateHeader();
refreshList();
try {
  await loadEngine();
  const inf = api("info");
  $("#ver").textContent = "v" + inf.version; $("#disc").textContent = inf.disclaimer;
  initCodeTabs();
  setStatus("");
  npUpdate();
} catch (e) { setStatus("The calculation engine failed to load: " + e.message, "err"); console.error(e); }
