"""Read-only OTCharts adapter for Pocket Option OTC candles."""
import json, os, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

BASE_URL = "https://otcharts.com"
PO_CLOCK_OFFSET = 7200

class ProviderError(RuntimeError):
    pass

def fetch_candles(symbol="EURUSD_otc", limit=60):
    key = os.environ.get("OTCHARTS_API_KEY", "").strip()
    if not key:
        raise ProviderError("OTCHARTS_API_KEY is not configured. Add your OTCharts key locally.")
    if not symbol.endswith("_otc") or len(symbol) > 40:
        raise ProviderError("Choose a valid Pocket Option OTC symbol ending in _otc.")
    limit = max(30, min(int(limit), 120))
    params = urllib.parse.urlencode({"venue":"otc","symbol":symbol,"tf":60,"limit":limit})
    req = urllib.request.Request(BASE_URL + "/v1/candles?" + params, headers={
        "Authorization":"Bearer " + key, "Accept":"application/json",
        "User-Agent":"PocketSignalG/0.1 read-only market data"})
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read(500).decode("utf-8","replace")
        raise ProviderError("OTCharts HTTP " + str(exc.code) + ": " + detail) from exc
    except Exception as exc:
        raise ProviderError("OTCharts connection failed: " + str(exc)) from exc
    raw = payload.get("candles")
    if not isinstance(raw,list) or len(raw)<30:
        raise ProviderError("Provider returned fewer than 30 candles.")
    gaps = payload.get("gaps") or {}
    if gaps.get("runs",0)!=0 or gaps.get("missingBars",0)!=0:
        raise ProviderError("Provider candle history contains gaps; signal blocked.")
    now = datetime.now(timezone.utc).timestamp()
    normalized=[]
    for item in raw:
        try:
            opened=float(item["time"])-PO_CLOCK_OFFSET
            close_time=opened+60
            close=float(item["close"])
            if close<=0: raise ValueError("invalid close")
            normalized.append({"close":close,"close_time":close_time,"complete":now>=close_time})
        except (KeyError,TypeError,ValueError) as exc:
            raise ProviderError("Provider candle schema is invalid.") from exc
    normalized.sort(key=lambda x:x["close_time"])
    completed=[x for x in normalized if x["complete"]]
    if len(completed)<30:
        raise ProviderError("Not enough completed 1-minute candles yet.")
    return {"symbol":symbol,"candles":completed[-60:],"provider":"OTCharts Pocket Option OTC","received_at":now}
