// Application Natation - logique frontend (vanilla JS, sans framework).

const state = {
  swimmers: [],
  selectedSwimmerId: null,
  chart: null,
  categories: [],
  disciplines: [],
  distances: [],
  swimmerNameById: new Map(),
  compareList: [],
  compareSelectedIds: new Set(),
  compareChart: null,
  liveCompetitions: [],
  liveSelectedCompetition: null,
  liveEvents: [],
  liveSelectedEvent: null,
  liveAutoRefreshTimer: null,
};

const LIVE_AUTO_REFRESH_MS = 8000;

const DAY_LABELS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"];

// ---------------------------------------------------------------------
// Utilitaires
// ---------------------------------------------------------------------
function $(sel) { return document.querySelector(sel); }
function $all(sel) { return Array.from(document.querySelectorAll(sel)); }

function showToast(message, type = "info") {
  const toast = $("#toast");
  toast.textContent = message;
  toast.className = "toast" + (type !== "info" ? " " + type : "");
  toast.hidden = false;
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => { toast.hidden = true; }, 4000);
}

function formatDate(isoDate) {
  if (!isoDate) return "—";
  const d = new Date(isoDate + "T00:00:00");
  if (isNaN(d.getTime())) return isoDate;
  return d.toLocaleDateString("fr-FR");
}

// Formate un temps en secondes (flottant) en "m:ss.cc" au-delà de 60 s,
// sinon "ss.cc s" - utilisé pour l'axe et les infobulles des graphiques.
function formatSecondsAsTime(totalSeconds) {
  if (totalSeconds == null || isNaN(totalSeconds)) return "";
  if (totalSeconds < 60) return `${totalSeconds.toFixed(2)} s`;
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds - minutes * 60;
  return `${minutes}:${seconds.toFixed(2).padStart(5, "0")}`;
}

// ---------------------------------------------------------------------
// Thème clair / sombre
// ---------------------------------------------------------------------
function initTheme() {
  const btn = $("#btn-theme-toggle");

  const apply = (theme) => {
    document.documentElement.setAttribute("data-theme", theme);
    try { localStorage.setItem("natation-theme", theme); } catch (e) { /* ignore */ }
    btn.textContent = theme === "dark" ? "☀️" : "🌙";
  };

  apply(document.documentElement.getAttribute("data-theme") || "light");

  btn.addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    apply(next);
  });
}

// ---------------------------------------------------------------------
// Onglets
// ---------------------------------------------------------------------
function initTabs() {
  $all(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      $all(".tab-btn").forEach((b) => b.classList.remove("active"));
      $all(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $(`#tab-${btn.dataset.tab}`).classList.add("active");
      // Pas de polling "temps réel" en arrière-plan quand on a quitté l'onglet.
      if (btn.dataset.tab !== "competition") stopLiveAutoRefresh();
    });
  });
}

// ---------------------------------------------------------------------
// Club courant / bannière
// ---------------------------------------------------------------------
async function loadCurrentClub() {
  const club = await Api.getClub();
  if (club) {
    $("#club-name-header").textContent = club.name;
    $("#club-sub").textContent = [club.departement, club.region].filter(Boolean).join(" · ") || "Club suivi";
    $("#no-club-banner").hidden = true;
    $("#current-club-box").textContent = `${club.name} (id FFN: ${club.ffn_idclub})`;
  } else {
    $("#club-name-header").textContent = "Natation";
    $("#club-sub").textContent = "Aucun club configuré";
    $("#no-club-banner").hidden = false;
    $("#current-club-box").textContent = "Aucun club configuré.";
  }
  return club;
}

// ---------------------------------------------------------------------
// Liste des nageurs
// ---------------------------------------------------------------------
async function loadSwimmers() {
  const q = $("#swimmer-search").value.trim();
  const category = $("#swimmer-category-filter").value;
  const params = {};
  if (q) params.q = q;
  if (category) params.category = category;

  state.swimmers = await Api.listSwimmers(params);
  for (const s of state.swimmers) state.swimmerNameById.set(s.id, s.full_name);
  renderSwimmerList();
}

function renderSwimmerList() {
  const container = $("#swimmer-list");
  container.innerHTML = "";

  if (state.swimmers.length === 0) {
    container.innerHTML = '<p class="muted small">Aucun nageur pour ces critères.</p>';
    return;
  }

  for (const s of state.swimmers) {
    const row = document.createElement("div");
    row.className = "swimmer-row" + (s.id === state.selectedSwimmerId ? " selected" : "");
    row.innerHTML = `
      <div>
        <div class="name">${escapeHtml(s.full_name)}</div>
        <div class="sub">${s.year_of_birth || "?"} · ${s.sexe || "?"} ${s.latest_category ? "· " + escapeHtml(s.latest_category) : ""}</div>
      </div>
      <div class="sub">${s.results_count} res.</div>
    `;
    row.addEventListener("click", () => selectSwimmer(s.id));
    container.appendChild(row);
  }
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str ?? "";
  return div.innerHTML;
}

async function loadImportedYears() {
  const years = await Api.listImportedYears();
  const box = $("#imported-years-box");
  const list = $("#imported-years-list");

  if (!years || years.length === 0) {
    box.hidden = true;
    return;
  }

  box.hidden = false;
  list.innerHTML = years.map((y) => `<span class="year-badge">${y}</span>`).join(" ");
}

async function populateCategoryFilter() {
  const select = $("#swimmer-category-filter");
  select.innerHTML = '<option value="">Toutes catégories</option>';
  for (const c of state.categories) {
    const opt = document.createElement("option");
    opt.value = c.label;
    opt.textContent = c.label;
    select.appendChild(opt);
  }
}

async function populateDisciplineDistanceFilters() {
  const disciplineSelect = $("#filter-discipline");
  disciplineSelect.innerHTML = '<option value="">Toutes disciplines</option>';
  for (const d of state.disciplines) {
    const opt = document.createElement("option");
    opt.value = d;
    opt.textContent = d;
    disciplineSelect.appendChild(opt);
  }

  const distanceSelect = $("#filter-distance");
  distanceSelect.innerHTML = '<option value="">Toutes distances</option>';
  for (const d of state.distances) {
    const opt = document.createElement("option");
    opt.value = d;
    opt.textContent = `${d} m`;
    distanceSelect.appendChild(opt);
  }
}

// ---------------------------------------------------------------------
// Détail nageur (tableau + graphique)
// ---------------------------------------------------------------------
async function selectSwimmer(id) {
  state.selectedSwimmerId = id;
  renderSwimmerList();

  const swimmer = state.swimmers.find((s) => s.id === id);
  $("#detail-empty").hidden = true;
  $("#detail-content").hidden = false;
  $("#detail-swimmer-name").textContent = swimmer ? swimmer.full_name : "—";
  $("#detail-swimmer-meta").textContent = swimmer
    ? `${swimmer.year_of_birth || "?"} · ${swimmer.sexe || "?"} · IUF ${swimmer.iuf || "—"}`
    : "";

  // Présélectionne automatiquement l'épreuve la plus courue par ce nageur,
  // pour qu'un graphique d'évolution s'affiche dès la sélection (sans quoi
  // il faut deviner qu'il faut choisir manuellement discipline + distance).
  const allResults = await Api.getSwimmerResults(id, { include_relays: true });
  const best = pickMostFrequentEvent(allResults);
  $("#filter-discipline").value = best ? best.discipline : "";
  $("#filter-distance").value = best ? String(best.distance) : "";

  await refreshSwimmerResults();
}

function pickMostFrequentEvent(results) {
  const counts = new Map();
  for (const r of results) {
    if (r.discipline == null || r.distance == null || r.time_centiseconds == null) continue;
    const key = `${r.discipline}|${r.distance}`;
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  let bestKey = null;
  let bestCount = 0;
  for (const [key, count] of counts) {
    if (count > bestCount) {
      bestCount = count;
      bestKey = key;
    }
  }
  if (!bestKey) return null;
  const [discipline, distance] = bestKey.split("|");
  return { discipline, distance: Number(distance) };
}

async function refreshSwimmerResults() {
  if (!state.selectedSwimmerId) return;

  const params = {};
  const discipline = $("#filter-discipline").value;
  const distance = $("#filter-distance").value;
  const pool = $("#filter-pool").value;
  const includeRelays = $("#filter-relays").checked;

  if (discipline) params.discipline = discipline;
  if (distance) params.distance = distance;
  if (pool) params.pool_size = pool;
  params.include_relays = includeRelays;

  const results = await Api.getSwimmerResults(state.selectedSwimmerId, params);
  renderResultsTable(results);
  renderChart(results, discipline, distance);
}

function renderResultsTable(results) {
  const tbody = $("#results-table-body");
  tbody.innerHTML = "";

  if (results.length === 0) {
    tbody.innerHTML = '<tr><td colspan="9" class="muted">Aucun résultat pour ces filtres.</td></tr>';
    return;
  }

  for (const r of results) {
    const tr = document.createElement("tr");
    tr.className = "clickable-row";
    const epreuve = `${r.distance ?? "?"} m ${r.discipline ?? ""}${r.is_relay ? " (relais)" : ""}`;
    tr.innerHTML = `
      <td>${formatDate(r.competition_date)}</td>
      <td>${escapeHtml(r.competition_name)}</td>
      <td>${escapeHtml(epreuve)}</td>
      <td>${r.pool_size ? r.pool_size + " m" : "—"}</td>
      <td><strong>${escapeHtml(r.time_display || "—")}</strong></td>
      <td>${r.rank ?? "—"}</td>
      <td>${r.points ?? "—"}</td>
      <td>${r.age_at_competition ?? "—"}</td>
      <td>${escapeHtml(r.category || "—")}</td>
    `;
    tr.addEventListener("click", () => openSplitsModal(r));
    tbody.appendChild(tr);
  }
}

// ---------------------------------------------------------------------
// Temps de passage (modal, ouverte au clic sur une performance)
// ---------------------------------------------------------------------
function openSplitsModal(result) {
  const epreuve = `${result.distance ?? "?"} m ${result.discipline ?? ""}${result.is_relay ? " (relais)" : ""}`;
  $("#splits-title").textContent = `Temps de passage — ${epreuve}`;

  const subtitleParts = [formatDate(result.competition_date), result.competition_name];
  if (result.is_relay && result.relay_position) {
    subtitleParts.push(`${result.relay_position}${result.relay_position === 1 ? "er" : "e"} relayeur`);
  }
  $("#splits-subtitle").textContent = subtitleParts.filter(Boolean).join(" · ");

  const body = $("#splits-body");
  body.innerHTML = "";

  const infoP = document.createElement("p");
  infoP.innerHTML = `Temps ${result.is_relay ? "individuel (portion nagée)" : "final"}: <strong>${escapeHtml(result.time_display || "—")}</strong>`;
  body.appendChild(infoP);

  if (!result.split_times || result.split_times.length === 0) {
    const p = document.createElement("p");
    p.className = "muted small";
    p.textContent = "Pas de temps de passage disponible pour cette performance (épreuve trop courte pour comporter des repères intermédiaires, ou donnée non fournie par la FFN).";
    body.appendChild(p);
  } else {
    const legCheckpoint = result.is_relay && result.relay_position && result.distance
      ? result.relay_position * result.distance
      : null;

    const table = document.createElement("table");
    table.className = "results-table";
    table.innerHTML = "<thead><tr><th>Distance</th><th>Temps cumulé</th><th>Split</th><th>Portion</th></tr></thead><tbody></tbody>";
    const tbody = table.querySelector("tbody");

    for (const p of result.split_times) {
      const tr = document.createElement("tr");
      if (legCheckpoint && p.distance === legCheckpoint) tr.className = "split-row-own";
      tr.innerHTML = `
        <td>${p.distance} m</td>
        <td>${escapeHtml(p.cumulative_display || "—")}</td>
        <td>${escapeHtml(p.split_display || "—")}</td>
        <td>${escapeHtml(p.leg_display || "—")}</td>
      `;
      tbody.appendChild(tr);
    }
    body.appendChild(table);
  }

  $("#modal-splits").hidden = false;
}

function renderChart(results, discipline, distance) {
  const canvas = $("#performance-chart");
  const hint = $("#chart-hint");

  const timed = results
    .filter((r) => r.time_centiseconds != null && r.competition_date)
    .sort((a, b) => (a.competition_date < b.competition_date ? -1 : 1));

  if (state.chart) {
    state.chart.destroy();
    state.chart = null;
  }

  if (!discipline || !distance) {
    hint.textContent = "Sélectionnez une discipline et une distance précises pour afficher le graphique d'évolution.";
    return;
  }

  if (timed.length === 0) {
    hint.textContent = "Pas de temps chronométré exploitable pour ces filtres.";
    return;
  }

  hint.textContent = "Axe inversé: plus la courbe monte, meilleure est la performance (temps plus rapide).";

  state.chart = new Chart(canvas.getContext("2d"), {
    type: "line",
    data: {
      labels: timed.map((r) => formatDate(r.competition_date)),
      datasets: [
        {
          label: `${distance} m ${discipline}`,
          data: timed.map((r) => r.time_centiseconds / 100),
          borderColor: "#0b5ea8",
          backgroundColor: "rgba(11,94,168,0.12)",
          fill: true,
          tension: 0.25,
          pointRadius: 4,
        },
      ],
    },
    options: {
      responsive: true,
      scales: {
        y: {
          reverse: true,
          title: { display: true, text: "Temps" },
          ticks: { callback: (v) => formatSecondsAsTime(v) },
        },
      },
      plugins: {
        tooltip: {
          callbacks: {
            label: (ctx) => formatSecondsAsTime(ctx.parsed.y),
          },
        },
      },
    },
  });
}

// ---------------------------------------------------------------------
// Comparaison de plusieurs nageurs
// ---------------------------------------------------------------------
async function loadCompareSwimmers() {
  const q = $("#compare-search").value.trim();
  const params = {};
  if (q) params.q = q;

  state.compareList = await Api.listSwimmers(params);
  for (const s of state.compareList) state.swimmerNameById.set(s.id, s.full_name);
  renderCompareSwimmerList();
}

function renderCompareSwimmerList() {
  const container = $("#compare-swimmer-list");
  container.innerHTML = "";

  if (state.compareList.length === 0) {
    container.innerHTML = '<p class="muted small">Aucun nageur pour ces critères.</p>';
    return;
  }

  for (const s of state.compareList) {
    const row = document.createElement("label");
    row.className = "swimmer-row compare-row";
    row.innerHTML = `
      <input type="checkbox" class="compare-checkbox" ${state.compareSelectedIds.has(s.id) ? "checked" : ""} />
      <div style="flex:1">
        <div class="name">${escapeHtml(s.full_name)}</div>
        <div class="sub">${s.year_of_birth || "?"} · ${s.sexe || "?"} ${s.latest_category ? "· " + escapeHtml(s.latest_category) : ""}</div>
      </div>
    `;
    row.querySelector(".compare-checkbox").addEventListener("change", (e) => {
      if (e.target.checked) state.compareSelectedIds.add(s.id);
      else state.compareSelectedIds.delete(s.id);
      refreshCompareChart();
    });
    container.appendChild(row);
  }
}

function populateCompareFilters() {
  const disciplineSelect = $("#compare-filter-discipline");
  disciplineSelect.innerHTML = '<option value="">Choisir une discipline</option>';
  for (const d of state.disciplines) {
    const opt = document.createElement("option");
    opt.value = d;
    opt.textContent = d;
    disciplineSelect.appendChild(opt);
  }

  const distanceSelect = $("#compare-filter-distance");
  distanceSelect.innerHTML = '<option value="">Choisir une distance</option>';
  for (const d of state.distances) {
    const opt = document.createElement("option");
    opt.value = d;
    opt.textContent = `${d} m`;
    distanceSelect.appendChild(opt);
  }
}

function colorForIndex(i) {
  const hue = (i * 137.508) % 360; // angle d'or: couleurs distinctes même pour un nombre illimité de séries
  return `hsl(${hue}, 65%, 45%)`;
}

async function refreshCompareChart() {
  const canvas = $("#compare-chart");
  const hint = $("#compare-chart-hint");

  if (state.compareChart) {
    state.compareChart.destroy();
    state.compareChart = null;
  }

  const ids = Array.from(state.compareSelectedIds);
  if (ids.length === 0) {
    hint.textContent = "Sélectionnez au moins un nageur dans la liste à gauche.";
    return;
  }

  const discipline = $("#compare-filter-discipline").value;
  const distance = $("#compare-filter-distance").value;
  if (!discipline || !distance) {
    hint.textContent = "Sélectionnez une discipline et une distance précises pour comparer.";
    return;
  }

  const params = { discipline, distance, include_relays: $("#compare-filter-relays").checked };
  const pool = $("#compare-filter-pool").value;
  if (pool) params.pool_size = pool;

  const allResults = await Promise.all(ids.map((id) => Api.getSwimmerResults(id, params)));

  const datasets = [];
  ids.forEach((id, i) => {
    const timed = allResults[i]
      .filter((r) => r.time_centiseconds != null && r.competition_date)
      .sort((a, b) => (a.competition_date < b.competition_date ? -1 : 1));
    if (timed.length === 0) return;

    const color = colorForIndex(i);
    datasets.push({
      label: state.swimmerNameById.get(id) || `Nageur #${id}`,
      data: timed.map((r) => ({ x: new Date(r.competition_date + "T00:00:00").getTime(), y: r.time_centiseconds / 100 })),
      borderColor: color,
      backgroundColor: color,
      fill: false,
      tension: 0.25,
      pointRadius: 4,
    });
  });

  if (datasets.length === 0) {
    hint.textContent = "Pas de temps chronométré exploitable pour ces filtres.";
    return;
  }

  hint.textContent = "Axe inversé: plus la courbe monte, meilleure est la performance (temps plus rapide).";

  state.compareChart = new Chart(canvas.getContext("2d"), {
    type: "line",
    data: { datasets },
    options: {
      responsive: true,
      parsing: false,
      scales: {
        x: {
          type: "linear",
          ticks: { callback: (v) => new Date(v).toLocaleDateString("fr-FR") },
        },
        y: {
          reverse: true,
          title: { display: true, text: "Temps" },
          ticks: { callback: (v) => formatSecondsAsTime(v) },
        },
      },
      plugins: {
        legend: { display: true },
        tooltip: {
          callbacks: {
            label: (ctx) => `${ctx.dataset.label}: ${formatSecondsAsTime(ctx.parsed.y)} (${new Date(ctx.parsed.x).toLocaleDateString("fr-FR")})`,
          },
        },
      },
    },
  });
}

// ---------------------------------------------------------------------
// Compétition (lives FFN - liveffn.com): liste, épreuves, résultats temps
// réel comparés à l'historique déjà importé pour les nageurs reconnus.
// ---------------------------------------------------------------------
function liveStatusBadge(comp) {
  if (comp.finished) return { label: "Terminé", cls: "badge-finished" };

  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const start = comp.date_start ? new Date(comp.date_start + "T00:00:00") : null;
  const end = comp.date_end ? new Date(comp.date_end + "T00:00:00") : start;

  if (start && today < start) return { label: "À venir", cls: "badge-upcoming" };
  if (end && today > end) return { label: "Terminé", cls: "badge-finished" };
  return { label: "EN DIRECT", cls: "badge-live" };
}

function formatLiveDateRange(comp) {
  if (!comp.date_start) return "";
  if (!comp.date_end || comp.date_end === comp.date_start) return formatDate(comp.date_start);
  return `${formatDate(comp.date_start)} → ${formatDate(comp.date_end)}`;
}

async function loadLiveCompetitions() {
  const showFinished = $("#live-show-finished").checked;
  const container = $("#live-competition-list");
  container.innerHTML = '<p class="muted small">Chargement des lives…</p>';
  try {
    state.liveCompetitions = await Api.listLiveCompetitions(showFinished);
  } catch (e) {
    container.innerHTML = `<p class="muted small">Erreur de chargement: ${escapeHtml(e.message)}</p>`;
    return;
  }
  renderLiveCompetitionList();
}

function renderLiveCompetitionList() {
  const container = $("#live-competition-list");
  const q = $("#live-search").value.trim().toLowerCase();
  const level = $("#live-level-filter").value;

  let items = state.liveCompetitions;
  if (q) {
    items = items.filter(
      (c) => c.name.toLowerCase().includes(q) || (c.city || "").toLowerCase().includes(q)
    );
  }
  if (level) items = items.filter((c) => c.level === level);

  container.innerHTML = "";
  if (items.length === 0) {
    container.innerHTML = '<p class="muted small">Aucun live pour ces critères.</p>';
    return;
  }

  for (const c of items) {
    const status = liveStatusBadge(c);
    const row = document.createElement("div");
    row.className =
      "swimmer-row" + (state.liveSelectedCompetition && state.liveSelectedCompetition.id === c.id ? " selected" : "");
    row.innerHTML = `
      <div>
        <div class="name">${escapeHtml(c.name)}</div>
        <div class="sub">${escapeHtml(c.city || "?")} · ${c.pool_size ? c.pool_size + " m" : "?"} · ${escapeHtml(formatLiveDateRange(c))}</div>
      </div>
      <span class="badge ${status.cls}">${status.label}</span>
    `;
    row.addEventListener("click", () => selectLiveCompetition(c));
    container.appendChild(row);
  }
}

async function selectLiveCompetition(comp) {
  stopLiveAutoRefresh();
  state.liveSelectedCompetition = comp;
  state.liveSelectedEvent = null;
  renderLiveCompetitionList();

  $("#live-empty").hidden = true;
  $("#live-content").hidden = false;
  $("#live-comp-title").textContent = comp.name;
  $("#live-comp-meta").textContent =
    [comp.city, formatLiveDateRange(comp), comp.pool_size ? comp.pool_size + " m" : null].filter(Boolean).join(" · ");
  $("#live-refresh-indicator").hidden = true;

  $("#live-results-view").hidden = true;
  $("#live-club-results-view").hidden = true;
  $("#live-events-view").hidden = false;
  $("#btn-live-back-to-events").hidden = true;
  $("#live-events-groups").innerHTML = '<p class="muted small">Chargement des épreuves…</p>';

  try {
    const data = await Api.getLiveEvents(comp.id);
    state.liveEvents = data.events || [];
    renderLiveEventGroups();
  } catch (e) {
    $("#live-events-groups").innerHTML = `<p class="muted small">Erreur: ${escapeHtml(e.message)}</p>`;
  }
}

function renderLiveEventGroups() {
  const container = $("#live-events-groups");
  container.innerHTML = "";

  if (state.liveEvents.length === 0) {
    container.innerHTML = '<p class="muted small">Aucune épreuve trouvée pour ce live.</p>';
    return;
  }

  const groups = new Map();
  for (const ev of state.liveEvents) {
    if (!groups.has(ev.group)) groups.set(ev.group, []);
    groups.get(ev.group).push(ev);
  }

  for (const [group, events] of groups) {
    const block = document.createElement("div");
    block.className = "live-event-group";
    block.innerHTML = `<h3 class="live-event-group-title">${escapeHtml(group)}</h3>`;

    const grid = document.createElement("div");
    grid.className = "live-event-grid";
    for (const ev of events) {
      const btn = document.createElement("button");
      btn.className = "btn btn-small btn-ghost live-event-btn";
      btn.textContent = ev.label;
      btn.addEventListener("click", () => selectLiveEvent(ev));
      grid.appendChild(btn);
    }
    block.appendChild(grid);
    container.appendChild(block);
  }
}

function selectLiveEvent(ev) {
  stopLiveAutoRefresh();
  state.liveSelectedEvent = ev;

  $("#live-events-view").hidden = true;
  $("#live-results-view").hidden = false;
  $("#btn-live-back-to-events").hidden = false;
  $("#live-event-title").textContent = ev.label;
  $("#live-heats").innerHTML = '<p class="muted small">Chargement…</p>';

  refreshLiveResults();
  startLiveAutoRefresh();
}

function backToLiveEvents() {
  stopLiveAutoRefresh();
  state.liveSelectedEvent = null;
  $("#live-results-view").hidden = true;
  $("#live-club-results-view").hidden = true;
  $("#live-events-view").hidden = false;
  $("#btn-live-back-to-events").hidden = true;
}

async function showLiveClubResults() {
  if (!state.liveSelectedCompetition) return;
  stopLiveAutoRefresh();
  state.liveSelectedEvent = null;

  $("#live-events-view").hidden = true;
  $("#live-results-view").hidden = true;
  $("#live-club-results-view").hidden = false;
  $("#btn-live-back-to-events").hidden = false;

  await loadLiveClubResults();
}

async function loadLiveClubResults() {
  const status = $("#live-club-results-status");
  const table = $("#live-club-results-table");
  status.textContent = "Analyse de toutes les épreuves du meeting (une requête par épreuve, ça peut prendre un moment)…";
  table.innerHTML = "";

  try {
    const data = await Api.getLiveClubResults(state.liveSelectedCompetition.id);
    status.textContent = `${data.events_checked}/${data.events_total} épreuve(s) analysée(s) · ${data.rows.length} résultat(s) de nageurs du club.`;
    renderLiveClubResultsTable(data.rows);
  } catch (e) {
    status.textContent = `Erreur: ${escapeHtml(e.message)}`;
  }
}

function renderLiveClubResultsTable(rows) {
  const container = $("#live-club-results-table");
  if (!rows || rows.length === 0) {
    container.innerHTML = '<p class="muted small">Aucun nageur du club trouvé sur ce meeting pour l\'instant.</p>';
    return;
  }

  const table = document.createElement("table");
  table.className = "results-table";
  table.innerHTML = `
    <thead>
      <tr>
        <th>Épreuve</th><th>Série</th><th>Nageur</th><th>Temps</th><th>Comparaison club</th>
      </tr>
    </thead>
    <tbody></tbody>
  `;
  const tbody = table.querySelector("tbody");

  for (const row of rows) {
    const tr = document.createElement("tr");
    if (row.comparison) tr.className = "live-row-club";
    tr.innerHTML = `
      <td>${escapeHtml(row.event_label || "—")}</td>
      <td>${escapeHtml(row.heat_label || "—")}</td>
      <td>${escapeHtml(row.swimmer_name || "—")}</td>
      <td><strong>${escapeHtml(row.time_display || "—")}</strong></td>
      <td>${renderLiveComparisonCell(row.comparison)}</td>
    `;
    tbody.appendChild(tr);
  }

  container.innerHTML = "";
  container.appendChild(table);
}

async function refreshLiveResults() {
  if (!state.liveSelectedCompetition || !state.liveSelectedEvent) return;
  try {
    const data = await Api.getLiveEventResults(state.liveSelectedCompetition.id, state.liveSelectedEvent.epreuve_id);
    renderLiveHeats(data);
    const indicator = $("#live-refresh-indicator");
    indicator.hidden = false;
    indicator.textContent = `Mis à jour à ${new Date().toLocaleTimeString("fr-FR")}`;
  } catch (e) {
    $("#live-heats").innerHTML = `<p class="muted small">Erreur: ${escapeHtml(e.message)}</p>`;
  }
}

function renderLiveHeats(data) {
  const container = $("#live-heats");
  container.innerHTML = "";

  if (!data.heats || data.heats.length === 0) {
    container.innerHTML = '<p class="muted small">Pas encore de résultat disponible pour cette épreuve.</p>';
    return;
  }

  for (const heat of data.heats) {
    const block = document.createElement("div");
    block.className = "live-heat-block";

    const title = document.createElement("h4");
    title.className = "live-heat-title";
    title.textContent = heat.full_label + (heat.date_text ? ` (${heat.date_text})` : "");
    block.appendChild(title);

    const table = document.createElement("table");
    table.className = "results-table";
    table.innerHTML = `
      <thead>
        <tr>
          <th>Rang</th><th>Nageur</th><th>Année</th><th>Club</th>
          <th>Temps</th><th>Points</th><th>Qualif.</th><th>Comparaison perso</th>
        </tr>
      </thead>
      <tbody></tbody>
    `;
    const tbody = table.querySelector("tbody");

    if (heat.rows.length === 0) {
      tbody.innerHTML = '<tr><td colspan="8" class="muted">Aucun résultat pour l\'instant.</td></tr>';
    }

    for (const row of heat.rows) {
      const tr = document.createElement("tr");
      if (row.comparison) tr.className = "live-row-club";
      tr.innerHTML = `
        <td>${escapeHtml(row.rank || "—")}</td>
        <td>${escapeHtml(row.swimmer_name || "—")}</td>
        <td>${row.year_of_birth ?? "—"}</td>
        <td>${escapeHtml(row.club_name || "—")}</td>
        <td><strong>${escapeHtml(row.time_display || "—")}</strong></td>
        <td>${row.points ?? "—"}</td>
        <td>${escapeHtml(row.qualification || "—")}</td>
        <td>${renderLiveComparisonCell(row.comparison)}</td>
      `;
      tbody.appendChild(tr);
    }

    block.appendChild(table);
    container.appendChild(block);
  }
}

function renderLiveComparisonCell(comparison) {
  if (!comparison) return "";

  if (comparison.previous_best_time_centiseconds == null) {
    return `<span class="delta-better">Première référence pour ${escapeHtml(comparison.swimmer_full_name)}</span>`;
  }

  const deltaStr = formatDeltaCentiseconds(comparison.delta_centiseconds);
  const deltaCls = comparison.is_new_best ? "delta-better" : "delta-worse";
  const bestDate = comparison.previous_best_date ? ` (${formatDate(comparison.previous_best_date)})` : "";

  return `
    <span class="${deltaCls}">${escapeHtml(deltaStr)}</span>
    <div class="muted small">réf. perso : ${escapeHtml(comparison.previous_best_time_display || "—")}${bestDate}</div>
    ${comparison.is_new_best ? '<div class="small" style="color:var(--success);font-weight:600;">🏅 Nouveau record personnel</div>' : ""}
  `;
}

function formatDeltaCentiseconds(delta) {
  if (delta == null) return "—";
  const sign = delta > 0 ? "+" : delta < 0 ? "−" : "±";
  const abs = Math.abs(delta);
  const minutes = Math.floor(abs / 6000);
  const remainder = abs % 6000;
  const seconds = Math.floor(remainder / 100);
  const centis = remainder % 100;
  const secPart = `${seconds}.${String(centis).padStart(2, "0")}`;
  return minutes > 0 ? `${sign}${minutes}:${secPart.padStart(5, "0")}` : `${sign}${secPart}`;
}

function startLiveAutoRefresh() {
  stopLiveAutoRefresh();
  state.liveAutoRefreshTimer = setInterval(() => {
    if (!$("#live-auto-refresh").checked) return;
    if (!$("#tab-competition").classList.contains("active")) return;
    refreshLiveResults();
  }, LIVE_AUTO_REFRESH_MS);
}

function stopLiveAutoRefresh() {
  if (state.liveAutoRefreshTimer) {
    clearInterval(state.liveAutoRefreshTimer);
    state.liveAutoRefreshTimer = null;
  }
}

// ---------------------------------------------------------------------
// Réglages: club
// ---------------------------------------------------------------------
async function doClubSearch() {
  const q = $("#club-search-input").value.trim();
  if (q.length < 3) {
    $("#club-search-results").innerHTML = "";
    return;
  }
  const results = await Api.searchFfnClubs(q);
  const container = $("#club-search-results");
  container.innerHTML = "";

  if (results.length === 0) {
    container.innerHTML = '<p class="muted small">Aucun résultat pour cette recherche.</p>';
    return;
  }

  for (const c of results) {
    const row = document.createElement("div");
    row.className = "search-result-row";
    row.innerHTML = `<span>${escapeHtml(c.name)}</span><span class="muted small">${escapeHtml(c.departement || "")}</span>`;
    row.addEventListener("click", async () => {
      await Api.setClub({ ffn_idclub: c.ffn_idclub, name: c.name, departement: c.departement, region: c.region });
      showToast(`Club "${c.name}" configuré.`, "success");
      await loadCurrentClub();
      container.innerHTML = "";
      $("#club-search-input").value = "";
    });
    container.appendChild(row);
  }
}

// ---------------------------------------------------------------------
// Réglages: planification
// ---------------------------------------------------------------------
async function loadSettingsForm() {
  const settings = await Api.getSettings();
  $("#setting-day").value = settings.schedule_day_of_week;
  $("#setting-hour").value = settings.schedule_hour;
  $("#setting-minute").value = settings.schedule_minute;
  $("#setting-timezone").value = settings.timezone;
  $("#setting-enabled").checked = settings.schedule_enabled;
  $("#setting-years").value = (settings.tracked_years || []).join(", ");

  const box = $("#last-run-box");
  if (settings.last_run_at) {
    box.textContent = `Dernier import: ${new Date(settings.last_run_at).toLocaleString("fr-FR")} — ${settings.last_run_status} — ${settings.last_run_summary || ""}`;
  } else {
    box.textContent = "Aucun import exécuté pour l'instant.";
  }
}

async function saveSettings() {
  const years = $("#setting-years").value
    .split(",")
    .map((s) => parseInt(s.trim(), 10))
    .filter((n) => !isNaN(n));

  const payload = {
    schedule_enabled: $("#setting-enabled").checked,
    schedule_day_of_week: parseInt($("#setting-day").value, 10),
    schedule_hour: parseInt($("#setting-hour").value, 10),
    schedule_minute: parseInt($("#setting-minute").value, 10),
    timezone: $("#setting-timezone").value.trim() || "Europe/Paris",
    tracked_years: years,
  };

  await Api.updateSettings(payload);
  showToast("Réglages enregistrés.", "success");
  await loadSettingsForm();
}

// ---------------------------------------------------------------------
// Réglages: catégories d'âge
// ---------------------------------------------------------------------
async function loadCategoryTable() {
  state.categories = await Api.listCategories();
  const tbody = $("#category-table-body");
  tbody.innerHTML = "";
  for (const c of state.categories) {
    addCategoryRow(c);
  }
  await populateCategoryFilter();
}

function addCategoryRow(cat = { label: "", min_age: 0, max_age: 0, sort_order: 0 }) {
  const tbody = $("#category-table-body");
  const tr = document.createElement("tr");
  tr.className = "cat-row";
  tr.innerHTML = `
    <td><input type="text" class="cat-label" value="${escapeHtml(cat.label)}" /></td>
    <td><input type="number" class="cat-min" value="${cat.min_age}" style="width:70px" /></td>
    <td><input type="number" class="cat-max" value="${cat.max_age}" style="width:70px" /></td>
    <td><input type="number" class="cat-order" value="${cat.sort_order}" style="width:60px" /></td>
    <td><button class="btn btn-small btn-ghost btn-remove-cat">✕</button></td>
  `;
  tr.querySelector(".btn-remove-cat").addEventListener("click", () => tr.remove());
  tbody.appendChild(tr);
}

async function saveCategoryTable() {
  const rows = $all("#category-table-body tr");
  const payload = rows.map((tr) => ({
    label: tr.querySelector(".cat-label").value.trim(),
    min_age: parseInt(tr.querySelector(".cat-min").value, 10) || 0,
    max_age: parseInt(tr.querySelector(".cat-max").value, 10) || 0,
    sort_order: parseInt(tr.querySelector(".cat-order").value, 10) || 0,
  })).filter((r) => r.label);

  state.categories = await Api.saveCategoryRules(payload);
  showToast("Catégories enregistrées.", "success");
  await populateCategoryFilter();
}

// ---------------------------------------------------------------------
// Sauvegarde / restauration
// ---------------------------------------------------------------------
function formatBytes(bytes) {
  if (!bytes) return "0 o";
  const units = ["o", "Ko", "Mo", "Go"];
  let value = bytes;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  return `${value.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

async function loadBackupInfo() {
  const info = await Api.backupInfo();
  const box = $("#backup-info-box");
  const lastModified = info.db_last_modified ? new Date(info.db_last_modified).toLocaleString("fr-FR") : "—";
  box.textContent =
    `${info.swimmers_count} nageur(s) · ${info.competitions_count} compétition(s) · ` +
    `${info.results_count} résultat(s) — taille: ${formatBytes(info.db_size_bytes)} — dernière modification: ${lastModified}`;
}

function downloadBackup() {
  const a = document.createElement("a");
  a.href = Api.backupExportUrl();
  a.download = "";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

async function importBackup() {
  const input = $("#backup-import-file");
  const file = input.files[0];
  if (!file) {
    showToast("Choisissez d'abord un fichier de sauvegarde.", "error");
    return;
  }

  const confirmed = window.confirm(
    "Cette opération va REMPLACER TOUTES les données actuelles par le contenu de ce fichier. Continuer ?"
  );
  if (!confirmed) return;

  const statusEl = $("#backup-status");
  statusEl.textContent = "Restauration en cours…";

  try {
    const result = await Api.backupImport(file);
    statusEl.textContent = "";
    showToast(
      `Sauvegarde restaurée: ${result.swimmers_count} nageur(s), ${result.competitions_count} compétition(s), ${result.results_count} résultat(s).`,
      "success"
    );
    input.value = "";
    await Promise.all([
      loadCurrentClub(),
      loadCategoryTable(),
      refreshMetaFilters(),
      loadSwimmers(),
      loadImportedYears(),
      loadSettingsForm(),
      loadImportHistory(),
      loadBackupInfo(),
    ]);
    state.selectedSwimmerId = null;
    $("#detail-content").hidden = true;
    $("#detail-empty").hidden = false;
  } catch (e) {
    statusEl.textContent = "";
    showToast("Échec de la restauration: " + e.message, "error");
  }
}

// ---------------------------------------------------------------------
// Historique des imports
// ---------------------------------------------------------------------
async function loadImportHistory() {
  const runs = await Api.importRuns(20);
  const tbody = $("#import-history-body");
  tbody.innerHTML = "";
  if (runs.length === 0) {
    tbody.innerHTML = '<tr><td colspan="7" class="muted">Aucun import exécuté.</td></tr>';
    return;
  }
  for (const r of runs) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${new Date(r.started_at).toLocaleString("fr-FR")}</td>
      <td>${r.trigger_type}</td>
      <td>${r.season_year ?? "—"}</td>
      <td>${r.status}</td>
      <td>${r.new_competitions}</td>
      <td>${r.new_results}</td>
      <td>${r.duplicates_skipped ?? 0}</td>
    `;
    tbody.appendChild(tr);
  }
}

// ---------------------------------------------------------------------
// Import ciblé (modal + polling)
// ---------------------------------------------------------------------
function openTargetedModal() {
  $("#targeted-year-input").value = new Date().getFullYear();
  $("#modal-targeted-import").hidden = false;
}

async function runTargetedImport() {
  const year = parseInt($("#targeted-year-input").value, 10);
  if (!year) return;

  try {
    await Api.triggerTargetedImport(year);
    $("#modal-targeted-import").hidden = true;
    showToast(`Import de l'année ${year} démarré…`, "info");
    pollImportStatus();
  } catch (e) {
    showToast(e.message, "error");
  }
}

// ---------------------------------------------------------------------
// Import d'un nageur par IUF (modal + déclenchement - réutilise le même
// polling que l'import ciblé, le rafraîchissement à la fin est identique)
// ---------------------------------------------------------------------
function openSwimmerImportModal() {
  $("#swimmer-import-iuf-input").value = "";
  $("#modal-swimmer-import").hidden = false;
}

async function runSwimmerImport() {
  const iuf = $("#swimmer-import-iuf-input").value.trim();
  if (!iuf) return;

  try {
    const result = await Api.triggerSwimmerImport(iuf);
    $("#modal-swimmer-import").hidden = true;
    showToast(
      `Import démarré pour ${result.swimmer_name} (${result.performances_found} performance(s) trouvée(s))…`,
      "info"
    );
    pollImportStatus();
  } catch (e) {
    showToast(e.message, "error");
  }
}

async function pollImportStatus() {
  const status = await Api.importStatus();
  if (status.running) {
    setTimeout(pollImportStatus, 3000);
  } else {
    const run = status.last_run;
    if (run && run.status === "error") {
      showToast(`Import terminé avec erreur : ${run.error_message || "erreur inconnue"}`, "error");
    } else {
      showToast("Import terminé.", "success");
    }
    await Promise.all([loadSwimmers(), loadImportedYears(), loadImportHistory(), loadSettingsForm(), refreshMetaFilters()]);
  }
}

async function refreshMetaFilters() {
  state.disciplines = await Api.listDisciplines();
  state.distances = await Api.listDistances();
  await populateDisciplineDistanceFilters();
  populateCompareFilters();
}

// ---------------------------------------------------------------------
// Initialisation
// ---------------------------------------------------------------------
async function init() {
  initTabs();
  initTheme();

  $("#swimmer-search").addEventListener("input", debounce(loadSwimmers, 300));
  $("#swimmer-category-filter").addEventListener("change", loadSwimmers);

  $("#filter-discipline").addEventListener("change", refreshSwimmerResults);
  $("#filter-distance").addEventListener("change", refreshSwimmerResults);
  $("#filter-pool").addEventListener("change", refreshSwimmerResults);
  $("#filter-relays").addEventListener("change", refreshSwimmerResults);

  $("#compare-search").addEventListener("input", debounce(loadCompareSwimmers, 300));
  $("#compare-filter-discipline").addEventListener("change", refreshCompareChart);
  $("#compare-filter-distance").addEventListener("change", refreshCompareChart);
  $("#compare-filter-pool").addEventListener("change", refreshCompareChart);
  $("#compare-filter-relays").addEventListener("change", refreshCompareChart);

  $("#club-search-input").addEventListener("input", debounce(doClubSearch, 300));

  $("#live-search").addEventListener("input", debounce(renderLiveCompetitionList, 200));
  $("#live-level-filter").addEventListener("change", renderLiveCompetitionList);
  $("#live-show-finished").addEventListener("change", loadLiveCompetitions);
  $("#btn-refresh-live-list").addEventListener("click", loadLiveCompetitions);
  $("#btn-live-back-to-events").addEventListener("click", backToLiveEvents);
  $("#btn-live-refresh-now").addEventListener("click", refreshLiveResults);
  $("#btn-live-club-results").addEventListener("click", showLiveClubResults);
  $("#btn-live-club-results-refresh").addEventListener("click", loadLiveClubResults);

  $("#btn-save-settings").addEventListener("click", async () => {
    try { await saveSettings(); } catch (e) { showToast(e.message, "error"); }
  });

  $("#btn-add-category").addEventListener("click", () => addCategoryRow());
  $("#btn-save-categories").addEventListener("click", async () => {
    try { await saveCategoryTable(); } catch (e) { showToast(e.message, "error"); }
  });

  $("#btn-targeted-import").addEventListener("click", openTargetedModal);
  $("#btn-cancel-targeted").addEventListener("click", () => { $("#modal-targeted-import").hidden = true; });
  $("#btn-run-targeted").addEventListener("click", runTargetedImport);

  $("#btn-swimmer-import").addEventListener("click", openSwimmerImportModal);
  $("#btn-cancel-swimmer-import").addEventListener("click", () => { $("#modal-swimmer-import").hidden = true; });
  $("#btn-run-swimmer-import").addEventListener("click", () => {
    runSwimmerImport().catch((e) => showToast(e.message, "error"));
  });

  $("#btn-close-splits").addEventListener("click", () => { $("#modal-splits").hidden = true; });

  $("#btn-backup-export").addEventListener("click", downloadBackup);
  $("#btn-backup-import").addEventListener("click", () => {
    importBackup().catch((e) => showToast(e.message, "error"));
  });

  await loadCurrentClub();
  await loadCategoryTable();
  await refreshMetaFilters();
  await loadSwimmers();
  await loadImportedYears();
  await loadCompareSwimmers();
  await loadSettingsForm();
  await loadImportHistory();
  await loadBackupInfo();
  await loadLiveCompetitions();

  const importState = await Api.importStatus();
  if (importState.running) pollImportStatus();
}

function debounce(fn, delay) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delay);
  };
}

document.addEventListener("DOMContentLoaded", () => {
  init().catch((e) => showToast(e.message, "error"));
});
