"use strict";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtUsd = (n) => {
  const num = Number(n);
  if (!Number.isFinite(num)) return "—";
  const sign = num < 0 ? "-" : "";
  return sign + "$" + Math.abs(num).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
};
const fmtPrice = (n) => {
  const num = Number(n);
  if (!Number.isFinite(num)) return "—";
  return num >= 100 ? num.toFixed(2) : num >= 10 ? num.toFixed(3) : num.toFixed(5);
};

let selectedSymbol = "EURUSD";
let selectedTimeframe = "M1";
let scannerFilter = "ALL";
let currentState = null;
let instruments = [];
let apiToken = localStorage.getItem("psg_api_token") || "";

function authHeaders() {
  const h = { "Content-Type": "application/json" };
  if (apiToken) h["Authorization"] = "Bearer " + apiToken;
  return h;
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    cache: "no-store",
    ...options,
    headers: { ...authHeaders(), ...(options.headers || {}) },
  });
  let data = {};
  try { data = await res.json(); } catch (_) {}
  if (!res.ok) {
    const err = new Error(data.error || data.reason || `HTTP ${res.status}`);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

function setFeedback(msg, kind = "") {
  const el = $("tradeFeedback");
  el.textContent = msg || "";
  el.className = "trade-feedback" + (kind ? " " + kind : "");
}

function updateConnection(online, liveFeed, bridgeState) {
  const dot = $("connDot");
  const txt = $("connText");
  const bars = $("signalBars");
  if (!online) {
    dot.className = "conn-dot offline";
    txt.textContent = "OFFLINE";
    bars.dataset.level = "0";
  } else if (liveFeed) {
    dot.className = "conn-dot online";
    txt.textContent = "LIVE FEED";
    bars.dataset.level = "4";
  } else if (bridgeState === "CONNECTED" || bridgeState === "WAITING_FOR_MARKET") {
    dot.className = "conn-dot warn";
    txt.textContent = "BRIDGE IDLE";
    bars.dataset.level = "2";
  } else {
    dot.className = "conn-dot warn";
    txt.textContent = "API ONLINE";
    bars.dataset.level = "1";
  }
}

function renderCandlestickChart(chart) {
  const wrap = $("chartWrap");
  const rsiWrap = $("rsiWrap");
  const items = chart?.items || [];
  const ind = chart?.indicators || {};
  $("chartMeta").textContent = `${selectedTimeframe} · ${selectedSymbol} · ${items.length} bars`;

  if (items.length < 2) {
    wrap.innerHTML = `<div class="empty-chart"><div class="empty-ring">◎</div><h3>Waiting for verified broker candles</h3><p>Need validated Pocket Option OHLC bars for ${esc(selectedSymbol)} (${esc(selectedTimeframe)}). No synthetic chart is displayed.</p></div>`;
    rsiWrap.innerHTML = "";
    $("lastPrice").textContent = "—";
    $("legEma9").textContent = "—";
    $("legEma21").textContent = "—";
    $("legEma50").textContent = "—";
    $("legRsi").textContent = "—";
    return;
  }

  const data = items.slice(-70);
  const offset = items.length - data.length;
  const e9 = (ind.ema9 || []).slice(offset);
  const e21 = (ind.ema21 || []).slice(offset);
  const e50 = (ind.ema50 || []).slice(offset);
  const rsi = (ind.rsi14 || []).slice(offset);

  const w = 920, h = 250, padT = 16, padB = 18, padL = 8, padR = 66;
  const highs = data.map((d) => Number(d.high));
  const lows = data.map((d) => Number(d.low));
  [...e9, ...e21, ...e50].forEach((v) => { if (v != null && Number.isFinite(v)) { highs.push(v); lows.push(v); } });
  const hi = Math.max(...highs), lo = Math.min(...lows);
  const range = (hi - lo) || 1e-6;
  const y = (v) => padT + ((hi - Number(v)) / range) * (h - padT - padB);
  const step = (w - padL - padR) / data.length;
  const bodyW = Math.max(3, Math.min(11, step * 0.62));

  const parts = [`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Candlestick chart with EMA 9, 21, and 50">`];
  for (let i = 0; i < 5; i++) {
    const yy = padT + (i * (h - padT - padB)) / 4;
    const price = hi - (i * range) / 4;
    parts.push(`<line x1="${padL}" y1="${yy}" x2="${w - padR}" y2="${yy}" stroke="#162033" stroke-width="1"/>`);
    parts.push(`<text x="${w - padR + 6}" y="${yy + 3}" fill="#64748b" font-size="10">${esc(fmtPrice(price))}</text>`);
  }

  data.forEach((c, i) => {
    const cx = padL + i * step + step / 2;
    const open = Number(c.open), close = Number(c.close);
    const up = close >= open;
    const col = up ? "#10b981" : "#ef4444";
    const yo = y(open), yc = y(close);
    parts.push(`<line x1="${cx}" y1="${y(c.high)}" x2="${cx}" y2="${y(c.low)}" stroke="${col}" stroke-width="1.4"/>`);
    parts.push(`<rect x="${cx - bodyW / 2}" y="${Math.min(yo, yc)}" width="${bodyW}" height="${Math.max(2, Math.abs(yc - yo))}" rx="1" fill="${col}"/>`);
  });

  const drawLine = (arr, color) => {
    const pts = [];
    arr.forEach((v, i) => {
      if (v != null && Number.isFinite(v)) {
        const cx = padL + i * step + step / 2;
        pts.push(`${cx.toFixed(1)},${y(v).toFixed(1)}`);
      }
    });
    if (pts.length > 1) parts.push(`<polyline fill="none" stroke="${color}" stroke-width="1.6" points="${pts.join(" ")}"/>`);
  };
  drawLine(e50, "#a855f7");
  drawLine(e21, "#f59e0b");
  drawLine(e9, "#38bdf8");

  const lastC = Number(data[data.length - 1].close);
  const ly = y(lastC);
  parts.push(`<line x1="${padL}" y1="${ly}" x2="${w - padR}" y2="${ly}" stroke="#3b82f6" stroke-dasharray="4 3" stroke-width="1"/>`);
  parts.push(`<rect x="${w - padR + 2}" y="${ly - 9}" width="60" height="18" rx="4" fill="#3b82f6"/>`);
  parts.push(`<text x="${w - padR + 6}" y="${ly + 3}" fill="#fff" font-size="10" font-weight="700">${esc(fmtPrice(lastC))}</text>`);
  parts.push(`</svg>`);
  wrap.innerHTML = parts.join("");

  $("lastPrice").textContent = fmtPrice(lastC);
  const lastVal = (a) => [...a].reverse().find((x) => x != null);
  $("legEma9").textContent = fmtPrice(lastVal(e9));
  $("legEma21").textContent = fmtPrice(lastVal(e21));
  $("legEma50").textContent = fmtPrice(lastVal(e50));
  const lastRsi = lastVal(rsi);
  $("legRsi").textContent = lastRsi != null ? Number(lastRsi).toFixed(1) : "—";

  // RSI 14 Sub-Chart
  const rh = 72;
  const ry = (v) => 8 + ((100 - Math.max(0, Math.min(100, v))) / 100) * (rh - 16);
  const rParts = [`<svg viewBox="0 0 ${w} ${rh}" role="img" aria-label="RSI 14 sub-chart">`];
  [30, 50, 70].forEach((lvl) => {
    const yy = ry(lvl);
    const col = lvl === 50 ? "#1e293b" : "#334155";
    rParts.push(`<line x1="${padL}" y1="${yy}" x2="${w - padR}" y2="${yy}" stroke="${col}" stroke-dasharray="${lvl === 50 ? "2 2" : "4 3"}"/>`);
    rParts.push(`<text x="${w - padR + 6}" y="${yy + 3}" fill="#64748b" font-size="9">${lvl}</text>`);
  });
  const rPts = [];
  rsi.forEach((v, i) => {
    if (v != null && Number.isFinite(v)) {
      const cx = padL + i * step + step / 2;
      rPts.push(`${cx.toFixed(1)},${ry(v).toFixed(1)}`);
    }
  });
  if (rPts.length > 1) rParts.push(`<polyline fill="none" stroke="#38bdf8" stroke-width="1.6" points="${rPts.join(" ")}"/>`);
  rParts.push(`<text x="${padL + 6}" y="14" fill="#94a3b8" font-size="9" font-weight="700">RSI (14)</text>`);
  rParts.push(`</svg>`);
  rsiWrap.innerHTML = rParts.join("");
}

function renderDashboard(payload) {
  const s = payload.summary || {};
  const m = s.metrics || {};
  const ws = payload.ws || {};
  const bridge = payload.bridge || {};
  const analysis = payload.analysis || {};
  const ai = analysis.ai || {};
  currentState = s;

  updateConnection(true, Boolean(s.feed_live), ws.state || bridge.state);

  // Account Stats (B)
  $("statBalance").textContent = fmtUsd(s.demo_balance);
  $("statModeBadge").textContent = s.mode === "LIVE" ? "LIVE MODE" : "DEMO LEDGER";
  const dp = Number(m.daily_pnl || 0);
  const dpEl = $("statTodayProfit");
  dpEl.textContent = (dp >= 0 ? "+" : "") + fmtUsd(dp);
  dpEl.className = "kpi-val num " + (dp > 0 ? "pos" : dp < 0 ? "neg" : "");
  $("statDailyTrades").textContent = `${m.daily_trades || 0} trades today`;
  $("statWinRate").textContent = m.win_rate != null ? `${Number(m.win_rate).toFixed(1)}%` : "—";
  $("statWL").textContent = `${m.wins || 0}W · ${m.losses || 0}L`;
  $("statTotalTrades").textContent = String(m.total_trades || 0);
  const freshness = (ws.data_freshness && ws.data_freshness !== "NO_DATA") ? ws.data_freshness : (s.data_freshness || "NO_DATA");
  $("statFeedHint").textContent = s.feed_live ? `${freshness} · ${ws.verified_against_chart ? "Verified" : "Unverified"}` : "Awaiting feed";

  // Halt / Auth-Expired Banner
  const stopped = Boolean(s.emergency_stopped);
  const authExpired = Boolean(ws.auth_expired);
  const banner = $("haltBanner");
  if (authExpired || stopped || s.halt_reason) {
    banner.classList.remove("hidden");
    $("haltBannerText").textContent = authExpired
      ? "Pocket Option session (SSID) expired — trading stopped. Open Settings to supply a fresh authorized session."
      : (s.halt_reason || "Trading halted by risk/emergency control.");
    $("bannerResetStopBtn").classList.toggle("hidden", !stopped || authExpired);
  } else {
    banner.classList.add("hidden");
  }

  // Chart (C) + Live SSID Feed Telemetry
  renderCandlestickChart(payload.chart);
  const wsStateLabel = (ws.state || "SSID_NOT_CONFIGURED").replaceAll("_", " ");
  $("wsStatusText").textContent = wsStateLabel;
  const lastCandleTs = ws.last_candle_at || s.last_candle_at;
  $("lastCandleText").textContent = lastCandleTs ? new Date(Number(lastCandleTs) * 1000).toLocaleTimeString() : "—";
  const freshEl = $("freshnessText");
  freshEl.textContent = freshness.replaceAll("_", " ");
  freshEl.className = "fresh-badge " + freshness.toLowerCase().replaceAll("_", "-");
  $("chartVerifyText").textContent = ws.verified_against_chart ? "VERIFIED" : "UNVERIFIED";
  $("chartVerifyText").style.color = ws.verified_against_chart ? "#10b981" : "#f59e0b";
  const feedAge = ws.feed_age_seconds != null ? ws.feed_age_seconds : s.feed_age_seconds;
  $("feedAgeText").textContent = feedAge != null ? `${feedAge}s` : "—";
  $("updatedAtText").textContent = new Date().toLocaleTimeString();

  const ssidHint = $("ssidStatusHint");
  if (ssidHint) {
    ssidHint.textContent = `Status: ${wsStateLabel} · Configured: ${ws.ssid_configured ? "YES (encrypted)" : "NO"} · Reconnects: ${ws.reconnect_count || 0}`;
  }

  // AI Analysis Panel (D)
  const rec = (ai.recommendation || "WAIT").toUpperCase();
  const recPill = $("aiRecPill");
  recPill.textContent = rec;
  recPill.className = "rec-pill " + rec.toLowerCase();
  const aiConf = Number(ai.ai_confidence || 0);
  $("aiConfidenceVal").textContent = `${aiConf.toFixed(1)}%`;
  $("aiConfidenceFill").style.width = `${Math.max(0, Math.min(100, aiConf))}%`;
  $("aiRegimeBadge").textContent = (ai.regime || "WAITING").replaceAll("_", " ");
  $("aiTrend").textContent = ai.trend || "Unavailable";
  $("aiMomentum").textContent = ai.momentum || "Unavailable";
  $("aiRsi").textContent = ai.rsi != null ? Number(ai.rsi).toFixed(2) : "—";
  $("aiMacd").textContent = ai.macd_label || (ai.macd != null ? Number(ai.macd).toFixed(5) : "—");
  $("aiVolatility").textContent = ai.volatility || "Unavailable";
  const cVotes = Number(ai.call_votes || 0), pVotes = Number(ai.put_votes || 0);
  $("aiVotes").textContent = analysis.data_status === "VALIDATED" ? `${cVotes}C / ${pVotes}P` : "—";
  $("aiAgreementText").textContent = `${Number(ai.agreement_pct || 0).toFixed(1)}% strategy agreement`;
  $("aiExplanation").textContent = ai.explanation || analysis.reason || "Waiting for verified candle data.";

  // Controls (E) & Stop (F)
  $("modeDemoBtn").className = "mode-btn" + (s.mode === "DEMO" ? " active" : "");
  $("modeLiveBtn").className = "mode-btn" + (s.mode === "LIVE" ? " live-active" : " live-locked");
  const autoOn = Boolean(s.auto_trading);
  $("autoTradeSwitch").setAttribute("aria-pressed", String(autoOn));
  $("autoTradeLabel").textContent = autoOn ? "ON" : "OFF";
  if (document.activeElement !== $("tradeAmountInput")) $("tradeAmountInput").value = s.trade_amount ?? 10;
  if (document.activeElement !== $("expirySelect")) $("expirySelect").value = String(s.expiry_seconds || 60);
  $("emergencyStopBtn").classList.toggle("stopped", stopped);
  $("emergencyStopLabel").textContent = stopped ? "RESET STOP" : "EMERGENCY STOP";

  // Performance (G)
  $("perfProfit").textContent = fmtUsd(m.total_profit || 0);
  $("perfLoss").textContent = fmtUsd(m.total_loss || 0);
  $("perfDrawdown").textContent = `${Number(m.drawdown_pct || 0).toFixed(2)}%`;
  const net = Number(m.net_result || 0);
  const netEl = $("perfNet");
  netEl.textContent = (net >= 0 ? "+" : "") + fmtUsd(net);
  netEl.className = "num " + (net > 0 ? "pos" : net < 0 ? "neg" : "");
  $("perfLatency").textContent = m.total_trades ? `Avg latency: ${Number(m.avg_latency_ms || 0).toFixed(2)} ms` : "Avg latency: —";

  // Render Strategy Votes in Signals Tab
  const votes = analysis.votes || [];
  if (votes.length) {
    $("strategyVotesGrid").innerHTML = votes.map((v) => `
      <div class="vote-card">
        <div class="vote-card-top">
          <b>${esc(v.strategy)}</b>
          <span class="vote-pill ${esc(v.side)}">${esc(v.side)}</span>
        </div>
        <small class="muted">${esc(v.reason)}</small>
        <small class="muted">Weight: ${Number(v.weight).toFixed(1)}</small>
      </div>
    `).join("");
  } else {
    $("strategyVotesGrid").innerHTML = `<p class="muted">${esc(analysis.reason || "Waiting for validated candles.")}</p>`;
  }
}

async function loadInstruments() {
  try {
    const data = await api("/api/instruments");
    instruments = data.items || [];
    const sel = $("pairSelect");
    const realOpts = instruments.filter((x) => x.market_type === "REAL").map((x) => `<option value="${esc(x.symbol)}">${esc(x.display_name)}</option>`).join("");
    const otcOpts = instruments.filter((x) => x.market_type === "OTC").map((x) => `<option value="${esc(x.symbol)}">${esc(x.display_name)}</option>`).join("");
    sel.innerHTML = `<optgroup label="REAL MARKETS">${realOpts}</optgroup><optgroup label="OTC MARKETS">${otcOpts}</optgroup>`;
    sel.value = selectedSymbol;
    $("marketTypeBadge").textContent = selectedSymbol.toLowerCase().includes("otc") ? "OTC" : "REAL";
  } catch (e) {
    console.warn("Instruments load failed:", e);
  }
}

async function loadDashboard() {
  try {
    const data = await api(`/api/dashboard?symbol=${encodeURIComponent(selectedSymbol)}&timeframe=${encodeURIComponent(selectedTimeframe)}`);
    renderDashboard(data);
  } catch (e) {
    updateConnection(false, false, "OFFLINE");
    setFeedback(`Backend unreachable: ${e.message}`, "err");
  }
}

async function loadScanner() {
  try {
    const data = await api("/api/scanner");
    const all = data.items || [];
    const filtered = scannerFilter === "ALL" ? all : all.filter((x) => x.market_type === scannerFilter);
    $("scannerSummary").textContent = `${data.validated_pairs}/${data.total_pairs} pairs live · ${data.real_pairs} REAL · ${data.otc_pairs} OTC`;
    $("scannerGrid").innerHTML = filtered.map((x) => `
      <button type="button" class="scan-card" data-symbol="${esc(x.symbol)}">
        <strong>${esc(x.display_name || x.symbol)}</strong>
        <small>${esc(x.market_type)} · ${Number(x.candle_count)} bars · ${Number(x.default_payout || 80)}% payout</small>
        <span class="scan-sig ${x.signal === "CALL" ? "pos" : x.signal === "PUT" ? "neg" : ""}">${esc(x.signal)}</span>
        <small>${esc(x.scan_status === "SCANNED_VALIDATED" ? `AI ${Number(x.ai_confidence || 0).toFixed(0)}%` : "Awaiting feed")}</small>
      </button>
    `).join("");
    document.querySelectorAll(".scan-card").forEach((btn) => {
      btn.addEventListener("click", () => selectPair(btn.dataset.symbol, true));
    });
  } catch (e) {
    $("scannerSummary").textContent = e.message;
  }
}

async function loadHistory() {
  try {
    const [tr, sg] = await Promise.all([api("/api/trades"), api("/api/history")]);
    const tItems = tr.items || [];
    $("tradesTableWrap").innerHTML = tItems.length ? `
      <table><thead><tr><th>#</th><th>Mode</th><th>Pair</th><th>Dir</th><th>Amt</th><th>Entry</th><th>Exit</th><th>P&amp;L</th><th>Status</th><th>Src</th></tr></thead>
      <tbody>${tItems.map((t) => {
        const pnl = Number(t.pnl || 0);
        return `<tr>
          <td class="num">${t.id}</td>
          <td>${esc(t.mode)}</td>
          <td><b>${esc(t.symbol)}</b></td>
          <td class="${t.direction === "CALL" ? "pos" : "neg"}"><b>${esc(t.direction)}</b></td>
          <td class="num">${fmtUsd(t.amount)}</td>
          <td class="num">${fmtPrice(t.entry_price)}</td>
          <td class="num">${t.exit_price != null ? fmtPrice(t.exit_price) : "—"}</td>
          <td class="num ${pnl > 0 ? "pos" : pnl < 0 ? "neg" : ""}">${t.status === "SETTLED" ? (pnl >= 0 ? "+" : "") + fmtUsd(pnl) : "—"}</td>
          <td>${esc(t.outcome || t.status)}</td>
          <td>${esc(t.source)}</td>
        </tr>`;
      }).join("")}</tbody></table>` : "No executed trades yet.";

    const sItems = sg.items || [];
    $("signalsTableWrap").innerHTML = sItems.length ? `
      <table><thead><tr><th>Pair</th><th>Dir</th><th>TF</th><th>Conf</th><th>Status</th><th>Outcome</th></tr></thead>
      <tbody>${sItems.map((s) => `<tr>
        <td><b>${esc(s.symbol)}</b></td>
        <td class="${s.direction === "CALL" ? "pos" : s.direction === "PUT" ? "neg" : ""}">${esc(s.direction)}</td>
        <td>${esc(s.timeframe)}</td>
        <td class="num">${Number(s.confidence).toFixed(1)}%</td>
        <td>${esc(s.status)}</td>
        <td>${esc(s.outcome || "Pending")}</td>
      </tr>`).join("")}</tbody></table>` : "No verified signals recorded yet.";
  } catch (e) {
    $("tradesTableWrap").textContent = e.message;
  }
}

async function loadAnalytics() {
  try {
    const ai = await api(`/api/ai/analysis?symbol=${encodeURIComponent(selectedSymbol)}&timeframe=${encodeURIComponent(selectedTimeframe)}`);
    const recs = ai.recommendations || [];
    $("aiRecsList").innerHTML = recs.map((r) => `
      <div class="rec-item">
        <b>[${esc(r.priority)}] ${esc(r.parameter)}</b>
        <p style="margin:4px 0 2px;font-size:12px;">${esc(r.suggestion)}</p>
        <small class="muted">${esc(r.evidence)}</small>
      </div>
    `).join("");
  } catch (e) {
    $("aiRecsList").textContent = e.message;
  }
}

async function loadRisk() {
  try {
    const d = await api("/api/risk");
    const cfg = d.config || {};
    const form = $("riskForm");
    Object.entries(cfg).forEach(([k, v]) => {
      const field = form.elements[k];
      if (!field) return;
      if (field.type === "checkbox") field.checked = Boolean(v);
      else field.value = v;
    });
  } catch (e) {
    $("riskSaveMsg").textContent = e.message;
  }
}

async function loadMore() {
  try {
    const [st, hl, lg] = await Promise.all([api("/api/strategies"), api("/api/health"), api("/api/logs")]);
    const list = st.strategies || [];
    $("strategyManagerList").innerHTML = list.map((s) => `
      <div class="strat-row">
        <div>
          <label style="display:flex;align-items:center;gap:7px;font-size:12px;font-weight:700;cursor:pointer;">
            <input type="checkbox" data-strat-toggle="${esc(s.id)}" ${s.enabled ? "checked" : ""}>
            ${esc(s.name)}
          </label>
        </div>
        <input type="number" step="0.1" min="0" max="5" value="${Number(s.weight).toFixed(1)}" data-strat-weight="${esc(s.id)}" aria-label="${esc(s.name)} weight">
      </div>
    `).join("");
    document.querySelectorAll("[data-strat-toggle]").forEach((cb) => {
      cb.addEventListener("change", () => api("/api/strategies", { method: "POST", body: JSON.stringify({ id: cb.dataset.stratToggle, enabled: cb.checked }) }).then(loadDashboard).catch((e) => setFeedback(e.message, "err")));
    });
    document.querySelectorAll("[data-strat-weight]").forEach((inp) => {
      inp.addEventListener("change", () => api("/api/strategies", { method: "POST", body: JSON.stringify({ id: inp.dataset.stratWeight, weight: Number(inp.value) }) }).then(loadDashboard).catch((e) => setFeedback(e.message, "err")));
    });

    $("systemVersion").textContent = `v${hl.version || "2.0.0"}`;
    $("healthGrid").innerHTML = Object.entries(hl.modules || {}).map(([k, v]) => `
      <div class="health-cell"><span>${esc(k.replaceAll("_", " "))}</span><b>${esc(v)}</b></div>
    `).join("");

    const logs = lg.items || [];
    $("logsTableWrap").innerHTML = logs.length ? `
      <table><thead><tr><th>Level</th><th>Event</th><th>Detail</th><th>Latency</th></tr></thead>
      <tbody>${logs.slice(0, 40).map((l) => `<tr>
        <td>${esc(l.level)}</td><td><b>${esc(l.event)}</b></td><td>${esc(l.detail)}</td><td class="num">${l.latency_ms != null ? Number(l.latency_ms).toFixed(2) + "ms" : "—"}</td>
      </tr>`).join("")}</tbody></table>` : "No execution logs yet.";
  } catch (e) {
    $("healthGrid").textContent = e.message;
  }
}

async function selectPair(symbol, switchToDash = false) {
  selectedSymbol = symbol;
  $("pairSelect").value = symbol;
  $("marketTypeBadge").textContent = symbol.toLowerCase().includes("otc") ? "OTC" : "REAL";
  try {
    await api("/api/bridge/select", { method: "POST", body: JSON.stringify({ symbol, timeframe: selectedTimeframe }) });
  } catch (e) {
    setFeedback(e.message, "err");
  }
  if (switchToDash) activateTab("dashboard");
  await loadDashboard();
}

function activateTab(target) {
  document.querySelectorAll(".tab-view").forEach((s) => s.classList.toggle("active", s.dataset.tab === target));
  document.querySelectorAll(".nav-btn").forEach((b) => {
    const active = b.dataset.target === target;
    b.classList.toggle("active", active);
    if (active) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  if (target === "signals") loadScanner();
  if (target === "history") loadHistory();
  if (target === "analytics") loadAnalytics();
  if (target === "risk") loadRisk();
  if (target === "more") loadMore();
}

async function executeTrade(direction) {
  const amt = Number($("tradeAmountInput").value || 10);
  const exp = Number($("expirySelect").value || 60);
  const btn = direction === "CALL" ? $("callBtn") : $("putBtn");
  btn.disabled = true;
  setFeedback(`Submitting ${direction} ${selectedSymbol} ($${amt.toFixed(2)}, ${exp}s)…`);
  try {
    const res = await api("/api/trade", {
      method: "POST",
      body: JSON.stringify({ symbol: selectedSymbol, direction, amount: amt, expiry_seconds: exp }),
    });
    const t = res.trade;
    setFeedback(`Executed ${t.mode} ${t.direction} #${t.id} on ${t.symbol} @ ${fmtPrice(t.entry_price)} (${t.latency_ms}ms)`, "ok");
    await loadDashboard();
  } catch (e) {
    setFeedback(e.message, "err");
  } finally {
    btn.disabled = false;
  }
}

function wireEvents() {
  document.querySelectorAll(".nav-btn").forEach((b) => b.addEventListener("click", () => activateTab(b.dataset.target)));
  $("pairSelect").addEventListener("change", (e) => selectPair(e.target.value));
  document.querySelectorAll(".tf-btn").forEach((b) => b.addEventListener("click", async () => {
    selectedTimeframe = b.dataset.tf;
    document.querySelectorAll(".tf-btn").forEach((x) => x.classList.toggle("active", x === b));
    await api("/api/controls", { method: "POST", body: JSON.stringify({ selected_timeframe: selectedTimeframe }) }).catch(() => {});
    await loadDashboard();
  }));

  $("callBtn").addEventListener("click", () => executeTrade("CALL"));
  $("putBtn").addEventListener("click", () => executeTrade("PUT"));
  $("emergencyStopBtn").addEventListener("click", async () => {
    const stopped = Boolean(currentState?.emergency_stopped);
    try {
      await api(stopped ? "/api/emergency-stop/reset" : "/api/emergency-stop", { method: "POST", body: "{}" });
      setFeedback(stopped ? "Emergency Stop cleared. Auto trading remains OFF." : "EMERGENCY STOP ACTIVATED. All auto trading halted.", stopped ? "ok" : "err");
      await loadDashboard();
    } catch (e) { setFeedback(e.message, "err"); }
  });
  $("bannerResetStopBtn").addEventListener("click", async () => {
    await api("/api/emergency-stop/reset", { method: "POST", body: "{}" }).catch(() => {});
    await loadDashboard();
  });

  $("autoTradeSwitch").addEventListener("click", async () => {
    const next = !Boolean(currentState?.auto_trading);
    try {
      await api("/api/controls", { method: "POST", body: JSON.stringify({ auto_trading: next }) });
      setFeedback(`Auto trading turned ${next ? "ON" : "OFF"}.`, next ? "ok" : "");
      await loadDashboard();
    } catch (e) { setFeedback(e.message, "err"); }
  });

  $("modeDemoBtn").addEventListener("click", async () => {
    await api("/api/controls", { method: "POST", body: JSON.stringify({ mode: "DEMO" }) }).catch((e) => setFeedback(e.message, "err"));
    await loadDashboard();
  });
  $("modeLiveBtn").addEventListener("click", async () => {
    try {
      await api("/api/controls", { method: "POST", body: JSON.stringify({ mode: "LIVE", live_confirm: false }) });
    } catch (e) {
      setFeedback(e.message, "err");
    }
  });

  $("tradeAmountInput").addEventListener("change", (e) => {
    api("/api/controls", { method: "POST", body: JSON.stringify({ trade_amount: Number(e.target.value) }) }).catch((err) => setFeedback(err.message, "err"));
  });
  $("expirySelect").addEventListener("change", (e) => {
    api("/api/controls", { method: "POST", body: JSON.stringify({ expiry_seconds: Number(e.target.value) }) }).catch((err) => setFeedback(err.message, "err"));
  });

  $("refreshSignalBtn").addEventListener("click", loadDashboard);
  $("refreshTradesBtn").addEventListener("click", loadHistory);
  document.querySelectorAll("[data-scan-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      scannerFilter = btn.dataset.scanFilter;
      document.querySelectorAll("[data-scan-filter]").forEach((x) => x.classList.toggle("active", x === btn));
      loadScanner();
    });
  });

  $("runBacktestBtn").addEventListener("click", async () => {
    const btn = $("runBacktestBtn");
    btn.disabled = true;
    btn.textContent = "Running…";
    try {
      const r = await api("/api/backtest", { method: "POST", body: JSON.stringify({ symbol: selectedSymbol }) });
      $("btTotal").textContent = String(r.total);
      $("btWinRate").textContent = r.win_rate != null ? `${r.win_rate}%` : "—";
      $("btExpectancy").textContent = `${Number(r.expectancy).toFixed(4)}u`;
      $("btDrawdown").textContent = `${Number(r.max_drawdown).toFixed(2)}u`;
      $("btSplit").innerHTML = `<span>In-Sample WR: <b>${r.in_sample?.win_rate ?? "—"}%</b> (${r.in_sample?.total || 0})</span><span>Out-of-Sample WR: <b>${r.out_of_sample?.win_rate ?? "—"}%</b> (${r.out_of_sample?.total || 0})</span><span>Profit Factor: <b>${r.profit_factor ?? "—"}</b></span>`;
      $("btStatus").textContent = `Walk-forward complete on ${r.candles_tested} candles (${r.data_source}). Past performance does not guarantee future results.`;
      renderEquityCurve(r.equity_curve || []);
      await loadAnalytics();
    } catch (e) {
      $("btStatus").textContent = e.message;
    } finally {
      btn.disabled = false;
      btn.textContent = "Run Backtest";
    }
  });

  $("riskForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.target;
    const payload = {};
    for (const el of form.elements) {
      if (!el.name) continue;
      payload[el.name] = el.type === "checkbox" ? el.checked : Number(el.value);
    }
    try {
      await api("/api/risk", { method: "POST", body: JSON.stringify(payload) });
      $("riskSaveMsg").textContent = "Saved.";
      setTimeout(() => { $("riskSaveMsg").textContent = ""; }, 2500);
    } catch (err) { $("riskSaveMsg").textContent = err.message; }
  });

  $("testNotifBtn").addEventListener("click", async () => {
    await api("/api/notifications/test", { method: "POST", body: "{}" }).catch(() => {});
    setFeedback("Test alert queued.", "ok");
  });

  // Settings Dialog
  const dlg = $("settingsDialog");
  $("openSettingsBtn").addEventListener("click", () => {
    $("apiKeyInput").value = apiToken;
    $("minConfInput").value = currentState?.min_confidence ?? 65;
    $("minVotesInput").value = currentState?.min_confirmations ?? 3;
    dlg.showModal();
  });
  $("saveSettingsBtn").addEventListener("click", async () => {
    apiToken = $("apiKeyInput").value.trim();
    if (apiToken) localStorage.setItem("psg_api_token", apiToken);
    else localStorage.removeItem("psg_api_token");
    try {
      await api("/api/controls", {
        method: "POST",
        body: JSON.stringify({ min_confidence: Number($("minConfInput").value), min_confirmations: Number($("minVotesInput").value) }),
      });
      $("settingsFeedback").textContent = "Settings saved.";
      await loadDashboard();
      setTimeout(() => dlg.close(), 500);
    } catch (e) { $("settingsFeedback").textContent = e.message; }
  });
  $("resetDemoBtn").addEventListener("click", async () => {
    try {
      await api("/api/demo/reset", { method: "POST", body: JSON.stringify({ balance: Number($("demoResetAmount").value || 10000) }) });
      $("settingsFeedback").textContent = "Virtual DEMO balance reset.";
      await loadDashboard();
    } catch (e) { $("settingsFeedback").textContent = e.message; }
  });

  // Server-side encrypted SSID WebSocket controls (never stored in browser storage)
  $("saveSsidBtn").addEventListener("click", async () => {
    const ssid = $("ssidInput").value.trim();
    const wsUrl = $("wsUrlInput").value.trim();
    if (!ssid) {
      $("ssidStatusHint").textContent = "Paste an authorized Pocket Option SSID first.";
      return;
    }
    try {
      const res = await api("/api/ws/ssid", {
        method: "POST",
        body: JSON.stringify({ ssid, ws_url: wsUrl || undefined, connect: true }),
      });
      $("ssidInput").value = ""; // Clear immediately from DOM
      $("ssidStatusHint").textContent = `Stored encrypted server-side. State: ${(res.ws?.state || "CONNECTING").replaceAll("_", " ")}`;
      await loadDashboard();
    } catch (e) {
      $("ssidInput").value = "";
      $("ssidStatusHint").textContent = e.message;
    }
  });
  $("disconnectWsBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/ws/disconnect", { method: "POST", body: "{}" });
      $("ssidStatusHint").textContent = `Disconnected (${res.ws?.state || "DISCONNECTED"}).`;
      await loadDashboard();
    } catch (e) { $("ssidStatusHint").textContent = e.message; }
  });
  $("clearSsidBtn").addEventListener("click", async () => {
    try {
      await api("/api/ws/ssid", { method: "DELETE" });
      $("ssidInput").value = "";
      $("ssidStatusHint").textContent = "Encrypted SSID removed from server vault.";
      await loadDashboard();
    } catch (e) { $("ssidStatusHint").textContent = e.message; }
  });
  $("verifyChartBtn").addEventListener("click", async () => {
    const val = Number($("verifyChartPriceInput").value);
    if (!Number.isFinite(val) || val <= 0) {
      $("verifyChartHint").textContent = "Enter the positive price currently shown on your Pocket Option chart.";
      return;
    }
    try {
      const res = await api("/api/ws/verify-chart", {
        method: "POST",
        body: JSON.stringify({ symbol: selectedSymbol, chart_price: val, tolerance_pct: 0.25 }),
      });
      $("verifyChartHint").textContent = `${res.verified ? "VERIFIED" : "MISMATCH"}: incoming=${res.incoming_price}, chart=${res.chart_price}, diff=${res.diff_pct}%`;
      await loadDashboard();
    } catch (e) {
      $("verifyChartHint").textContent = e.message;
    }
  });
}

function renderEquityCurve(curve) {
  const wrap = $("equityChartWrap");
  if (curve.length < 2) { wrap.innerHTML = ""; return; }
  const w = 800, h = 140, pad = 14;
  const vals = curve.map((c) => Number(c.equity));
  const hi = Math.max(...vals, 0), lo = Math.min(...vals, 0), r = (hi - lo) || 1;
  const y = (v) => pad + ((hi - v) / r) * (h - pad * 2);
  const pts = vals.map((v, i) => `${(pad + (i / (vals.length - 1)) * (w - pad * 2)).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const col = vals[vals.length - 1] >= 0 ? "#10b981" : "#ef4444";
  wrap.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Equity curve"><line x1="${pad}" y1="${y(0)}" x2="${w - pad}" y2="${y(0)}" stroke="#334155" stroke-dasharray="4 3"/><polyline fill="none" stroke="${col}" stroke-width="2" points="${pts}"/></svg>`;
}

(async function boot() {
  wireEvents();
  await loadInstruments();
  await loadDashboard();
  setInterval(loadDashboard, 5000);
})();
