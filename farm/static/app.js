const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const mmss = (n) => { n = Math.max(0, n|0); const m = Math.floor(n/60); return m + ":" + String(n%60).padStart(2,"0"); };
const dt = (s) => (s ? new Date(s).toLocaleString("ru-RU", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");

let state = null;
let lastSig = null;
let lastFlavor = null;
let pkgSig = null;
let flavor = localStorage.getItem("farm.flavor") || "irz";
let plat = localStorage.getItem("farm.platform") || "";
let cfgKind = "dist";
let logTimer = null;
let pollTimer = null;
let chosen = null;
const checked = new Set();

async function api(path, opts) {
  const r = await fetch(path, opts);
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || r.statusText);
  return data;
}

async function loadState() {
  state = await api("/api/state");
  if (!state.flavors.some((f) => f.name === flavor)) flavor = state.flavors[0]?.name || "irz";
  const sig = JSON.stringify({
    builds: state.builds.map((b) => [b.id, b.status, b.published, b.live ? b.live.current : 0]),
    pubs: state.flavors.map((f) => [f.name, f.last_publish && f.last_publish.ts]),
    up: [state.upstream.head, state.upstream.commits.length],
    plats: state.platforms.map((p) => [p.name, p.sdk_ok]),
    pull: state.pull && state.pull.ts,
  });
  if (sig !== lastSig) {
    lastSig = sig;
    render();
  }
  const running = state.builds.some((b) => b.status === "running");
  clearTimeout(pollTimer);
  pollTimer = setTimeout(loadState, running ? 3000 : 30000);
}

function render() {
  const farm = state.farm;
  $("#repostatus").textContent = `${farm.branch} · ${farm.head.slice(0, 9)} · ${farm.dirty ? "есть локальные изменения" : "чисто"} · ${farm.repo}`;
  $("#pulled").textContent = state.pull
    ? `апстрим проверен ${dt(state.pull.ts)} · позади ${state.pull.behind}`
    : "апстрим ещё не проверялся";

  const cur = state.flavors.find((f) => f.name === flavor) || state.flavors[0];
  flavor = cur.name;
  if (!plat || !state.platforms.some((p) => p.name === plat)) plat = cur.sdk_platform;
  if (!plat) plat = state.platforms[0] && state.platforms[0].name;
  const curPlat = state.platforms.find((p) => p.name === plat);
  if (curPlat && curPlat.brands && curPlat.brands.length && !curPlat.brands.includes(cur.brand)) {
    plat = cur.sdk_platform;
    localStorage.setItem("farm.platform", plat);
  }
  $("#flavors").innerHTML = state.flavors
    .map((f) => `<button data-flavor="${esc(f.name)}" class="${f.name === flavor ? "on" : ""}">${esc(f.brand)} · /opkg/${esc(f.feed)}</button>`)
    .join("");
  $("#flavors").querySelectorAll("button").forEach((b) =>
    b.addEventListener("click", () => {
      flavor = b.dataset.flavor;
      localStorage.setItem("farm.flavor", flavor);
      const f = state.flavors.find((x) => x.name === flavor);
      if (f) { plat = f.sdk_platform; localStorage.setItem("farm.platform", plat); }
      lastFlavor = null;
      render();
      loadPackages(true);
      loadConfig();
    })
  );

  if (cur.last_publish) {
    $("#feedstat").textContent = `опубликован ${dt(cur.last_publish.ts)} · ${cur.last_publish.packages} пакетов`;
  } else if (cur.feed_info && cur.feed_info.exists) {
    $("#feedstat").textContent = `в фиде ${cur.feed_info.packages} пакетов (${dt(cur.feed_info.ts)}) · ферма ещё не публиковала`;
  } else {
    $("#feedstat").textContent = "фид пуст — ферма ещё не публиковала";
  }

  renderPlatforms();
  renderUpstream();
  renderBuilds();
  renderControls();
  if (lastFlavor !== flavor) {
    lastFlavor = flavor;
    loadPackages(true);
    loadConfig();
  } else {
    // render() вызывается только при изменении состояния, поэтому список
    // пакетов обновляем и после завершения сборки, а не только пока она идёт.
    loadPackages(false);
  }
}

function openPlat(name) {
  location.href = `/platform/${encodeURIComponent(name)}`;
}

function renderPlatforms() {
  const curBrand = (state.flavors.find((f) => f.name === flavor) || {}).brand;
  const head = `<div class="row head plat"><span>Платформа</span><span>Board</span><span>Arch / target</span><span>SDK</span><span>Статус</span><span></span></div>`;
  const rows = state.platforms
    .map((p) => {
      const sdk = p.sdk_ok ? `<span class="st ok">ok</span>` : `<span class="st ${p.status === "active" ? "err" : "mut"}">${p.status === "active" ? "нет" : "planned"}</span>`;
      const brands = p.brands || [];
      const off = brands.length && curBrand && !brands.includes(curBrand) ? " na" : "";
      const cls = p.name === plat ? " sel" : "";
      const why = off ? ` title="нет сборок ${esc(curBrand)} — только ${esc(brands.join(', '))}"` : "";
      const st = p.status === "active"
        ? `<span class="st mut">active</span>${off ? ` <span class="st mut">· только ${esc(brands.join(', '))}</span>` : ""}`
        : `<span class="st mut">planned</span>`;
      return `<div class="row plat clickable${cls}${off}" data-plat="${esc(p.name)}"${why}><span class="name">${esc(p.name)}</span><span class="mono">${esc(p.board)}</span>
        <span class="mono">${esc(p.arch)} · ${esc(p.target)}</span><span>${sdk}</span><span>${st}</span>
        <span><button class="pbtn" data-gear="${esc(p.name)}">настройки</button></span></div>`;
    })
    .join("");
  $("#platforms").innerHTML = head + rows;
  $("#platforms").querySelectorAll("[data-plat]").forEach((row) =>
    row.addEventListener("click", (ev) => {
      if (ev.target.dataset.gear) return;
      if (row.classList.contains("na")) return;
      plat = row.dataset.plat;
      localStorage.setItem("farm.platform", plat);
      renderPlatforms();
      loadConfig();
    })
  );
  $("#platforms").querySelectorAll("[data-gear]").forEach((g) =>
    g.addEventListener("click", (ev) => { ev.stopPropagation(); openPlat(g.dataset.gear); })
  );
  const active = state.platforms.filter((p) => p.status === "active").length;
  $("#platsum").textContent = `${active} активных · пакеты all, сборка на flavor`;
  const add = document.querySelector("#addplat");
  if (add) add.onclick = () => { location.href = "/platform/new"; };
}

function renderUpstream() {
  const up = state.upstream;
  $("#uptitle").textContent = "Апстрим · wrtnavsegda";
  $("#upback").style.display = "none";
  $("#uptop").textContent = up.base
    ? `HEAD ${up.head.slice(0, 9)} · сборка из ${up.base.slice(0, 9)} · ${up.commits.length} коммитов`
    : `HEAD ${up.head.slice(0, 9)} · опубликованной сборки ещё нет`;
  $("#commits").innerHTML = up.commits.length
    ? up.commits
        .map((c) => `<div class="commit${c.published ? " cur" : ""}" data-hash="${esc(c.hash)}"><span class="h">${esc(c.hash)}${c.published ? ' <span class="tagpub">в фиде</span>' : ""}${c.head ? ' <span class="taghead">HEAD</span>' : ""}</span><span>${esc(c.date)} · ${esc(c.subject)}</span></div>`)
        .join("")
    : `<div class="empty">Нет новых коммитов после опубликованной сборки.</div>`;
}

function renderBuilds() {
  const head = `<div class="row head bld"><span>#</span><span>Flavor</span><span>Платформа</span><span>Начата</span><span>Статус</span><span></span></div>`;
  const rows = state.builds
    .map((b) => {
      let st;
      if (b.status === "ok") st = `<span class="st ok">ok</span>`;
      else if (b.status === "running") {
        const l = b.live || {};
        st = `<span class="st warn">идёт ${l.current || 0}/${l.total || 0} · ${mmss(l.elapsed || 0)} · +${l.idle || 0}с</span>`;
      } else if (b.status === "dry-run") st = `<span class="st mut">dry-run</span>`;
      else if (b.status === "failed") st = `<span class="st err">ошибка сборки</span>`;
      else if (b.status === "stopped") st = `<span class="st err">остановлена</span>`;
      else st = `<span class="st err">${esc(b.status)}</span>`;
      const pub = b.published ? ` · опубликовано` : "";
      return `<div class="row bld"><span class="mono">${b.id}</span><span>${esc(b.flavor)}</span><span class="mono">${esc(b.platform)}</span>
        <span class="mono">${dt(b.started)}</span><span>${st}${pub}</span>
        <span style="display:flex;gap:6px;justify-content:flex-end"><a class="button" href="/build/${b.id}">сборка</a>${b.status === "failed" || b.status === "stopped" ? `<button class="mini" data-logb="${b.id}">лог</button>` : ""}</span></div>`;
    })
    .join("");
  $("#builds").innerHTML = head + (rows || `<div class="empty">Сборок ещё нет.</div>`);
  $("#builds").querySelectorAll("[data-logb]").forEach((b) =>
    b.addEventListener("click", () => openLog(b.dataset.logb))
  );
}

function renderControls() {
  const running = state.builds.some((b) => b.status === "running");
  const own = state.builds.find((b) => b.flavor === flavor) || state.builds[0];
  const active = state.builds.find((b) => b.status === "running" && b.flavor === flavor)
    || state.builds.find((b) => b.status === "running");
  const failed = !active && own && (own.status === "failed" || own.status === "stopped") ? own : null;
  const target = active || failed;
  const log = $("#buildlog");
  log.disabled = !target;
  log.dataset.build = target ? target.id : "";
  log.title = target
    ? `${active ? "живой лог сборки" : "лог упавшей сборки"} #${target.id}`
    : "нет сборки для просмотра";
  $("#stop").disabled = !running;
  $("#build").disabled = running;
  $("#stop").title = running ? "" : "нет идущей сборки";
}

function oneButton(name, running) {
  return `<button class="pbtn" data-one="${esc(name)}" ${running ? "disabled" : ""}>Собрать</button>`;
}

function updateSelectionButton() {
  const running = state.builds.some((b) => b.status === "running");
  const btn = $("#rebuild");
  if (!btn) return;
  const multi = checked.size > 1;
  btn.style.display = multi ? "" : "none";
  btn.textContent = `Собрать · ${checked.size}`;
  btn.disabled = running;
  btn.title = running ? "идёт сборка — дождитесь её окончания" : "собрать отмеченные пакеты";
  const all = $("#build");
  if (all) all.style.display = multi ? "none" : "";
}

async function loadSource(name) {
  $("#upnote").textContent = "";
  if (!name) { renderUpstream(); return; }
  $("#uptitle").textContent = "Апстрим · загружаю…";
  $("#uptop").textContent = "";
  $("#commits").innerHTML = "";
  $("#upback").style.display = "none";
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 25_000);
  try {
    const d = await api(`/api/source?flavor=${encodeURIComponent(flavor)}&package=${encodeURIComponent(name)}`, { signal: ctl.signal });
    if (d.error) { syncUpstream(name); $("#upnote").textContent = d.error; return; }
    renderSource(name, d);
  } catch (e) {
    syncUpstream(name);
    $("#upnote").textContent = e.name === "AbortError" ? "репозиторий не ответил за 25 с" : e.message;
  } finally {
    clearTimeout(timer);
  }
}

function renderSource(name, d) {
  $("#uptitle").textContent = `Апстрим · ${d.repo}${d.branch ? " · " + d.branch : ""}`;
  $("#upback").style.display = "inline-flex";
  $("#uptop").textContent = "";
  $("#commits").innerHTML = d.commits.length
    ? d.commits
        .map((c) => `<div class="commit" data-hash="${esc(c.hash)}"><span class="h">${esc(c.hash)}</span><span>${esc(c.date)} · ${esc(c.subject)}</span></div>`)
        .join("")
    : `<div class="empty">коммит ${esc(d.commit)} не найден в кэше репозитория</div>`;
  const first = $("#commits .commit");
  if (first) first.classList.add("hit");
  $("#commits").scrollTop = 0;
}

function syncUpstream(name) {
  const note = $("#upnote");
  document.querySelectorAll("#commits .commit").forEach((c) => c.classList.remove("hit"));
  if (!name || !pkgData) { if (note) note.textContent = ""; return; }
  const p = pkgData.packages.find((x) => x.name === name);
  const src = (p && p.source && p.source.commit) || "";
  const build = pkgData.build && pkgData.build.refs ? pkgData.build.refs.repo_head || "" : "";
  const list = [...document.querySelectorAll("#commits [data-hash]")];
  let node = src ? list.find((n) => n.dataset.hash.startsWith(src)) : null;
  let why = "";
  if (!node && build) {
    node = list.find((n) => n.dataset.hash.startsWith(build.slice(0, 7)));
    why = src ? `источник ${p.source.repo}@${src} — другой репозиторий; показан коммит сборки` : "показан коммит сборки";
  }
  if (node) {
    node.classList.add("hit");
    const box = $("#commits");
    const br = box.getBoundingClientRect();
    const nr = node.getBoundingClientRect();
    box.scrollTop += nr.top - br.top - (box.clientHeight - nr.height) / 2;
  }
  if (note) note.textContent = why;
}

let pkgData = null;
let query = "";
let pfilter = "all";

async function loadPackages(force = false) {
  try {
    const data = await api(`/api/packages?flavor=${encodeURIComponent(flavor)}`);
    const sig = JSON.stringify([data.feed, data.last_status, data.packages.map((p) => [p.name, p.version, p.build_state])]);
    if (!force && sig === pkgSig) return;
    pkgSig = sig;
    pkgData = data;
    $("#feedname").textContent = `· /opkg/${pkgData.feed}`;
    renderPackages();
  } catch (e) {
    $("#packages").innerHTML = `<div class="empty">${esc(e.message)}</div>`;
  }
}

function renderPackages() {
  if (!pkgData) return;
  const running = state.builds.some((b) => b.status === "running");
  const phase = pkgData.phase || "";
  const active = phase === "build" || phase === "publish";
  const pubphase = $("#pubphase");
  if (pubphase) {
    pubphase.style.display = phase === "publish" ? "" : "none";
    pubphase.innerHTML = phase === "publish" ? `<span class="spin"></span>публикация в фид…` : "";
  }
  const q = query.trim().toLowerCase();
  const rowsData = pkgData.packages.filter((p) => {
    if (q && !p.name.toLowerCase().includes(q)) return false;
    if (pfilter === "changed") return p.status === "обновится" || !!p.stale;
    if (pfilter === "new") return p.status === "новый" || p.status === "не в фиде";
    if (pfilter === "outside") return p.status === "не в сборке";
    return true;
  });

  const head = `<div class="row head pkg"><span></span><span>Пакет</span><span>Источник</span><span>Версия в фиде</span><span>Arch</span><span>Состояние</span><span></span></div>`;
  const rows = rowsData
    .map((p) => {
      let state;
      if (p.build_state === "building") {
        const bid = pkgData.build ? pkgData.build.id : 0;
        state = `<span class="st info"><span class="spin"></span>собирается<button class="mini" data-logpkg="${esc(p.dir)}" data-build="${bid}">лог</button></span>`;
      } else if (p.build_state === "pending") {
        const failed = pkgData.last_status === "failed" || pkgData.last_status === "stopped";
        state = failed ? `<span class="st mut">не собрано</span>` : `<span class="st mut">в очереди</span>`;
      } else if (p.failed) {
        const bid = pkgData.build ? pkgData.build.id : 0;
        state = `<span class="st err" title="${esc(pkgData.error || "сборка не прошла")}">ошибка сборки<button class="mini" data-buildlog="${bid}">лог</button></span>`;
      } else if (p.stale) {
        state = `<span class="st warn" title="${esc(p.stale)}">устарело</span>`;
      } else if (p.status === "ок") {
        state = pkgData.build
          ? `<span class="st ok" title="в фиде то, что собрано">собрано</span>`
          : `<span class="st mut" title="пакет есть в фиде, ферма его ещё не собирала">в фиде</span>`;
      } else if (p.status === "обновится") {
        if (phase === "publish") {
          state = `<span class="st warn" title="идёт публикация в фид"><span class="spin"></span>публикуется</span>`;
        } else if (active) {
          state = `<span class="st warn" title="сборка идёт; публикация — после её завершения"><span class="spin"></span>не опубликовано</span>`;
        } else {
          state = `<span class="st warn" title="собрано, но в фид не попало — публикации не было">не опубликовано</span>`;
        }
      } else if (p.status === "новый") {
        state = `<span class="st warn" title="есть в сборке, нет в фиде">новый</span>`;
      } else if (p.status === "не в фиде") {
        state = `<span class="st mut" title="в плане сборки, но не собрано">не в фиде</span>`;
      } else if (p.status === "не в сборке") {
        state = `<span class="st mut" title="пакет репозитория вне списка feed-packages">не в сборке</span>`;
      } else {
        state = `<span class="st mut">—</span>`;
      }
      const src = p.source && p.source.repo
        ? `<span class="br">${esc(p.source.repo)}</span><span class="mono">${esc(p.source.commit || "")}</span>`
        : `<span class="muted">—</span>`;
      const sel = chosen === p.name ? " sel" : "";
      const clickable = p.dir ? " clickable" : "";
      const box = `<span class="chk"><input type="checkbox" data-chk="${esc(p.name)}" ${checked.has(p.name) ? "checked" : ""} ${p.dir ? "" : "disabled"}></span>`;
      const one = chosen === p.name && p.dir ? oneButton(p.name, running) : "";
      return `<div class="row pkg${sel}${clickable}" data-name="${esc(p.name)}" data-dir="${esc(p.dir || "")}">${box}<span class="name">${esc(p.name)}</span><span>${src}</span><span class="mono">${esc(p.version || "—")}</span>
        <span class="mono">${esc(p.arch)}</span><span>${state}</span><span class="act">${one}</span></div>`;
    })
    .join("");

  $("#packages").innerHTML = head + (rows || `<div class="empty">Ничего не найдено.</div>`);

  const fail = $("#buildfail");
  if (fail) {
    const failed = pkgData.last_status === "failed" || pkgData.last_status === "stopped";
    fail.style.display = failed && pkgData.build ? "" : "none";
    if (failed && pkgData.build) {
      $("#buildfailtitle").textContent = pkgData.last_status === "stopped"
        ? `Сборка #${pkgData.build.id} остановлена`
        : `Сборка #${pkgData.build.id} не прошла`;
      $("#buildfailmsg").textContent = pkgData.error || "причина — в логе сборки";
    }
  }

  const staleNames = [...new Set(pkgData.packages.filter((p) => p.stale && p.dir).map((p) => p.name))];
  const staleBtn = $("#buildstale");
  if (staleBtn) {
    staleBtn.style.display = staleNames.length ? "" : "none";
    staleBtn.textContent = `Собрать изменённые · ${staleNames.length}`;
    staleBtn.disabled = running;
    staleBtn.title = staleNames.length
      ? `пересобрать: ${staleNames.slice(0, 6).join(", ")}${staleNames.length > 6 ? "…" : ""}`
      : "";
    staleBtn.onclick = () => startBuild(true, staleNames);
  }

  const cur = pkgData.current;
  if (cur && cur.last) {
    const row = $("#packages").querySelector(`[data-dir="${cur.dir}"][data-name]`);
    if (row) row.title = cur.last.slice(0, 300);
  }
  $("#packages").querySelectorAll("[data-buildlog]").forEach((b) =>
    b.addEventListener("click", (ev) => {
      ev.stopPropagation();
      openLog(b.dataset.buildlog);
    })
  );
  $("#packages").querySelectorAll("[data-logpkg]").forEach((b) =>
    b.addEventListener("click", (ev) => {
      ev.stopPropagation();
      openPkgLog(b.dataset.build, b.dataset.logpkg);
    })
  );
  $("#packages").querySelectorAll("[data-one]").forEach((b) =>
    b.addEventListener("click", (ev) => {
      ev.stopPropagation();
      startBuild(true, [b.dataset.one]);
    })
  );
  $("#packages").querySelectorAll("[data-chk]").forEach((box) =>
    box.addEventListener("change", () => {
      if (box.checked) checked.add(box.dataset.chk); else checked.delete(box.dataset.chk);
      updateSelectionButton();
    })
  );
  $("#packages").querySelectorAll("[data-name]").forEach((row) =>
    row.addEventListener("click", (ev) => {
      if (ev.target.tagName === "INPUT") return;
      if (window.getSelection && window.getSelection().toString()) return;
      const name = row.dataset.name;
      chosen = chosen === name ? null : name;
      document.querySelectorAll("#packages .row.pkg.sel").forEach((r) => r.classList.remove("sel"));
      document.querySelectorAll("#packages .act").forEach((a) => { a.innerHTML = ""; });
      if (chosen) {
        row.classList.add("sel");
        const act = row.querySelector(".act");
        if (act && row.dataset.dir) {
          act.innerHTML = oneButton(name, running);
          const b = act.querySelector("[data-one]");
          if (b) b.addEventListener("click", (e) => { e.stopPropagation(); startBuild(true, [name]); });
        }
      }
      loadSource(chosen);
      updateSelectionButton();
    })
  );
  updateSelectionButton();
  fitUpstream();
}

function fitUpstream() {
  const table = document.querySelector("#packages");
  const card = document.querySelector(".side .card");
  if (!table || !card) return;
  card.style.height = Math.round(table.getBoundingClientRect().height) + "px";
}

async function loadConfig() {
  const el = $("#cfg");
  el.textContent = "…";
  try {
    const data = await api(`/api/config?flavor=${encodeURIComponent(flavor)}&platform=${encodeURIComponent(plat)}&variant=${cfgKind}`);
    if (data.error) throw new Error(data.error);
    el.textContent = data.text;
    $("#cfgmeta").textContent = `buildbot ${data.buildbot.path} · ${data.buildbot.version}`;
    $("#download").href = `/api/feed?flavor=${encodeURIComponent(flavor)}&kind=${cfgKind}`;
  } catch (e) {
    el.textContent = e.message;
    $("#cfgmeta").textContent = "";
  }
}

function openPkgLog(buildId, pkg) {
  showLog(`Лог · ${pkg}`, () => api(`/api/log?build=${buildId}&pkg=${encodeURIComponent(pkg)}&lines=100`));
}

function openLog(id, open = true) {
  showLog(`Лог · сборка #${id}`, () => api(`/api/builds/${id}/log`), open);
}

function showLog(title, fetcher, open = true) {
  const dlg = $("#logdlg");
  $("#logtitle").textContent = title;
  if (open) dlg.showModal();
  const tick = async () => {
    try {
      const data = await fetcher();
      const el = $("#log");
      const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 20;
      el.textContent = data.lines.join("\n") || "лога нет";
      if (atBottom) el.scrollTop = el.scrollHeight;
    } catch (e) {
      $("#log").textContent = e.message;
    }
  };
  clearInterval(logTimer);
  tick();
  logTimer = setInterval(tick, 2000);
}

function toast(text, error = false) {
  const el = $("#pulled");
  el.textContent = text;
  el.style.color = error ? "var(--red)" : "";
  setTimeout(() => { el.style.color = ""; }, 6000);
}

async function pull() {
  const btn = $("#pull");
  btn.disabled = true;
  toast("обновляю git…");
  try {
    const r = await api("/api/pull", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    lastSig = null;
    await loadState();
    await loadPackages(true);
    loadConfig();
    const stale = [...new Set((pkgData && pkgData.packages || []).filter((p) => p.stale).map((p) => p.name))];
    const msg = stale.length
      ? `обновлено · ${stale.length} пакетов с новым кодом`
      : "обновлено · нового кода нет";
    toast(r.ok ? msg : (r.output.split("\n")[0] || "git не обновился"), !r.ok);
  } catch (e) {
    toast(e.message, true);
  } finally {
    btn.disabled = false;
  }
}

async function startBuild(publish, packages = []) {
  const body = { flavor, platform: plat, publish, packages };
  checked.clear();
  updateSelectionButton();
  toast(publish ? "сборка и публикация запущены…" : "сборка запущена…");
  try {
    await api("/api/build", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    lastSig = null;
    setTimeout(async () => { await loadState(); await loadPackages(true); }, 1500);
  } catch (e) {
    toast(e.message, true);
  }
}

async function stopBuild() {
  if (!confirm("Остановить идущую сборку?")) return;
  try {
    const r = await api("/api/stop", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ flavor }) });
    toast(r.ok ? `сборка #${r.build} остановлена` : `не остановилась: ${r.error}`, !r.ok);
    await loadState();
  } catch (e) {
    toast(e.message, true);
  }
}

$("#q").addEventListener("input", (e) => { query = e.target.value; renderPackages(); });
$("#pfilters").querySelectorAll("button").forEach((b) =>
  b.addEventListener("click", () => {
    pfilter = b.dataset.f;
    $("#pfilters").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    renderPackages();
  })
);
$("#pull").addEventListener("click", pull);
$("#build").addEventListener("click", () => startBuild(true));
$("#rebuild").addEventListener("click", () => startBuild(true, [...checked]));
$("#buildlog").addEventListener("click", () => {
  const id = $("#buildlog").dataset.build;
  if (id) openLog(id);
});
$("#stop").addEventListener("click", stopBuild);
$("#upback").addEventListener("click", () => { chosen = null; renderPackages(); renderUpstream(); });
$("#logclose").addEventListener("click", () => { clearInterval(logTimer); $("#logdlg").close(); });
$("#logdlg").addEventListener("close", () => clearInterval(logTimer));

$("#cfgtabs").querySelectorAll("button").forEach((b) =>
  b.addEventListener("click", () => {
    cfgKind = b.dataset.kind;
    $("#cfgtabs").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    loadConfig();
  })
);

$("#copy").addEventListener("click", async () => {
  const text = $("#cfg").textContent;
  try {
    await navigator.clipboard.writeText(text);
    toast("конфиг скопирован");
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    toast("конфиг скопирован");
  }
});

addEventListener("resize", fitUpstream);
loadState().catch((e) => { $("#repostatus").textContent = `ошибка: ${e.message}`; });
