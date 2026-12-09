/* HARD Parks Equity Explorer v2 — static Leaflet app. Data: data/*.js (built by scripts/06_dashboard_data.py) */
(() => {
  "use strict";

  // ---------------------------------------------------------------- indicators
  // need: "high" = higher value means more need (darker); "low" = lower value means more need
  const I = (key, label, group, fmt, need, src = "shed", note = "") => ({ key, label, group, fmt, need, src, note });
  const INDICATORS = [
    I("served_population", "Residents in service area", "People", "int", "high"),
    I("children_share", "Children (under 18)", "People", "pct", "high"),
    I("senior_share", "Seniors (65+)", "People", "pct", "high"),
    I("limited_english_hh_share", "Limited-English households", "People", "pct", "high"),
    I("no_vehicle_hh_share", "Households with no car", "People", "pct", "high"),
    I("pop_density_per_acre", "Residents per acre", "People", "num1", "high"),

    I("people_of_color_share", "People of color", "Race & ethnicity", "pct", "high", "shed",
      "Everyone except non-Hispanic White residents."),
    I("hispanic_share", "Hispanic / Latino (any race)", "Race & ethnicity", "pct", "high"),
    I("asian_nh_share", "Asian", "Race & ethnicity", "pct", "high"),
    I("white_nh_share", "White", "Race & ethnicity", "pct", "low", "shed",
      "Darker = lower White share (more people of color)."),
    I("black_nh_share", "Black / African American", "Race & ethnicity", "pct", "high"),
    I("two_plus_nh_share", "Two or more races", "Race & ethnicity", "pct", "high"),
    I("pacific_islander_nh_share", "Native Hawaiian / Pacific Islander", "Race & ethnicity", "pct", "high"),
    I("aian_nh_share", "American Indian / Alaska Native", "Race & ethnicity", "pct", "high", "shed",
      "Very small counts — margins of error are large."),

    I("median_hh_income", "Median household income", "Income", "usd", "low", "shed", "Pooled from household income brackets."),
    I("hh_below_30ami_share", "Households ≤ 30% AMI (extremely low)", "Income", "pct", "high"),
    I("hh_below_50ami_share", "Households ≤ 50% AMI (very low)", "Income", "pct", "high"),
    I("hh_below_80ami_share", "Households ≤ 80% AMI (low)", "Income", "pct", "high"),
    I("hh_below_120ami_share", "Households ≤ 120% AMI (moderate)", "Income", "pct", "high"),
    I("poverty_share", "Below poverty line", "Income", "pct", "high"),
    I("below_200pct_poverty_share", "Below 200% of poverty line", "Income", "pct", "high"),
    I("renter_share", "Renter households", "Income", "pct", "high"),
    I("rent_burdened_share", "Rent-burdened renters (30%+)", "Income", "pct", "high"),

    I("ces_overall_pctl", "CalEnviroScreen overall", "Environment", "pctl", "high"),
    I("ces_pollution_burden", "Pollution burden", "Environment", "pctl", "high"),
    I("ces_asthma", "Asthma", "Environment", "pctl", "high"),
    I("ces_pm25", "PM2.5", "Environment", "pctl", "high"),
    I("ces_diesel", "Diesel particulates", "Environment", "pctl", "high"),
    I("ces_traffic", "Traffic", "Environment", "pctl", "high"),
    I("ces_housing_burden", "Housing burden", "Environment", "pctl", "high"),
    I("dac_pop_share", "Residents in SB 535 disadvantaged tracts", "Environment", "pct", "high"),

    I("park_acres_per_1000", "Park acres per 1,000 (all providers)", "Park access", "num2", "low", "shed",
      "Every park Community FactFinder counts. Under 3 = park-poor."),
    I("hard_park_acres_per_1000", "HARD park acres per 1,000", "Park access", "num2", "low"),
    I("residents_per_park_acre", "Residents per acre of this park", "Park access", "int", "high", "shed",
      "How many people this park serves per acre — a pressure measure."),
    I("halfmile_park_acres_per_1000", "SPPR: park acres per 1,000 (half mile)", "SPPR half mile", "num2", "low", "sppr",
      "Community FactFinder replica — same for every service area."),
    I("halfmile_median_hh_income", "SPPR: median household income (half mile)", "SPPR half mile", "usd", "low", "sppr",
      "CFF method (weighted average of block-group medians), ACS 2019–2023."),
    I("halfmile_people_in_poverty", "SPPR: people in poverty (half mile)", "SPPR half mile", "int", "high", "sppr"),
  ];
  const BY_KEY = Object.fromEntries(INDICATORS.map((d) => [d.key, d]));
  // Race & ethnicity composition. Order = categorical palette slots 1-8 (colors follow the
  // group, never its size). Non-Hispanic for every race group; Hispanic is any race.
  const RACE = [
    ["hispanic_share", "hispanic", "Hispanic / Latino"],
    ["asian_nh_share", "asian_nh", "Asian"],
    ["white_nh_share", "white_nh", "White"],
    ["black_nh_share", "black_nh", "Black"],
    ["two_plus_nh_share", "two_plus_nh", "Two or more"],
    ["pacific_islander_nh_share", "pacific_islander_nh", "Pacific Islander"],
    ["aian_nh_share", "aian_nh", "American Indian / Alaska Native"],
    ["some_other_nh_share", "some_other_nh", "Some other race"],
  ];
  const DISTRICT_RACE = (window.DISTRICT && window.DISTRICT.race_ethnicity) || {};
  const SHEDS = { walk10: "Walk 10", walk20: "Walk 20", drive10: "Drive 10" };
  const DETAIL_ROWS = [
    ["People", ["served_population", "children_share", "senior_share",
                "limited_english_hh_share", "no_vehicle_hh_share"]],
    ["Income", ["median_hh_income", "hh_below_30ami_share", "hh_below_80ami_share",
                "below_200pct_poverty_share", "renter_share", "rent_burdened_share"]],
    ["Environment", ["ces_overall_pctl", "ces_pollution_burden", "ces_asthma", "dac_pop_share"]],
    ["Park access", ["park_acres_per_1000", "hard_park_acres_per_1000", "residents_per_park_acre"]],
  ];

  // ---------------------------------------------------------------- formatting
  const nf0 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
  const nf1 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
  const nf2 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
  const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
  function fmt(v, kind) {
    if (v === null || v === undefined || Number.isNaN(v)) return "—";
    switch (kind) {
      case "pct": return nf1.format(v * 100) + "%";
      case "usd": return "$" + nf0.format(v);
      case "int": return v >= 100000 ? compact.format(v) : nf0.format(v);
      case "num1": return nf1.format(v);
      case "num2": return nf2.format(v);
      case "pctl": return nf0.format(v);
      default: return String(v);
    }
  }
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

  // ---------------------------------------------------------------- state
  const parks = window.HARD_PARKS.features;
  const state = { shed: "walk10", indicator: "hh_below_80ami_share", search: "", ptype: "", onlyParkPoor: false, selected: null };

  function value(f, key = state.indicator, shed = state.shed) {
    const ind = BY_KEY[key];
    const p = f.properties;
    if (ind.src === "sppr") return p.sppr ? p.sppr[key] : null;
    const s = p.sheds[shed];
    return s ? s[key] : null;
  }
  function visible(f) {
    const p = f.properties;
    if (state.ptype && p.p_type !== state.ptype) return false;
    if (state.search && !p.park_name.toLowerCase().includes(state.search)) return false;
    if (state.onlyParkPoor && !(p.sppr && p.sppr.sppr_park_poor)) return false;
    return true;
  }

  // quantile breaks on the visible parks; returns fn value -> class 0..4 (4 = most need)
  function classifier() {
    const ind = BY_KEY[state.indicator];
    const vals = parks.filter(visible).map((f) => value(f)).filter((v) => v !== null && v !== undefined).sort((a, b) => a - b);
    if (!vals.length) return { cls: () => null, breaks: [] };
    const q = (p) => vals[Math.min(vals.length - 1, Math.floor(p * vals.length))];
    const breaks = [q(0.2), q(0.4), q(0.6), q(0.8)];
    const cls = (v) => {
      if (v === null || v === undefined) return null;
      let k = 0; while (k < 4 && v >= breaks[k]) k++;
      return ind.need === "low" ? 4 - k : k;
    };
    return { cls, breaks, min: vals[0], max: vals[vals.length - 1] };
  }
  const SEQ = () => [1, 2, 3, 4, 5].map((i) => css(`--seq-${i}`));
  const colorFor = (k) => (k === null ? css("--nodata") : SEQ()[k]);

  // ---------------------------------------------------------------- map
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  const map = L.map("map", { zoomControl: true, preferCanvas: false }).setView([37.67, -122.08], 12);
  const base = dark ? "Dark_Gray" : "Light_Gray";
  const esri = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_" + base;
  const attr = "Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors";
  L.tileLayer(esri + "_Base/MapServer/tile/{z}/{y}/{x}", { attribution: attr, maxNativeZoom: 16, maxZoom: 18 }).addTo(map);
  map.createPane("labels").style.zIndex = 460;
  map.getPane("labels").style.pointerEvents = "none";
  L.tileLayer(esri + "_Reference/MapServer/tile/{z}/{y}/{x}", { pane: "labels", maxNativeZoom: 16, maxZoom: 18 }).addTo(map);
  map.setMaxZoom(18);
  map.createPane("need").style.zIndex = 350;
  map.createPane("shed").style.zIndex = 380;
  map.createPane("parks").style.zIndex = 420;
  map.createPane("pins").style.zIndex = 450;

  const boundary = L.geoJSON(window.DISTRICT.boundary, {
    interactive: false, style: { color: css("--text-secondary"), weight: 1.5, dashArray: "4 4", fill: false },
  }).addTo(map);
  map.fitBounds(boundary.getBounds(), { padding: [10, 10] });

  const NEED_ORDER = ["Very high", "High", "Moderate"];
  const needColor = (c) => ({ "Very high": css("--need-3"), High: css("--need-2"), Moderate: css("--need-1") }[c] || css("--need-served"));
  const needLayer = L.geoJSON(window.PARK_NEED, {
    pane: "need",
    style: (f) => ({ color: css("--surface-1"), weight: 0.8, fillColor: needColor(f.properties.park_need), fillOpacity: 0.75 }),
    onEachFeature: (f, l) => {
      const p = f.properties;
      l.bindTooltip(`<div class="tip"><b>Park need: ${esc(p.park_need)}</b>` +
        `<span class="t">${fmt(p.pct_unserved, "pct")} of ${fmt(p.pop, "int")} residents beyond a 10-min walk to any park</span>` +
        `<span class="t">${fmt(p.poc_share, "pct")} people of color · ${fmt(p.hispanic_share, "pct")} Hispanic · ` +
        `${fmt(p.asian_nh_share, "pct")} Asian · ${fmt(p.white_nh_share, "pct")} White · ${fmt(p.black_nh_share, "pct")} Black</span></div>`, { sticky: true });
    },
  });

  const polyLayer = L.geoJSON(window.HARD_PARKS, {
    pane: "parks",
    style: () => ({ weight: 1, color: css("--surface-1"), fillOpacity: 0.9 }),
    onEachFeature: (f, l) => { f._poly = l; l.on("click", () => select(f.properties.park_name)); bindTip(f, l); },
  }).addTo(map);
  const pinLayer = L.layerGroup().addTo(map);
  parks.forEach((f) => {
    const m = L.circleMarker([f.properties.lat, f.properties.lng], { pane: "pins", radius: 6, weight: 2 });
    m.on("click", () => select(f.properties.park_name));
    bindTip(f, m);
    f._pin = m;
  });
  function bindTip(f, layer) {
    layer.bindTooltip(() => {
      const ind = BY_KEY[state.indicator];
      return `<div class="tip"><b>${esc(f.properties.park_name)}</b><span class="t">${esc(ind.label)}: ${fmt(value(f), ind.fmt)}</span></div>`;
    }, { sticky: true });
  }

  let shedOutline = null;
  const shedCache = {};
  function loadShed(shed) {
    const varName = "SHED_" + shed.toUpperCase();
    if (window[varName]) return Promise.resolve(window[varName]);
    if (shedCache[shed]) return shedCache[shed];
    document.getElementById("loading").hidden = false;
    shedCache[shed] = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = `./data/shed_${shed}.js`;
      s.onload = () => { document.getElementById("loading").hidden = true; resolve(window[varName]); };
      s.onerror = () => { document.getElementById("loading").hidden = true; reject(new Error("shed load failed")); };
      document.head.appendChild(s);
    });
    return shedCache[shed];
  }
  async function drawShed(fit) {
    if (shedOutline) { map.removeLayer(shedOutline); shedOutline = null; }
    if (!state.selected || !document.getElementById("layerShed").checked) return;
    const want = state.selected, shed = state.shed;
    const gj = await loadShed(shed);
    if (want !== state.selected || shed !== state.shed) return;
    const feat = gj.features.find((f) => f.properties.park_name === want);
    if (!feat) return;
    shedOutline = L.geoJSON(feat, {
      pane: "shed", interactive: false,
      style: { color: css("--shed"), weight: 2, fillColor: css("--shed"), fillOpacity: 0.08 },
    }).addTo(map);
    if (fit) map.fitBounds(shedOutline.getBounds(), { padding: [30, 30], maxZoom: 16 });
  }

  // ---------------------------------------------------------------- render
  function renderMap() {
    const { cls } = classifier();
    const ring = css("--ring");
    parks.forEach((f) => {
      const on = visible(f);
      const c = colorFor(cls(value(f)));
      const sel = f.properties.park_name === state.selected;
      f._poly.setStyle({ fillColor: c, fillOpacity: on ? 0.9 : 0.15, opacity: on ? 1 : 0.2,
                         color: sel ? css("--text-primary") : ring, weight: sel ? 2.5 : 1 });
      if (on) {
        f._pin.setStyle({ fillColor: c, fillOpacity: 1, color: sel ? css("--text-primary") : ring, weight: sel ? 3 : 2 });
        f._pin.setRadius(sel ? 8 : 6);
        pinLayer.addLayer(f._pin);
      } else pinLayer.removeLayer(f._pin);
    });
    renderLegend();
  }

  function renderLegend() {
    const ind = BY_KEY[state.indicator];
    const { breaks, min, max } = classifier();
    let html = `<h4>${esc(ind.label)}</h4>`;
    if (breaks.length) {
      const edges = [min, ...breaks, max];
      const rows = [];
      for (let k = 0; k < 5; k++) {
        const cls = ind.need === "low" ? 4 - k : k;
        rows.push(`<div class="item"><span class="sw" style="background:${SEQ()[cls]}"></span>${fmt(edges[k], ind.fmt)} – ${fmt(edges[k + 1], ind.fmt)}</div>`);
      }
      if (ind.need === "low") rows.reverse();
      html += rows.reverse().join("");
      html += `<div class="item"><span class="sw" style="background:${css("--nodata")}"></span>No data</div>`;
      html += `<div class="sub">Darker = more need · quintiles of shown parks${ind.src === "sppr" ? "" : " · " + SHEDS[state.shed]}</div>`;
    }
    if (document.getElementById("layerNeed").checked) {
      html += `<h4 style="margin-top:10px">Park need (block groups)</h4>`;
      html += NEED_ORDER.map((c) => `<div class="item"><span class="sw" style="background:${needColor(c)}"></span>${c}</div>`).join("");
      html += `<div class="item"><span class="sw" style="background:${css("--need-served")}"></span>Mostly served</div>`;
      html += `<div class="sub">Residents beyond a 10-min walk to any park (TPL method)</div>`;
    }
    document.getElementById("legend").innerHTML = html;
  }

  function renderRank() {
    const ind = BY_KEY[state.indicator];
    const { cls } = classifier();
    const rows = parks.filter(visible).map((f) => ({ f, v: value(f) }));
    rows.sort((a, b) => {
      if (a.v === null || a.v === undefined) return 1;
      if (b.v === null || b.v === undefined) return -1;
      return ind.need === "low" ? a.v - b.v : b.v - a.v;
    });
    document.getElementById("rankTitle").textContent = ind.need === "low" ? "Lowest first" : "Highest first";
    document.getElementById("rankCount").textContent = `${rows.length} parks`;
    const ol = document.getElementById("rankList");
    ol.innerHTML = rows.map(({ f, v }, i) =>
      `<li data-park="${esc(f.properties.park_name)}" class="${f.properties.park_name === state.selected ? "sel" : ""}">` +
      `<span class="n">${i + 1}</span><span>${esc(f.properties.park_name)}</span>` +
      `<span class="val"><span class="sw" style="background:${colorFor(cls(v))}"></span>${fmt(v, ind.fmt)}</span></li>`).join("");
  }

  function renderTiles() {
    const d = window.DISTRICT;
    const poor = parks.filter((f) => f.properties.sppr && f.properties.sppr.sppr_park_poor).length;
    const nb = d.park_need_block_groups || {};
    const tiles = [
      [fmt(d.pct_pop_within_10min_walk_any_provider, "pct"), "of district residents within a 10-min walk of any park"],
      [fmt(d.pct_pop_within_20min_walk_any_provider, "pct"), "within a 20-min walk"],
      [`${poor} / ${parks.length}`, "parks SPPR park-poor (< 3 ac / 1,000)"],
      [String(nb["Very high"] || 0), "block groups with very high park need"],
    ];
    document.getElementById("tiles").innerHTML = tiles.map(([v, k]) => `<div class="tile"><div class="v">${v}</div><div class="k">${esc(k)}</div></div>`).join("");
  }

  function raceBar(label, shares, cur) {
    const parts = RACE.map(([, , name], i) => ({ name, v: shares[i] || 0, i })).filter((d) => d.v > 0);
    const aria = `${label}: ` + parts.map((d) => `${d.name} ${fmt(d.v, "pct")}`).join(", ");
    return `<div class="rrow${cur ? " cur" : ""}"><span class="rk">${esc(label)}</span>` +
      `<div class="rbar" role="img" aria-label="${esc(aria)}">` +
      parts.map((d) => `<span class="rseg" style="flex:${d.v} 1 0;background:var(--series-${d.i + 1})" ` +
        `title="${esc(d.name)}: ${fmt(d.v, "pct")}">${d.v >= 0.15 ? Math.round(d.v * 100) + "%" : ""}</span>`).join("") +
      `</div></div>`;
  }

  function renderRace(p) {
    const cols = Object.keys(SHEDS).map((s) => ({ key: s, label: SHEDS[s], cur: s === state.shed,
      shares: RACE.map(([k]) => (p.sheds[s] || {})[k]) }));
    cols.push({ key: "district", label: "HARD district", cur: false,
      shares: RACE.map(([, d]) => (DISTRICT_RACE[d] || {}).district_share) });
    const bars = cols.map((c) => raceBar(c.label, c.shares, c.cur)).join("");
    const rows = RACE.map(([, , name], i) =>
      `<tr><td><span class="sw" style="background:var(--series-${i + 1})"></span>${esc(name)}</td>` +
      cols.map((c) => `<td class="${c.cur ? "cur" : ""}">${fmt(c.shares[i], "pct")}</td>`).join("") + "</tr>");
    const poc = `<tr class="tot"><td>People of color</td>` + Object.keys(SHEDS).map((s) =>
      `<td class="${s === state.shed ? "cur" : ""}">${fmt(value(p._f, "people_of_color_share", s), "pct")}</td>`).join("") +
      `<td>${fmt((DISTRICT_RACE.people_of_color || {}).district_share, "pct")}</td></tr>`;
    return `<h3>Race &amp; ethnicity</h3><div class="race">${bars}</div>
      <table class="cmp race-t"><thead><tr><th></th>${cols.map((c) =>
        `<th class="${c.cur ? "cur" : ""}">${c.key === "district" ? "District" : esc(c.label)}</th>`).join("")}</tr></thead>
      <tbody>${rows.join("")}${poc}</tbody></table>
      <p class="note">ACS 2020–2024. Race groups are non-Hispanic; Hispanic / Latino is any race. Small groups have large margins of error.</p>`;
  }

  function renderDetail() {
    const el = document.getElementById("detail");
    const f = parks.find((x) => x.properties.park_name === state.selected);
    if (!f) return;
    const p = f.properties, sp = p.sppr || {};
    p._f = f;
    const badges = [];
    if (sp.sppr_park_poor) badges.push(`<span class="badge flag">SPPR park-poor</span>`);
    if (sp.sppr_below_income_threshold) badges.push(`<span class="badge flag">Below 80% CA median income</span>`);
    const w10 = p.sheds.walk10 || {};
    if (w10.dac_pop_share > 0.5) badges.push(`<span class="badge flag">Mostly SB 535 disadvantaged (walk 10)</span>`);
    if (w10.low_population_shed) badges.push(`<span class="badge">Few residents nearby</span>`);

    let rows = "";
    DETAIL_ROWS.forEach(([grp, keys]) => {
      rows += `<tr class="grp"><td colspan="5">${grp}</td></tr>`;
      keys.forEach((k) => {
        const ind = BY_KEY[k];
        rows += `<tr><td>${esc(ind.label)}</td>` + Object.keys(SHEDS).map((s) =>
          `<td class="${s === state.shed ? "cur" : ""}">${fmt(value(f, k, s), ind.fmt)}</td>`).join("") + "</tr>";
      });
    });

    const a = p.amenities || {};
    const amenOrder = [["active", "Active"], ["lawn", "Lawn"], ["playground", "Playground"], ["soccer", "Soccer"],
                       ["baseball", "Baseball"], ["passive", "Passive"], ["other", "Other"], ["not_maintained", "Not maintained"]];
    const amax = Math.max(0.01, ...amenOrder.map(([k]) => a[k] || 0));
    const amenHtml = p.has_amenity_data
      ? `<div class="amen">` + amenOrder.map(([k, lab]) =>
          `<span class="k">${lab}</span><span class="v">${fmt(a[k], "num2")}</span><div class="bar"><span style="width:${((a[k] || 0) / amax) * 100}%"></span></div>`).join("") + `</div>`
      : `<p class="note">No amenity data for this park.</p>`;

    el.innerHTML = `
      <h2>${esc(p.park_name)}</h2>
      <div class="meta">${esc(p.p_type)} · ${fmt(p.park_acres, "num1")} acres</div>
      <div class="badges">${badges.join("")}</div>
      <h3>Service areas compared</h3>
      <table class="cmp"><thead><tr><th></th>${Object.entries(SHEDS).map(([s, lab]) =>
        `<th class="${s === state.shed ? "cur" : ""}">${lab}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table>
      ${renderRace(p)}
      <h3>SPPR half-mile (Community FactFinder replica)</h3>
      <table class="cmp"><tbody>
        <tr><td>Residents</td><td>${fmt(sp.halfmile_population, "int")}</td></tr>
        <tr><td>Park acres (all providers)</td><td>${fmt(sp.halfmile_park_acres_cff, "num1")}</td></tr>
        <tr><td>Park acres per 1,000</td><td>${fmt(sp.halfmile_park_acres_per_1000, "num2")}${sp.sppr_park_poor ? " ▲" : ""}</td></tr>
        <tr><td>Median household income</td><td>${fmt(sp.halfmile_median_hh_income, "usd")}</td></tr>
        <tr><td>People in poverty</td><td>${fmt(sp.halfmile_people_in_poverty, "int")}</td></tr>
      </tbody></table>
      <p class="note">▲ = under 3 acres per 1,000 (SPPR park-poor). Income threshold: ${fmt(sp.sppr_income_threshold, "usd")} (80% of CA median, ACS 2019–2023). Climate vulnerability comes from the CFF report itself.</p>
      <h3>Amenities (acres)</h3>
      ${amenHtml}`;
  }

  function renderAll() {
    renderMap(); renderRank();
    document.getElementById("indicatorNote").textContent = BY_KEY[state.indicator].note || "";
    if (state.selected) renderDetail();
  }

  function select(name, fit = true) {
    state.selected = name;
    renderAll();
    drawShed(fit);
    const li = document.querySelector(`.rank li[data-park="${CSS.escape(name)}"]`);
    if (li) li.scrollIntoView({ block: "nearest" });
  }

  // ---------------------------------------------------------------- controls
  const sel = document.getElementById("indicator");
  let lastGroup = null, og = null;
  INDICATORS.forEach((d) => {
    if (d.group !== lastGroup) { og = document.createElement("optgroup"); og.label = d.group; sel.appendChild(og); lastGroup = d.group; }
    const o = document.createElement("option"); o.value = d.key; o.textContent = d.label; og.appendChild(o);
  });
  sel.value = state.indicator;
  sel.addEventListener("change", () => { state.indicator = sel.value; renderAll(); });

  const pt = document.getElementById("ptype");
  [...new Set(parks.map((f) => f.properties.p_type))].sort().forEach((t) => {
    const o = document.createElement("option"); o.value = t; o.textContent = t; pt.appendChild(o);
  });
  pt.addEventListener("change", () => { state.ptype = pt.value; renderAll(); });
  document.getElementById("search").addEventListener("input", (e) => { state.search = e.target.value.trim().toLowerCase(); renderAll(); });
  document.getElementById("onlyParkPoor").addEventListener("change", (e) => { state.onlyParkPoor = e.target.checked; renderAll(); });
  document.getElementById("layerShed").addEventListener("change", () => drawShed(false));
  document.getElementById("layerNeed").addEventListener("change", (e) => {
    if (e.target.checked) needLayer.addTo(map); else map.removeLayer(needLayer);
    renderLegend();
  });
  document.getElementById("layerBoundary").addEventListener("change", (e) => {
    if (e.target.checked) boundary.addTo(map); else map.removeLayer(boundary);
  });
  document.querySelectorAll(".seg button").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".seg button").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-checked", x === b); });
    state.shed = b.dataset.shed;
    renderAll();
    drawShed(true);
  }));
  document.getElementById("rankList").addEventListener("click", (e) => {
    const li = e.target.closest("li[data-park]");
    if (li) select(li.dataset.park);
  });

  function renderAccessByRace() {
    const el = document.getElementById("raceAccess");
    if (!el || !DISTRICT_RACE.hispanic) return;
    const rows = RACE.slice(0, 6).map(([, d, name], i) => [name, DISTRICT_RACE[d], i]);
    el.innerHTML = `<h3>Walk access by race &amp; ethnicity</h3>
      <table class="cmp race-t"><thead><tr><th></th><th>Share of district</th><th>Within 10-min walk</th></tr></thead><tbody>` +
      rows.map(([name, r, i]) => `<tr><td><span class="sw" style="background:var(--series-${i + 1})"></span>${esc(name)}</td>` +
        `<td>${fmt(r.district_share, "pct")}</td><td>${fmt(r.pct_within_10min_walk, "pct")}</td></tr>`).join("") +
      `<tr class="tot"><td>All residents</td><td>100%</td><td>${fmt(window.DISTRICT.pct_pop_within_10min_walk_any_provider, "pct")}</td></tr>` +
      `</tbody></table><p class="note">Residents within a 10-min walk of any park (any provider). Smaller groups omitted (under 0.5% of residents).</p>`;
  }

  renderTiles();
  renderAccessByRace();
  renderAll();
})();
