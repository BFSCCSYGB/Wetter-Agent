// Wetter-Agent (Browser-Version): holt viele Modelle + Ensembles, konsolidiert, zeichnet.
// Logik entspricht dem Python-Paket weather_agent (consolidate.py).

const GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search";
const FORECAST_URL = "https://api.open-meteo.com/v1/forecast";
const ENSEMBLE_URL = "https://ensemble-api.open-meteo.com/v1/ensemble";
const METNO_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact";

const MODELS = {
  ecmwf_ifs025: "ECMWF IFS (EU)",
  ecmwf_aifs025_single: "ECMWF AIFS (KI)",
  gfs_seamless: "NOAA GFS (US)",
  icon_seamless: "DWD ICON (DE)",
  gem_seamless: "GEM (CA)",
  meteofrance_seamless: "Météo-France",
  ukmo_seamless: "UK Met Office",
  jma_seamless: "JMA (JP)",
  cma_grapes_global: "CMA GRAPES (CN)",
  bom_access_global: "BOM ACCESS (AU)",
  knmi_seamless: "KNMI Harmonie (NL)",
  dmi_seamless: "DMI Harmonie (DK)",
  metno_seamless: "MET Nordic (NO)",
  meteoswiss_icon_seamless: "MeteoSchweiz ICON-CH",
  metno_locationforecast: "MET Norway (met.no)",
};
const ENSEMBLES = {
  ecmwf_ifs025: "ECMWF ENS",
  gfs025: "NOAA GEFS",
  icon_seamless: "DWD ICON-EPS",
  gem_global: "GEM GEPS",
};
const DAILY_MAP = {
  temperature_2m_max: "temp_max",
  temperature_2m_min: "temp_min",
  precipitation_sum: "precip_sum",
  wind_speed_10m_max: "wind_max",
  wind_gusts_10m_max: "gust_max",
  cloud_cover_mean: "cloud_cover",
  sunshine_duration: "sunshine_h",
  daylight_duration: "daylight_h",
};
const SCALE = { sunshine_duration: 1 / 3600, daylight_duration: 1 / 3600 };   // Sekunden -> Stunden
const OPTIONAL_DAILY = ["sunshine_duration", "daylight_duration"];
// Regionale Modelle nur innerhalb ihrer Reichweite (Tage inkl. heute); danach füllt
// Open-Meteo sie mit einem Globalmodell auf, das sonst doppelt zählen würde.
const REGIONAL_DAYS = { knmi_seamless: 3, dmi_seamless: 3, metno_seamless: 3, meteoswiss_icon_seamless: 5 };
const VARIABLES = ["temp_max", "temp_min", "precip_sum", "wind_max", "gust_max", "cloud_cover", "sunshine_h"];
const HOURLY = ["temperature_2m", "precipitation", "wind_speed_10m", "wind_gusts_10m", "cloud_cover", "sunshine_duration"];
const RAIN_MM = 1.0;
const OUTLIER_ABS = { sunshine_h: 3, temp_max: 3, temp_min: 3, precip_sum: 8, wind_max: 15, gust_max: 20 };

const WMO = {
  0: ["Klar", "☀️"], 1: ["Überwiegend klar", "🌤️"], 2: ["Teilweise bewölkt", "⛅"], 3: ["Bedeckt", "☁️"],
  45: ["Nebel", "🌫️"], 48: ["Raureifnebel", "🌫️"],
  51: ["Leichter Niesel", "🌦️"], 53: ["Niesel", "🌦️"], 55: ["Starker Niesel", "🌧️"],
  56: ["Gefrierender Niesel", "🌧️"], 57: ["Gefrierender Niesel", "🌧️"],
  61: ["Leichter Regen", "🌦️"], 63: ["Regen", "🌧️"], 65: ["Starker Regen", "🌧️"],
  66: ["Gefrierender Regen", "🌧️"], 67: ["Gefrierender Regen", "🌧️"],
  71: ["Leichter Schneefall", "🌨️"], 73: ["Schneefall", "🌨️"], 75: ["Starker Schneefall", "❄️"], 77: ["Schneegriesel", "🌨️"],
  80: ["Leichte Schauer", "🌦️"], 81: ["Schauer", "🌧️"], 82: ["Heftige Schauer", "⛈️"],
  85: ["Schneeschauer", "🌨️"], 86: ["Starke Schneeschauer", "❄️"],
  95: ["Gewitter", "⛈️"], 96: ["Gewitter mit Hagel", "⛈️"], 99: ["Schweres Gewitter", "⛈️"],
};
const METNO_SYMBOL = {
  clearsky: 0, fair: 1, partlycloudy: 2, cloudy: 3, fog: 45,
  lightrain: 61, rain: 63, heavyrain: 65, lightrainshowers: 80, rainshowers: 81, heavyrainshowers: 82,
  lightsleet: 66, sleet: 67, heavysleet: 67, lightsnow: 71, snow: 73, heavysnow: 75,
  lightsnowshowers: 85, snowshowers: 86, heavysnowshowers: 86,
  rainandthunder: 95, heavyrainandthunder: 95, lightrainandthunder: 95, rainshowersandthunder: 95, snowandthunder: 95,
};
const WEEKDAYS = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];

// ---------- Hilfsfunktionen ----------
const $ = (s) => document.querySelector(s);
const el = (tag, attrs = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v; else n.setAttribute(k, v);
  }
  for (const k of kids) n.append(k instanceof Node ? k : document.createTextNode(String(k)));
  return n;
};
const svgEl = (tag, attrs = {}) => {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  return n;
};
const median = (xs) => percentile(xs, 50);
function percentile(xs, p) {
  const s = [...xs].sort((a, b) => a - b);
  const k = (s.length - 1) * p / 100, f = Math.floor(k), c = Math.min(f + 1, s.length - 1);
  return s[f] + (s[c] - s[f]) * (k - f);
}
const pstdev = (xs) => {
  const m = xs.reduce((a, b) => a + b, 0) / xs.length;
  return Math.sqrt(xs.reduce((a, b) => a + (b - m) ** 2, 0) / xs.length);
};
const fmt = (v, nd = 0) => v == null ? "–" : (Math.abs(v) < 0.05 && nd === 0 ? 0 : v).toFixed(nd).replace("-0", "0").replace(".", ",");
const dayLabel = (d) => { const [y, m, dd] = d.split("-").map(Number); const dt = new Date(Date.UTC(y, m - 1, dd)); return `${WEEKDAYS[dt.getUTCDay()]} ${String(dd).padStart(2, "0")}.${String(m).padStart(2, "0")}.`; };
const wmoText = (c) => (WMO[c] || [`Code ${c}`, "?"])[0];
const wmoIcon = (c) => (WMO[c] || ["", ""])[1];

async function getJSON(url, params) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) q.set(k, Array.isArray(v) ? v.join(",") : v);
  const r = await fetch(`${url}?${q}`);
  if (!r.ok) { const e = new Error(`HTTP ${r.status}: ${(await r.text()).slice(0, 160)}`); e.status = r.status; throw e; }
  return r.json();
}

// ---------- Ort ----------
async function geocode(query) {
  const m = query.match(/^\s*(-?\d+(?:\.\d+)?)\s*[,; ]\s*(-?\d+(?:\.\d+)?)\s*$/);
  if (m) return { loc: { name: `${(+m[1]).toFixed(3)}, ${(+m[2]).toFixed(3)}`, latitude: +m[1], longitude: +m[2], timezone: "auto" }, others: [] };
  const [name, country = ""] = query.split(/,(.*)/s).map((s) => (s || "").trim());
  const data = await getJSON(GEOCODE_URL, { name, count: 10, language: "de", format: "json" });
  let res = data.results || [];
  if (country) {
    const c = country.toLowerCase();
    const f = res.filter((r) => [r.country_code, r.country, r.admin1].some((x) => (x || "").toLowerCase() === c || (x || "").toLowerCase().includes(c)));
    if (f.length) res = f;
  }
  if (!res.length) throw new Error(`Ort nicht gefunden: „${query}“`);
  return { loc: res[0], others: res.slice(1, 6) };
}
const locLabel = (l) => [l.name, l.admin1, l.country].filter(Boolean).filter((v, i, a) => a.indexOf(v) === i).join(", ");

// ---------- Quellen ----------
async function fetchModels(lat, lon, days, tz) {
  const ids = Object.keys(MODELS).filter((m) => m !== "metno_locationforecast");
  const params = { latitude: lat, longitude: lon, daily: [...Object.keys(DAILY_MAP), "weather_code"], forecast_days: days, timezone: tz, wind_speed_unit: "kmh" };
  const parse = (data, models) => models.map((model) => {
    const daily = data.daily || {}, dates = daily.time || [];
    const res = { model, kind: "det", daily: {}, codes: {} };
    const key = (v) => models.length === 1 && v in daily ? v : `${v}_${model}`;
    for (const [om, v] of Object.entries(DAILY_MAP)) {
      (daily[key(om)] || []).forEach((x, i) => { if (x != null) (res.daily[dates[i]] ??= {})[v] = x * (SCALE[om] ?? 1); });
    }
    (daily[key("weather_code")] || []).forEach((x, i) => { if (x != null) res.codes[dates[i]] = x; });
    if (!Object.keys(res.daily).length) res.error = "keine Daten (ausserhalb Modellgebiet)";
    return res;
  });
  try {
    let data;
    try { data = await getJSON(FORECAST_URL, { ...params, models: ids }); }
    catch (e) {   // Sonnenschein/Tageslänge sind Zusatzwerte: bei Ablehnung ohne sie erneut
      if (e.status !== 400) throw e;
      params.daily = params.daily.filter((v) => !OPTIONAL_DAILY.includes(v));
      data = await getJSON(FORECAST_URL, { ...params, models: ids });
    }
    return { results: parse(data, ids), tz: data.timezone };
  } catch (e) {
    // Fallback: einzeln abfragen
    let tzOut = "UTC";
    const results = await Promise.all(ids.map(async (m) => {
      try { const d = await getJSON(FORECAST_URL, { ...params, models: [m] }); tzOut = d.timezone || tzOut; return parse(d, [m])[0]; }
      catch (err) { return { model: m, kind: "det", daily: {}, codes: {}, error: err.message }; }
    }));
    return { results, tz: tzOut };
  }
}

async function fetchEnsemble(model, lat, lon, days, tz) {
  const res = { model, kind: "ens", daily: {}, codes: {} };
  try {
    const q = { latitude: lat, longitude: lon, hourly: HOURLY, models: [model], forecast_days: days, timezone: tz, wind_speed_unit: "kmh" };
    let data;
    try { data = await getJSON(ENSEMBLE_URL, q); }
    catch (e) {
      if (e.status !== 400) throw e;
      data = await getJSON(ENSEMBLE_URL, { ...q, hourly: HOURLY.filter((v) => v !== "sunshine_duration") });
    }
    const h = data.hourly || {}, dates = (h.time || []).map((t) => t.slice(0, 10));
    for (const [key, values] of Object.entries(h)) {
      if (key === "time") continue;
      const v = HOURLY.find((x) => key === x || key.startsWith(x + "_member"));
      if (!v) continue;
      const byDay = {};
      values.forEach((x, i) => { if (x != null) (byDay[dates[i]] ??= []).push(x); });
      for (const [d, xs] of Object.entries(byDay)) {
        if (xs.length < 18) continue;
        const day = (res.daily[d] ??= {});
        const push = (name, val) => (day[name] ??= []).push(val);
        if (v === "temperature_2m") { push("temp_max", Math.max(...xs)); push("temp_min", Math.min(...xs)); }
        else if (v === "precipitation") push("precip_sum", xs.reduce((a, b) => a + b, 0));
        else if (v === "wind_speed_10m") push("wind_max", Math.max(...xs));
        else if (v === "wind_gusts_10m") push("gust_max", Math.max(...xs));
        else if (v === "cloud_cover") push("cloud_cover", xs.reduce((a, b) => a + b, 0) / xs.length);
        else if (v === "sunshine_duration") push("sunshine_h", xs.reduce((a, b) => a + b, 0) / 3600);
      }
    }
    if (!Object.keys(res.daily).length) res.error = "keine Ensemble-Daten";
  } catch (e) { res.error = e.message; }
  return res;
}

function localParts(date, tz) {
  const s = new Intl.DateTimeFormat("sv-SE", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", hourCycle: "h23" }).format(date);
  return { day: s.slice(0, 10), hour: +s.slice(11, 13) };
}

function parseMetno(data, tz) {
  const res = { model: "metno_locationforecast", kind: "det", daily: {}, codes: {} };
  const ts = data.properties.timeseries, times = ts.map((s) => new Date(s.time));
  const temps = {}, winds = {}, precip = {}, sym = {};
  ts.forEach((s, i) => {
    const { day, hour } = localParts(times[i], tz);
    const inst = s.data.instant.details;
    if (inst.air_temperature != null) (temps[day] ??= []).push(inst.air_temperature);
    if (inst.wind_speed != null) (winds[day] ??= []).push(inst.wind_speed * 3.6);
    const dt = i + 1 < ts.length ? (times[i + 1] - times[i]) / 3.6e6 : null;
    const block = dt === 1 ? s.data.next_1_hours : dt === 6 ? s.data.next_6_hours : null;
    if (block) {
      precip[day] = (precip[day] || 0) + (block.details?.precipitation_amount || 0);
      const c = METNO_SYMBOL[(block.summary?.symbol_code || "").split("_")[0]];
      if (c != null && hour >= 8 && hour <= 20) (sym[day] ??= []).push(c);
    }
  });
  for (const [d, t] of Object.entries(temps)) {
    if (t.length < 4) continue;
    res.daily[d] = { temp_max: Math.max(...t), temp_min: Math.min(...t), precip_sum: precip[d] || 0 };
    if (winds[d]) res.daily[d].wind_max = Math.max(...winds[d]);
    if (sym[d]) res.codes[d] = Math.max(...sym[d]);
  }
  return res;
}

// ---------- Konsolidierung ----------
function varStats(v, det, members) {
  const st = { perModel: det, outliers: {}, nModels: 0, nMembers: 0 };
  const vals = Object.values(det);
  if (vals.length) {
    st.nModels = vals.length;
    st.consensus = median(vals);
    st.min = Math.min(...vals); st.max = Math.max(...vals);
    st.std = vals.length > 1 ? pstdev(vals) : 0;
    const thr = Math.max(OUTLIER_ABS[v] || 0, 2.5 * st.std);
    if (vals.length >= 4) for (const [m, x] of Object.entries(det)) if (Math.abs(x - st.consensus) > thr) st.outliers[m] = x;
  }
  if (members.length) {
    st.nMembers = members.length;
    st.p10 = percentile(members, 10); st.p50 = percentile(members, 50); st.p90 = percentile(members, 90);
    st.consensus ??= st.p50;
  }
  const lo = st.p10 ?? st.min, hi = st.p90 ?? st.max;
  st.low = lo == null ? null : Math.min(lo, st.consensus);
  st.high = hi == null ? null : Math.max(hi, st.consensus);
  return st;
}

// Wetterlage aus den konsolidierten Zahlen ableiten (gleiche Regeln wie weathercodes.py)
function phaseOf(tmax, tmin) {
  if (tmax == null) return "regen";
  if (tmax <= 1.5) return "schnee";
  if (tmax >= 5 && (tmin == null || tmin >= 1)) return "regen";
  return "mix";
}
const WET_LABEL = {
  schnee: [["Leichter Schneefall", "🌨️"], ["Schneefall", "🌨️"], ["Starker Schneefall", "❄️"]],
  regen: [["Leichter Regen", "🌦️"], ["Regen", "🌧️"], ["Starker Regen", "🌧️"]],
  mix: [["Leichter Schneeregen", "🌨️"], ["Schneeregen", "🌨️"], ["Starker Schneeregen", "🌨️"]],
};
const MAYBE = { schnee: "Schnee möglich", regen: "Regen möglich", mix: "Schneeregen möglich" };
function sky(cloud, codes) {
  if (codes.length && codes.filter((c) => c === 45 || c === 48).length / codes.length >= 0.4) return ["Nebel", "🌫️"];
  if (cloud == null) {
    const dry = codes.filter((c) => c <= 3); const c = dry.length ? +Object.entries(dry.reduce((a, x) => ((a[x] = (a[x] || 0) + 1), a), {})).sort((a, b) => b[1] - a[1])[0][0] : 3;
    return [wmoText(c), wmoIcon(c)];
  }
  if (cloud < 20) return ["Klar", "☀️"];
  if (cloud < 45) return ["Überwiegend klar", "🌤️"];
  if (cloud < 75) return ["Teilweise bewölkt", "⛅"];
  return ["Bedeckt", "☁️"];
}
function deriveWeather(precip, rainP, tmax, tmin, cloud, codes) {
  const p = precip || 0, prob = rainP ?? (p >= 1 ? 1 : 0), phase = phaseOf(tmax, tmin);
  const thunder = codes.length && codes.filter((c) => c >= 95).length / codes.length >= 0.3;
  if (prob >= 0.5 || p >= 0.5) {
    if (thunder && phase !== "schnee") return ["Gewitter", "⛈️"];
    return WET_LABEL[phase][p < 5 ? 0 : p <= 15 ? 1 : 2];
  }
  const [text, icon] = sky(cloud, codes);
  return prob >= 0.3 ? [`${text}, ${MAYBE[phase]}`, icon] : [text, icon];
}

// Pro Tag die Einzelmodelle, die eigenständig zählen: regionale nur in ihrer Reichweite,
// Modelle mit exakt gleichen Werten wie ein bereits gezähltes nur einmal.
function activeModels(det, dates) {
  const out = {};
  dates.forEach((d, i) => {
    const seen = new Set(); out[d] = [];
    for (const r of det) {
      const v = r.daily[d];
      if (!v || i >= (REGIONAL_DAYS[r.model] ?? 99)) continue;
      const key = ["temp_max", "temp_min", "precip_sum"].map((k) => (v[k] == null ? "-" : v[k].toFixed(1))).join("|");
      if (seen.has(key)) continue;
      seen.add(key); out[d].push(r);
    }
  });
  return out;
}

function consolidate(results) {
  const ok = results.filter((r) => !r.error);
  const ens = ok.filter((r) => r.kind === "ens");
  const dates = [...new Set(ok.flatMap((r) => Object.keys(r.daily)))].sort();
  const active = activeModels(ok.filter((r) => r.kind === "det"), dates);
  const days = [];
  for (const d of dates) {
    const detModels = active[d];
    const vars = {};
    for (const v of VARIABLES) {
      const det = {};
      detModels.filter((r) => r.daily[d][v] != null).forEach((r) => (det[r.model] = r.daily[d][v]));
      const mem = ens.flatMap((r) => r.daily[d]?.[v] || []);
      if (Object.keys(det).length || mem.length) vars[v] = varStats(v, det, mem);
    }
    if (!vars.temp_max) continue;
    const pm = ens.flatMap((r) => r.daily[d]?.precip_sum || []);
    const detP = detModels.map((r) => r.daily[d].precip_sum).filter((x) => x != null);
    let rainP = null;
    if (pm.length) rainP = pm.filter((x) => x >= RAIN_MM).length / pm.length;
    else if (detP.length) rainP = detP.filter((x) => x >= RAIN_MM).length / detP.length;

    const g = (v) => vars[v]?.consensus ?? null;
    const codes = detModels.filter((r) => r.codes[d] != null).map((r) => r.codes[d]);
    const [weather, icon] = deriveWeather(g("precip_sum"), rainP, g("temp_max"), g("temp_min"), g("cloud_cover"), codes);
    let votes = null;
    if (detP.length) {
      const wetDay = (rainP ?? 0) >= 0.5 || (g("precip_sum") ?? 0) >= 0.5;
      const nWet = detP.filter((x) => x >= RAIN_MM).length;
      votes = [wetDay ? nWet : detP.length - nWet, detP.length];
    }

    let score = 0; const reasons = [];
    const t = vars.temp_max, spread = t.high - t.low;
    if (spread > 6) { score += 2; reasons.push(`Tmax-Streuung gross (${fmt(spread, 1)} °C)`); }
    else if (spread > 3) { score += 1; reasons.push(`Tmax-Streuung mittel (${fmt(spread, 1)} °C)`); }
    if (t.nModels >= 3 && t.std > 2) { score += 1; reasons.push(`Modelle uneinig bei Tmax (σ ${fmt(t.std, 1)} °C)`); }
    if (rainP != null && rainP >= 0.3 && rainP <= 0.7) { score += 1; reasons.push(`Niederschlag unsicher (${Math.round(rainP * 100)} %)`); }
    const p = vars.precip_sum;
    if (p && p.high - (p.low || 0) > 10) { score += 1; reasons.push(`Niederschlagsmenge stark streuend (${fmt(p.low)}–${fmt(p.high)} mm)`); }
    const conf = score === 0 ? "hoch" : score <= 2 ? "mittel" : "niedrig";
    const daylight = ok.map((r) => r.daily[d]?.daylight_h).find((x) => x != null) ?? null;
    const sun = vars.sunshine_h;
    if (sun && daylight != null) for (const k of ["consensus", "min", "max", "p10", "p50", "p90", "low", "high"]) if (sun[k] != null) sun[k] = Math.min(sun[k], daylight);
    days.push({ date: d, vars, weather, icon, votes, rainP, conf, reasons, daylight });
  }
  return days;
}

// ---------- Ausgabe ----------
function bandCell(v, nd = 0) {
  const td = el("td", { class: "num" });
  if (!v || v.consensus == null) { td.append("–"); return td; }
  td.append(fmt(v.consensus, nd), " ", el("span", { class: "band" }, `(${fmt(v.low, nd)}…${fmt(v.high, nd)})`));
  return td;
}

function sunCell(d) {
  const td = bandCell(d.vars.sunshine_h, 1);
  if (d.vars.sunshine_h && d.daylight != null) {
    td.append(el("span", { class: "band" }, ` / ${fmt(d.daylight)}`));
    td.title = `Erwartete Sonnenstunden von ${fmt(d.daylight, 1)} h Tageslicht`;
  }
  return td;
}

// Ausreisser je Grösse beschreiben: welches Modell, welcher Wert, wie weit vom Konsens
const OUTLIER_VARS = [["temp_max", "Tmax", "°C", 1], ["temp_min", "Tmin", "°C", 1],
                      ["precip_sum", "Niederschlag", "mm", 1], ["sunshine_h", "Sonne", "h", 1]];
function outlierTexts(d) {
  const out = [];
  for (const [v, label, unit, nd] of OUTLIER_VARS) {
    const s = d.vars[v];
    if (!s || !Object.keys(s.outliers).length) continue;
    const items = Object.entries(s.outliers).map(([m, x]) => {
      const diff = x - s.consensus;
      return `${MODELS[m] || m} mit ${fmt(x, nd)} ${unit}, ${fmt(Math.abs(diff), nd)} ${unit} ${diff > 0 ? "über" : "unter"} dem Konsens`;
    });
    out.push(`${label}-Ausreisser (Konsens ${fmt(s.consensus, nd)} ${unit}): ${items.join("; ")}`);
  }
  return out;
}

function renderSummary(days) {
  const tb = $("#summary tbody"); tb.replaceChildren();
  for (const d of days) {
    tb.append(el("tr", {},
      el("td", {}, dayLabel(d.date)),
      el("td", { title: d.votes ? `${d.votes[0]} von ${d.votes[1]} Einzelmodellen sehen das so` : "" },
        `${d.icon} ${d.weather}`, d.votes ? el("span", { class: "band" }, ` ${d.votes[0]}/${d.votes[1]}`) : ""),
      bandCell(d.vars.temp_max), bandCell(d.vars.temp_min), sunCell(d), bandCell(d.vars.precip_sum, 1),
      el("td", { class: "num" }, d.rainP == null ? "–" : `${Math.round(d.rainP * 100)} %`),
      bandCell(d.vars.gust_max),
      el("td", {}, el("span", { class: `badge ${d.conf}` }, d.conf)),
    ));
  }
  const notes = $("#notes"); notes.replaceChildren();
  for (const d of days) {
    const parts = d.conf !== "hoch" ? [...d.reasons] : [];
    parts.push(...outlierTexts(d));
    if (parts.length) notes.append(el("li", {}, el("b", {}, dayLabel(d.date) + ": "), parts.join("; ")));
  }
}

function renderDetail(days) {
  const box = $("#detail"); box.replaceChildren();
  for (const [v, label, nd] of [["temp_max", "Tmax °C", 1], ["temp_min", "Tmin °C", 1], ["precip_sum", "Niederschlag mm", 1], ["sunshine_h", "Sonne h", 1]]) {
    const models = [...new Set(days.flatMap((d) => Object.keys(d.vars[v]?.perModel || {})))].sort((a, b) => (MODELS[a] || a).localeCompare(MODELS[b] || b));
    const table = el("table", {}, el("thead", {}, el("tr", {}, el("th", {}, "Modell"), ...days.map((d) => el("th", { class: "num" }, dayLabel(d.date))))));
    const tb = el("tbody");
    for (const m of models) {
      tb.append(el("tr", {}, el("td", {}, MODELS[m] || m), ...days.map((d) => {
        const s = d.vars[v], x = s?.perModel[m];
        const isOut = s && m in s.outliers;
        return el("td", { class: "num" + (isOut ? " outlier" : ""), title: isOut ? "weicht deutlich vom Konsens ab" : "" }, x == null ? "–" : fmt(x, nd) + (isOut ? " !" : ""));
      })));
    }
    tb.append(el("tr", {}, el("td", {}, "Ensemble P10–P90"), ...days.map((d) => {
      const s = d.vars[v]; return el("td", { class: "num" }, s?.p10 != null ? `${fmt(s.p10, nd)}…${fmt(s.p90, nd)}` : "–");
    })));
    table.append(tb);
    box.append(el("h4", {}, label), el("div", { class: "table-wrap" }, table));
  }
}

// --- Tooltip ---
const tip = $("#tooltip");
function showTip(evt, head, rows) {
  tip.replaceChildren(el("div", { class: "t-head" }, head));
  for (const [color, value, label] of rows) {
    const key = el("i"); key.style.background = color || "transparent";
    tip.append(el("div", { class: "t-row" }, key, el("b", {}, value), el("span", {}, label)));
  }
  tip.hidden = false;
  const r = evt.target.getBoundingClientRect?.() || { left: 0, top: 0, width: 0 };
  const x = evt.clientX ?? r.left + r.width / 2, y = evt.clientY ?? r.top;
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = Math.min(window.innerWidth - w - 8, Math.max(8, x + 14)) + "px";
  tip.style.top = Math.max(8, Math.min(window.innerHeight - h - 8, y - h / 2)) + "px";
}
const hideTip = () => (tip.hidden = true);
const cssVar = (n) => getComputedStyle($(".viz-root")).getPropertyValue(n).trim();

function niceTicks(lo, hi, count = 5) {
  const span = hi - lo || 1, step0 = span / count, mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) || mag * 10;
  const start = Math.floor(lo / step) * step, ticks = [];
  for (let v = start; v <= hi + 1e-9; v += step) ticks.push(+v.toFixed(6));
  if (ticks[ticks.length - 1] < hi) ticks.push(ticks[ticks.length - 1] + step);
  return ticks;
}

function frame(container, days, yTicks, unit, height = 280) {
  const W = Math.max(320, container.clientWidth || 800), H = height;
  const m = { l: 44, r: 12, t: 26, b: 30 };
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img" });
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const n = days.length, colW = iw / n;
  const x = (i) => m.l + colW * (i + 0.5);
  const y0 = yTicks[0], y1 = yTicks[yTicks.length - 1];
  const y = (v) => m.t + ih - ((v - y0) / (y1 - y0)) * ih;
  for (const t of yTicks) {
    svg.append(svgEl("line", { x1: m.l, x2: W - m.r, y1: y(t), y2: y(t), class: t === 0 && y0 < 0 ? "axis" : "grid" }));
    const lab = svgEl("text", { x: m.l - 8, y: y(t) + 4, "text-anchor": "end" }); lab.textContent = fmt(t, Number.isInteger(t) ? 0 : 1); svg.append(lab);
  }
  const ul = svgEl("text", { x: m.l - 8, y: 11, "text-anchor": "end" }); ul.textContent = unit; svg.append(ul);
  const every = Math.ceil(n / Math.max(1, Math.floor(iw / 70)));
  days.forEach((d, i) => {
    if (i % every) return;
    const t = svgEl("text", { x: x(i), y: H - 8, "text-anchor": "middle" }); t.textContent = dayLabel(d.date); svg.append(t);
  });
  svg.append(svgEl("line", { x1: m.l, x2: W - m.r, y1: m.t + ih, y2: m.t + ih, class: "axis" }));
  container.replaceChildren(svg);
  return { svg, x, y, colW, m, ih, W, H };
}

function addHitColumns(f, days, rowsFor) {
  const hover = svgEl("rect", { class: "hover-col", width: f.colW, height: f.ih, y: f.m.t, visibility: "hidden" });
  f.svg.insertBefore(hover, f.svg.firstChild.nextSibling);
  days.forEach((d, i) => {
    const r = svgEl("rect", { class: "hit", x: f.x(i) - f.colW / 2, y: f.m.t, width: f.colW, height: f.ih, tabindex: 0, "aria-label": dayLabel(d.date) });
    const on = (e) => { hover.setAttribute("x", f.x(i) - f.colW / 2); hover.setAttribute("visibility", "visible"); showTip(e, dayLabel(d.date), rowsFor(d)); };
    const off = () => { hover.setAttribute("visibility", "hidden"); hideTip(); };
    r.addEventListener("pointermove", on); r.addEventListener("focus", on);
    r.addEventListener("pointerleave", off); r.addEventListener("blur", off);
    f.svg.append(r);
  });
}

function renderTempChart(days) {
  const box = $("#chart-temp");
  const all = days.flatMap((d) => ["temp_max", "temp_min"].flatMap((v) => {
    const s = d.vars[v]; return s ? [s.low, s.high, ...Object.values(s.perModel)] : [];
  })).filter((v) => v != null);
  const f = frame(box, days, niceTicks(Math.min(...all), Math.max(...all), 6), "°C");
  for (const [v, color] of [["temp_min", cssVar("--tmin")], ["temp_max", cssVar("--tmax")]]) {
    const pts = days.map((d, i) => ({ i, s: d.vars[v] })).filter((p) => p.s);
    const top = pts.map((p) => `${f.x(p.i)},${f.y(p.s.high)}`), bot = pts.slice().reverse().map((p) => `${f.x(p.i)},${f.y(p.s.low)}`);
    f.svg.append(svgEl("polygon", { points: [...top, ...bot].join(" "), fill: color, "fill-opacity": cssVar("--band-opacity") || 0.14 }));
    const jit = Math.min(3, f.colW * 0.05);
    for (const p of pts) Object.values(p.s.perModel).forEach((val, k) => {
      f.svg.append(svgEl("circle", { cx: f.x(p.i) + ((k % 5) - 2) * jit, cy: f.y(val), r: 2.2, fill: cssVar("--model-dot"), "fill-opacity": 0.55 }));
    });
    f.svg.append(svgEl("polyline", { points: pts.map((p) => `${f.x(p.i)},${f.y(p.s.consensus)}`).join(" "), fill: "none", stroke: color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
    for (const p of pts) f.svg.append(svgEl("circle", { cx: f.x(p.i), cy: f.y(p.s.consensus), r: 4, fill: color, stroke: cssVar("--surface-1"), "stroke-width": 2 }));
  }
  addHitColumns(f, days, (d) => [
    [cssVar("--tmax"), `${fmt(d.vars.temp_max.consensus, 1)} °C`, `Tmax (${fmt(d.vars.temp_max.low, 1)}…${fmt(d.vars.temp_max.high, 1)})`],
    ...(d.vars.temp_min ? [[cssVar("--tmin"), `${fmt(d.vars.temp_min.consensus, 1)} °C`, `Tmin (${fmt(d.vars.temp_min.low, 1)}…${fmt(d.vars.temp_min.high, 1)})`]] : []),
    [null, `${d.vars.temp_max.nModels}`, "Modelle"],
    [null, d.conf, "Konfidenz"],
  ]);
}

function renderPrecipChart(days) {
  const box = $("#chart-precip");
  const maxV = Math.max(2, ...days.map((d) => d.vars.precip_sum?.high ?? 0));
  const f = frame(box, days, niceTicks(0, maxV, 4), "mm", 220);
  const color = cssVar("--precip"), bw = Math.min(24, f.colW * 0.5);
  days.forEach((d, i) => {
    const s = d.vars.precip_sum; if (!s) return;
    const yTop = f.y(s.consensus), yBase = f.y(0), h = Math.max(0, yBase - yTop);
    if (h > 0.5) {
      const r = Math.min(4, h);
      f.svg.append(svgEl("path", { fill: color, d: `M${f.x(i) - bw / 2},${yBase} V${yTop + r} Q${f.x(i) - bw / 2},${yTop} ${f.x(i) - bw / 2 + r},${yTop} H${f.x(i) + bw / 2 - r} Q${f.x(i) + bw / 2},${yTop} ${f.x(i) + bw / 2},${yTop + r} V${yBase} Z` }));
    }
    if (s.low != null) {
      const sx = f.x(i);
      f.svg.append(svgEl("line", { x1: sx, x2: sx, y1: f.y(s.low), y2: f.y(s.high), stroke: cssVar("--text-secondary"), "stroke-width": 1.5 }));
      for (const yy of [s.low, s.high]) f.svg.append(svgEl("line", { x1: sx - 5, x2: sx + 5, y1: f.y(yy), y2: f.y(yy), stroke: cssVar("--text-secondary"), "stroke-width": 1.5 }));
    }
    if (d.rainP != null && f.colW > 34) {
      const t = svgEl("text", { x: f.x(i), y: Math.min(f.y(s.high ?? s.consensus), yTop) - 6, "text-anchor": "middle" });
      t.textContent = `${Math.round(d.rainP * 100)} %`; f.svg.append(t);
    }
  });
  addHitColumns(f, days, (d) => [
    [color, `${fmt(d.vars.precip_sum?.consensus, 1)} mm`, `Konsens (${fmt(d.vars.precip_sum?.low, 1)}…${fmt(d.vars.precip_sum?.high, 1)})`],
    [null, d.rainP == null ? "–" : `${Math.round(d.rainP * 100)} %`, "Wahrscheinlichkeit ≥ 1 mm"],
  ]);
}

const roundedBar = (x, bw, yTop, yBase) => {
  const r = Math.min(4, Math.max(0, yBase - yTop));
  return `M${x - bw / 2},${yBase} V${yTop + r} Q${x - bw / 2},${yTop} ${x - bw / 2 + r},${yTop} H${x + bw / 2 - r} Q${x + bw / 2},${yTop} ${x + bw / 2},${yTop + r} V${yBase} Z`;
};

function renderSunChart(days) {
  const box = $("#chart-sun"), card = $("#card-sun");
  const has = days.some((d) => d.vars.sunshine_h?.consensus != null);
  card.hidden = !has;
  if (!has) return;
  const maxV = Math.max(2, ...days.map((d) => Math.max(d.daylight ?? 0, d.vars.sunshine_h?.high ?? 0)));
  const f = frame(box, days, niceTicks(0, maxV, 4), "h", 220);
  const color = cssVar("--sun"), track = cssVar("--grid"), bw = Math.min(24, f.colW * 0.5);
  days.forEach((d, i) => {
    const s = d.vars.sunshine_h; if (!s || s.consensus == null) return;
    const x = f.x(i), yBase = f.y(0);
    // Tageslänge als heller Hintergrundbalken: so viel Sonne wäre maximal möglich
    if (d.daylight != null) f.svg.append(svgEl("path", { fill: track, d: roundedBar(x, bw, f.y(d.daylight), yBase) }));
    if (yBase - f.y(s.consensus) > 0.5) f.svg.append(svgEl("path", { fill: color, d: roundedBar(x, bw, f.y(s.consensus), yBase) }));
    if (s.low != null) {
      f.svg.append(svgEl("line", { x1: x, x2: x, y1: f.y(s.low), y2: f.y(s.high), stroke: cssVar("--text-secondary"), "stroke-width": 1.5 }));
      for (const yy of [s.low, s.high]) f.svg.append(svgEl("line", { x1: x - 5, x2: x + 5, y1: f.y(yy), y2: f.y(yy), stroke: cssVar("--text-secondary"), "stroke-width": 1.5 }));
    }
    if (f.colW > 34) {
      const t = svgEl("text", { x, y: Math.min(f.y(s.high ?? s.consensus), f.y(d.daylight ?? 0)) - 6, "text-anchor": "middle" });
      t.textContent = `${fmt(s.consensus, 1)} h`; f.svg.append(t);
    }
  });
  addHitColumns(f, days, (d) => [
    [color, `${fmt(d.vars.sunshine_h?.consensus, 1)} h`, `Sonne (${fmt(d.vars.sunshine_h?.low, 1)}…${fmt(d.vars.sunshine_h?.high, 1)})`],
    ...(d.daylight != null ? [[track, `${fmt(d.daylight, 1)} h`, "Tageslänge"]] : []),
  ]);
}

// Jede Grafik für sich: ein Fehler in einer Grafik soll die anderen nicht verhindern.
function renderCharts(days) {
  for (const [fn, box] of [[renderTempChart, "#chart-temp"], [renderPrecipChart, "#chart-precip"], [renderSunChart, "#chart-sun"]]) {
    try { fn(days); }
    catch (e) { console.error(e); $(box).replaceChildren(el("p", { class: "meta" }, `Grafik konnte nicht gezeichnet werden: ${e.message}`)); }
  }
}

// ---------- Ablauf ----------
let lastDays = null;

async function run(query, days, preset) {
  const status = $("#status"), btn = $("#go");
  status.className = "status"; status.textContent = "Suche Ort …"; btn.disabled = true;
  $("#result").classList.add("loading"); $("#alternatives").replaceChildren();
  try {
    const { loc, others } = preset ? { loc: preset, others: [] } : await geocode(query);
    status.textContent = `Hole Vorhersagen für ${locLabel(loc)} …`;
    const { latitude: lat, longitude: lon } = loc;
    const tzReq = loc.timezone || "auto";
    const [models, metnoRaw, ...ens] = await Promise.all([
      fetchModels(lat, lon, days, tzReq),
      getJSON(METNO_URL, { lat: lat.toFixed(4), lon: lon.toFixed(4) }).catch((e) => ({ error: e.message })),
      ...Object.keys(ENSEMBLES).map((m) => fetchEnsemble(m, lat, lon, days, tzReq)),
    ]);
    const tz = tzReq === "auto" ? models.tz || "UTC" : tzReq;
    const metno = metnoRaw.error ? { model: "metno_locationforecast", kind: "det", daily: {}, codes: {}, error: metnoRaw.error } : parseMetno(metnoRaw, tz);
    const results = [...models.results, metno, ...ens];
    const dayList = consolidate(results).slice(0, days);
    if (!dayList.length) throw new Error("Keine Quelle lieferte Daten.");

    const okDet = results.filter((r) => r.kind === "det" && !r.error).length;
    const okEns = results.filter((r) => r.kind === "ens" && !r.error);
    const nMem = dayList[0].vars.temp_max.nMembers;
    $("#title").textContent = `Wetter für ${locLabel(loc)}`;
    $("#sources").textContent = `${okDet} Modelle, ${okEns.length} Ensembles (${nMem} Läufe) · ${lat.toFixed(2)}, ${lon.toFixed(2)} · Zeitzone ${tz}` +
      ` · Stand ${new Date().toLocaleString("de-CH", { dateStyle: "short", timeStyle: "short" })}`;
    renderSummary(dayList); renderDetail(dayList);
    $("#result").hidden = false; $("#result").classList.remove("loading");
    lastDays = dayList; renderCharts(dayList);
    status.textContent = "";
    currentLoc = loc; updateFavButton();

    if (others.length) {
      const alt = $("#alternatives");
      alt.append("Anderer Ort gemeint? ");
      for (const o of others) {
        const b = el("button", { type: "button" }, locLabel(o));
        b.addEventListener("click", () => submit(o));
        alt.append(b);
      }
    }
  } catch (e) {
    status.className = "status error"; status.textContent = e.message;
    $("#result").classList.remove("loading");
  } finally { btn.disabled = false; }
}

// preset = bekannter Ort (Favorit, Vorschlag) -> ohne neue Ortssuche laden
function submit(preset) {
  const days = +$("#tage").value;
  if (preset) $("#ort").value = preset.name;
  const q = $("#ort").value.trim();
  if (!q) return;
  const url = new URL(location.href);
  url.search = "";
  url.searchParams.set("ort", q); url.searchParams.set("tage", days);
  if (preset) { url.searchParams.set("lat", (+preset.latitude).toFixed(4)); url.searchParams.set("lon", (+preset.longitude).toFixed(4)); }
  history.replaceState(null, "", url);
  run(q, days, preset);
}

// ---------- Favoriten (im Browser gespeichert, pro Gerät) ----------
const FAV_KEY = "wetter-agent-favoriten";
let currentLoc = null;
const favKey = (l) => `${(+l.latitude).toFixed(3)},${(+l.longitude).toFixed(3)}`;
function loadFavs() {
  try { const v = JSON.parse(localStorage.getItem(FAV_KEY) || "[]"); return Array.isArray(v) ? v : []; }
  catch { return []; }
}
function saveFavs(favs) {
  try { localStorage.setItem(FAV_KEY, JSON.stringify(favs)); }
  catch { $("#status").textContent = "Favoriten können in diesem Browser nicht gespeichert werden (privates Surfen?)."; }
  renderFavs(); updateFavButton();
}
function toggleFav() {
  if (!currentLoc) return;
  const favs = loadFavs(), k = favKey(currentLoc), i = favs.findIndex((f) => favKey(f) === k);
  if (i >= 0) favs.splice(i, 1);
  else favs.push({ name: currentLoc.name, admin1: currentLoc.admin1 || "", country: currentLoc.country || "",
                   latitude: +currentLoc.latitude, longitude: +currentLoc.longitude, timezone: currentLoc.timezone || "auto" });
  saveFavs(favs);
}
function updateFavButton() {
  const btn = $("#fav-toggle");
  if (!currentLoc) { btn.hidden = true; return; }
  const on = loadFavs().some((f) => favKey(f) === favKey(currentLoc));
  btn.hidden = false;
  btn.textContent = on ? "★ Favorit" : "☆ Als Favorit speichern";
  btn.setAttribute("aria-pressed", on ? "true" : "false");
  btn.classList.toggle("on", on);
}
function renderFavs() {
  const box = $("#favorites"), favs = loadFavs();
  box.replaceChildren();
  box.hidden = !favs.length;
  if (!favs.length) return;
  box.append(el("span", { class: "fav-label" }, "Favoriten:"));
  favs.forEach((f, i) => {
    const chip = el("span", { class: "fav-chip" });
    const open = el("button", { type: "button", class: "fav-open", title: locLabel(f) }, f.name);
    open.addEventListener("click", () => submit(f));
    const del = el("button", { type: "button", class: "fav-del", "aria-label": `${f.name} aus Favoriten entfernen`, title: "Entfernen" }, "×");
    del.addEventListener("click", () => { const all = loadFavs(); all.splice(i, 1); saveFavs(all); });
    chip.append(open, del);
    box.append(chip);
  });
}
$("#fav-toggle").addEventListener("click", toggleFav);
renderFavs();

$("#form").addEventListener("submit", (e) => { e.preventDefault(); submit(); });
let resizeT; window.addEventListener("resize", () => { clearTimeout(resizeT); resizeT = setTimeout(() => { if (lastDays) renderCharts(lastDays); }, 150); });
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if (lastDays) renderCharts(lastDays); });

const params = new URLSearchParams(location.search);
if (params.get("tage")) $("#tage").value = params.get("tage");
if (params.get("ort") && params.get("lat") && params.get("lon")) {
  submit({ name: params.get("ort"), latitude: +params.get("lat"), longitude: +params.get("lon"), timezone: "auto" });
} else if (params.get("ort")) { $("#ort").value = params.get("ort"); submit(); }
