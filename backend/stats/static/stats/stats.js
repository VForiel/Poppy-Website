// Graphiques de la page Statistiques (/gestion/statistiques/), sans bibliothèque : SVG et HTML dessinés ici à partir
// des données calculées par stats/report.py (balise #stats-data). Les choix d'affichage de chaque panneau sont
// retenus dans le navigateur (localStorage).
(() => {
  const source = document.getElementById("stats-data");
  if (!source) return;
  const data = JSON.parse(source.textContent);
  const SVG = "http://www.w3.org/2000/svg";

  const METRICS = {
    views: "Pages vues", visitors: "Visiteurs", sessions: "Sessions", time: "Temps moyen par page",
  };

  // Outils -------------------------------------------------------------------------

  const el = (tag, attrs = {}, parent) => {
    const node = tag.startsWith("svg:") ? document.createElementNS(SVG, tag.slice(4)) : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "text") node.textContent = v;
      else if (v !== null && v !== undefined) node.setAttribute(k, v);
    }
    if (parent) parent.appendChild(node);
    return node;
  };

  const duration = (s) => {
    if (s === null || s === undefined) return "–";
    s = Math.round(s);
    if (s < 60) return `${s} s`;
    if (s < 3600) return `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
    return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")} min`;
  };
  const number = (n) => (n ?? 0).toLocaleString("fr-FR");
  const format = (metric, v) => (metric === "time" || metric === "total" ? duration(v) : number(v));

  const remember = (key, value) => {
    try {
      if (value === undefined) return localStorage.getItem(`stats:${key}`);
      localStorage.setItem(`stats:${key}`, value);
    } catch (e) { /* navigation privée : pas de mémoire, tant pis */ }
    return null;
  };

  // Info-bulle commune
  const tip = el("div", { class: "g-stats-tip", role: "status", hidden: "" }, document.body);
  const showTip = (event, html) => {
    tip.replaceChildren();
    html.forEach((line, i) => el(i ? "span" : "strong", { text: line }, tip));
    tip.hidden = false;
    const x = Math.min(event.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
    const y = event.clientY - tip.offsetHeight - 12;
    tip.style.left = `${x}px`;
    tip.style.top = `${y < 8 ? event.clientY + 18 : y}px`;
  };
  const hideTip = () => { tip.hidden = true; };

  // Barre d'options d'un panneau : groupes de boutons ou listes, valeur retenue par panneau.
  const controls = (panel, name, groups, onChange) => {
    const bar = el("div", { class: "g-stats-controls" }, panel.querySelector("header"));
    const state = {};
    for (const group of groups) {
      const saved = remember(`${name}:${group.key}`);
      state[group.key] = group.options.some(([v]) => v === saved) ? saved : group.options[0][0];
      if (group.select) {
        const select = el("select", { "aria-label": group.label }, bar);
        for (const [value, label] of group.options) {
          el("option", { value, text: label, selected: value === state[group.key] ? "" : null }, select);
        }
        select.addEventListener("change", () => {
          state[group.key] = select.value;
          remember(`${name}:${group.key}`, select.value);
          onChange(state);
        });
      } else {
        const seg = el("div", { class: "g-stats-seg", role: "group", "aria-label": group.label }, bar);
        for (const [value, label] of group.options) {
          const button = el("button", { type: "button", text: label, "aria-pressed": String(value === state[group.key]) }, seg);
          button.addEventListener("click", () => {
            state[group.key] = value;
            remember(`${name}:${group.key}`, value);
            seg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
            onChange(state);
          });
        }
      }
    }
    return state;
  };

  // Graduations « rondes » de l'axe vertical
  const ticks = (max) => {
    if (max <= 0) return [0];
    const raw = max / 4;
    const power = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw);
    const out = [];
    for (let v = 0; v <= max + step * 0.001; v += step) out.push(v);
    if (out[out.length - 1] < max) out.push(out[out.length - 1] + step);
    return out;
  };

  // Graphique vertical (barres ou courbe) : rows = [{label, value}] ----------------

  const columnChart = (area, rows, metric, type = "bars") => {
    area.replaceChildren();
    if (!rows.length || rows.every((r) => !r.value)) {
      el("p", { class: "g-empty", text: "Rien à afficher sur cette période." }, area);
      return;
    }
    const width = Math.max(area.clientWidth, 280);
    const height = 220;
    const pad = { top: 10, right: 8, bottom: 26, left: metric === "time" ? 64 : 40 };
    const values = rows.map((r) => r.value ?? 0);
    const scale = ticks(Math.max(...values));
    const top = scale[scale.length - 1] || 1;
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;
    const step = plotW / rows.length;
    const y = (v) => pad.top + plotH - (v / top) * plotH;
    const svg = el("svg:svg", { class: "g-stats-svg", viewBox: `0 0 ${width} ${height}`, width, height, role: "img",
      "aria-label": `${METRICS[metric] || metric}, ${rows[0].label} à ${rows[rows.length - 1].label}` }, area);

    for (const t of scale) {
      el("svg:line", { class: "g-stats-grid", x1: pad.left, x2: width - pad.right, y1: y(t), y2: y(t) }, svg);
      el("svg:text", { class: "g-stats-tick", x: pad.left - 6, y: y(t) + 4, "text-anchor": "end", text: format(metric, t) }, svg);
    }
    // une étiquette sur l'axe horizontal toutes les ~90 px
    const every = Math.max(1, Math.ceil(90 / step));
    rows.forEach((r, i) => {
      if (i % every === 0 || rows.length <= 8) {
        el("svg:text", { class: "g-stats-tick", x: pad.left + step * (i + 0.5), y: height - 8, "text-anchor": "middle",
          text: r.short || r.label }, svg);
      }
    });

    const marks = el("svg:g", { class: "g-stats-marks" }, svg);
    if (type === "line") {
      const points = rows.map((r, i) => `${pad.left + step * (i + 0.5)},${y(r.value ?? 0)}`).join(" ");
      el("svg:polyline", { class: "g-stats-line", points }, marks);
    }
    rows.forEach((r, i) => {
      const x = pad.left + step * i;
      const v = r.value ?? 0;
      const group = el("svg:g", { class: "g-stats-mark" }, marks);
      if (type === "line") {
        if (r.value !== null && r.value !== undefined) {
          el("svg:circle", { cx: x + step / 2, cy: y(v), r: Math.min(4, Math.max(2.5, step / 4)) }, group);
        }
      } else if (v) {
        const gap = Math.min(step * 0.2, 6);
        const w = Math.min(Math.max(step - gap, 1), 56);  // une barre seule ne remplit pas tout le graphique
        const h = Math.max(plotH * (v / top), 1);
        const radius = Math.min(4, w / 2, h);
        const x0 = x + (step - w) / 2, y0 = y(v), x1 = x0 + w, y1 = y0 + h;
        // coins arrondis en haut seulement (la barre part de l'axe)
        el("svg:path", { d: `M${x0},${y1}V${y0 + radius}Q${x0},${y0} ${x0 + radius},${y0}H${x1 - radius}Q${x1},${y0} ${x1},${y0 + radius}V${y1}Z` }, group);
      }
      const hit = el("svg:rect", { class: "g-stats-hit", x, y: pad.top, width: step, height: plotH }, group);
      hit.addEventListener("mousemove", (e) => showTip(e, [r.label, `${METRICS[metric] || ""} : ${format(metric, r.value)}`]));
      hit.addEventListener("mouseleave", hideTip);
      if (r.href) {
        hit.classList.add("g-stats-link");
        hit.addEventListener("click", () => { location.href = r.href; });
      }
    });
    el("svg:line", { class: "g-stats-axis", x1: pad.left, x2: width - pad.right, y1: y(0), y2: y(0) }, svg);
  };

  const table = (area, headers, rows) => {
    area.replaceChildren();
    const wrap = el("div", { class: "g-stats-table-wrap" }, area);
    const t = el("table", { class: "g-table g-stats-table" }, wrap);
    const head = el("tr", {}, el("thead", {}, t));
    headers.forEach(([label, num]) => el("th", { class: num ? "g-num" : null, text: label }, head));
    const body = el("tbody", {}, t);
    rows.forEach((cells) => {
      const tr = el("tr", {}, body);
      cells.forEach((c, i) => el("td", { class: headers[i][1] ? "g-num" : null, text: c }, tr));
    });
  };

  const watchWidth = (area, draw) => {
    let last = area.clientWidth;
    new ResizeObserver(() => {
      if (Math.abs(area.clientWidth - last) > 20) { last = area.clientWidth; draw(); }
    }).observe(area);
  };

  // Évolution ------------------------------------------------------------------------

  const seriesPanel = document.querySelector('[data-chart="series"]');
  if (seriesPanel) {
    const area = seriesPanel.querySelector(".g-stats-chart-area");
    const draw = (s) => {
      const rows = data.series[s.grain].map((r) => ({ label: r.label, short: r.label.replace(/^(\S+\.) /, "").replace("sem. du ", ""), value: r[s.metric] }));
      if (s.view === "table") {
        table(area, [[s.grain === "day" ? "Jour" : s.grain === "week" ? "Semaine" : "Mois"], ["Pages vues", 1], ["Visiteurs", 1], ["Sessions", 1], ["Temps moyen", 1]],
          data.series[s.grain].slice().reverse().map((r) => [r.label, number(r.views), number(r.visitors), number(r.sessions), duration(r.time)]));
      } else {
        columnChart(area, rows, s.metric, s.view);
      }
    };
    const state = controls(seriesPanel, "series", [
      { key: "metric", label: "Mesure", select: true, options: Object.entries(METRICS) },
      { key: "grain", label: "Regroupement", options: [["day", "Jour"], ["week", "Semaine"], ["month", "Mois"]] },
      { key: "view", label: "Affichage", options: [["bars", "Barres"], ["line", "Courbe"], ["table", "Tableau"]] },
    ], (s) => draw(s));
    draw(state);
    watchWidth(area, () => draw(state));
  }

  // Quand ? (jour de la semaine × heure) ---------------------------------------------

  const heatPanel = document.querySelector('[data-chart="heat"]');
  if (heatPanel) {
    const area = heatPanel.querySelector(".g-stats-chart-area");
    const { days, grid } = data.heat;
    const heat = () => {
      area.replaceChildren();
      const max = Math.max(...grid.flat());
      if (!max) { el("p", { class: "g-empty", text: "Rien à afficher sur cette période." }, area); return; }
      const width = Math.max(area.clientWidth, 280);
      const left = 40, top = 4, cell = (width - left) / 24, h = Math.min(Math.max(cell * 0.8, 16), 30);
      const height = top + h * 7 + 22;
      const svg = el("svg:svg", { class: "g-stats-svg g-stats-heat", viewBox: `0 0 ${width} ${height}`, width, height,
        role: "img", "aria-label": "Pages vues par jour de la semaine et par heure" }, area);
      grid.forEach((row, d) => {
        el("svg:text", { class: "g-stats-tick", x: left - 6, y: top + h * d + h / 2 + 4, "text-anchor": "end", text: days[d] }, svg);
        row.forEach((n, hour) => {
          const rect = el("svg:rect", { x: left + cell * hour + 1, y: top + h * d + 1, width: Math.max(cell - 2, 1), height: h - 2, rx: 2,
            class: n ? "g-stats-cell" : "g-stats-cell g-stats-cell-empty", "fill-opacity": n ? (0.15 + 0.85 * n / max).toFixed(2) : null }, svg);
          rect.addEventListener("mousemove", (e) => showTip(e, [`${days[d]} ${hour} h – ${hour + 1} h`, `${number(n)} page${n > 1 ? "s" : ""} vue${n > 1 ? "s" : ""}`]));
          rect.addEventListener("mouseleave", hideTip);
        });
      });
      for (let hour = 0; hour < 24; hour += 3) {
        el("svg:text", { class: "g-stats-tick", x: left + cell * hour + cell / 2, y: height - 6, "text-anchor": "middle", text: `${hour} h` }, svg);
      }
    };
    const draw = (s) => {
      if (s.view === "heat") return heat();
      if (s.view === "hours") {
        return columnChart(area, Array.from({ length: 24 }, (_, hour) => ({
          label: `${hour} h – ${hour + 1} h`, short: `${hour} h`, value: grid.reduce((sum, row) => sum + row[hour], 0) })), "views");
      }
      return columnChart(area, days.map((d, i) => ({ label: d, value: grid[i].reduce((a, b) => a + b, 0) })), "views");
    };
    const state = controls(heatPanel, "heat", [
      { key: "view", label: "Affichage", options: [["heat", "Jour × heure"], ["hours", "Par heure"], ["days", "Par jour"]] },
    ], (s) => draw(s));
    draw(state);
    watchWidth(area, () => draw(state));
  }

  // Classements : barres horizontales ou tableau -------------------------------------

  const rankChart = (area, rows, metric) => {
    area.replaceChildren();
    const sorted = rows.filter((r) => r[metric] !== null && r[metric] !== undefined)
      .sort((a, b) => b[metric] - a[metric]).slice(0, 12);
    if (!sorted.length) { el("p", { class: "g-empty", text: "Rien à afficher." }, area); return; }
    const max = sorted[0][metric] || 1;
    const list = el("ol", { class: "g-stats-bars" }, area);
    for (const r of sorted) {
      const li = el("li", {}, list);
      const label = el(r.href ? "a" : "span", { class: "g-stats-bar-label", href: r.href || null, title: r.label, text: r.label }, li);
      if (r.detail) label.title = `${r.label} (${r.detail})`;
      const track = el("span", { class: "g-stats-bar-track" }, li);
      const fill = el("span", { class: "g-stats-bar-fill" }, track);
      fill.style.width = `${Math.max(1, (r[metric] / max) * 100)}%`;
      el("span", { class: "g-num", text: format(metric, r[metric]) }, li);
      li.addEventListener("mousemove", (e) => showTip(e, [r.label, `Pages vues : ${number(r.views)}`,
        r.sessions !== undefined ? `Sessions : ${number(r.sessions)}` : `Visiteurs : ${number(r.visitors)}`,
        r.total !== undefined ? `Temps total : ${duration(r.total)}` : `Temps moyen : ${duration(r.time)}`]));
      li.addEventListener("mouseleave", hideTip);
    }
  };

  document.querySelectorAll("[data-rank]").forEach((panel) => {
    const name = panel.dataset.rank;
    const rows = data.ranks[name] || [];
    const tableWrap = panel.querySelector(".g-stats-table-wrap");
    if (!rows.length || !tableWrap) return;
    const area = el("div", { class: "g-stats-chart-area" });
    tableWrap.before(area);
    const metrics = name === "members"
      ? [["views", "Vues"], ["sessions", "Sessions"], ["total", "Temps total"]]
      : [["views", "Vues"], ["visitors", "Visiteurs"], ["time", "Temps moyen"]];
    const draw = (s) => {
      const asTable = s.view === "table";
      tableWrap.hidden = !asTable;
      area.hidden = asTable;
      if (!asTable) rankChart(area, rows, s.metric);
    };
    const state = controls(panel, `rank-${name}`, [
      { key: "metric", label: "Mesure", options: metrics },
      { key: "view", label: "Affichage", options: [["chart", "Graphique"], ["table", "Tableau"]] },
    ], (s) => draw(s));
    draw(state);
  });

  // Sessions : durée ou nombre de pages -----------------------------------------------

  const sessionPanel = document.querySelector('[data-chart="sessions"]');
  if (sessionPanel) {
    const area = sessionPanel.querySelector(".g-stats-chart-area");
    const draw = (s) => {
      const rows = data.sessions[s.view].map((r) => ({ label: r.label, value: r.views }));
      columnChart(area, rows, "sessions");
    };
    const state = controls(sessionPanel, "sessions", [
      { key: "view", label: "Répartition", options: [["duration", "Par durée"], ["length", "Par nombre de pages"]] },
    ], (s) => draw(s));
    draw(state);
    watchWidth(area, () => draw(state));
  }
})();
