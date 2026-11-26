/* PocketSignalG: signal-only dashboard. Never invent market data. */
const $ = id => document.getElementById(id);
let busy = false;

function showUnavailable(message) {
  $("statusText").textContent = "LIVE DATA UNAVAILABLE";
  $("statusDot").className = "dot red";
  $("sideStatus").textContent = "Awaiting verified feed";
  $("signalState").innerHTML = '<span class="wait-icon">—</span><strong>WAIT</strong><small>Signal generation is blocked</small>';
  $("emaState").textContent = "No verified data";
  $("rsiState").textContent = "No verified data";
  $("lastPrice").textContent = "—";
  $("updatedAt").textContent = "—";
  $("sourceName").textContent = "Pocket Option browser bridge";
  $("feedMessage").textContent = message || "No verified 1-minute feed is connected.";
}

function showSignal(data) {
  const validated = data.data_status === "VALIDATED";
  $("statusText").textContent = validated ? "DATA VALIDATED" : "LIVE DATA UNAVAILABLE";
  $("statusDot").className = validated ? "dot green" : "dot red";
  $("sideStatus").textContent = validated ? "Validated" : "Awaiting verified feed";
  const safeSignal = validated && ["CALL", "PUT", "WAIT"].includes(data.signal) ? data.signal : "WAIT";
  $("signalState").innerHTML = '<span class="wait-icon">—</span><strong>' + safeSignal + '</strong><small>' + String(data.reason || "No signal reason supplied.") + '</small>';
  $("emaState").textContent = validated ? (data.ema_trend || "Unavailable") : "No verified data";
  $("rsiState").textContent = validated && data.rsi_value != null ? String(data.rsi_value) : "No verified data";
  $("sourceName").textContent = data.provider || "Pocket Option browser bridge";
  $("feedMessage").textContent = data.reason || "Feed status unavailable.";
  $("updatedAt").textContent = data.received_at ? new Date(data.received_at * 1000).toLocaleTimeString() : "—";
  $("lastPrice").textContent = "—";
}

async function checkHealth() {
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    const health = await response.json();
    showUnavailable(health.message);
  } catch {
    showUnavailable("Cannot reach local API. Confirm server.py is running.");
  }
}

$("pair").addEventListener("change", event => {
  $("marketName").textContent = event.target.options[event.target.selectedIndex].text;
});

$("testFeed").addEventListener("click", async () => {
  if (busy) return;
  busy = true;
  $("testFeed").disabled = true;
  $("testFeed").textContent = "Checking feed…";
  try {
    const response = await fetch("/api/signal", { cache: "no-store" });
    const data = await response.json();
    showSignal(data);
  } catch {
    showUnavailable("Could not reach local API. Confirm server.py is running.");
  } finally {
    busy = false;
    $("testFeed").disabled = false;
    $("testFeed").textContent = "Check signal readiness";
  }
});

$("marketName").textContent = $("pair").selectedOptions[0].text;
checkHealth();
