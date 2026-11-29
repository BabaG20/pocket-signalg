"""Read-only OTCharts adapter for verified 1-minute OTC OHLC candles."""
import json, os, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE_URL="https://otcharts.com"

class ProviderError(RuntimeError):
    pass

def _load_local_provider_config():
    env_path=Path(__file__).resolve().parent/".env"
    if not env_path.exists(): return
    for line in env_path.read_text(encoding="utf-8-sig",errors="ignore").splitlines():
        line=line.strip()
        if not line or line.startswith("#") or "=" not in line: continue
        key,value=line.split("=",1)
        key=key.strip()
        value=value.strip().strip('"').strip("'")
        if key in ("OTCHARTS_API_KEY","OTCHARTS_TIME_OFFSET_SECONDS") and value:
            os.environ.setdefault(key,value)

def _timestamp(value):
    number=float(value)
    return number/1000 if number>10_000_000_000 else number

def fetch_candles(symbol="EURUSD_otc",limit=120):
    _load_local_provider_config()
    key=os.environ.get("OTCHARTS_API_KEY","").strip()
    if not key: raise ProviderError("OTCHARTS_API_KEY is missing. Add your OTCharts key to the local .env file; never commit it.")
    if "otc" not in symbol.lower() or len(symbol)>40: raise ProviderError("Choose a valid OTC symbol supported by OTCharts.")
    limit=max(50,min(int(limit),500))
    params=urllib.parse.urlencode({"venue":"otc","symbol":symbol,"tf":60,"limit":limit})
    req=urllib.request.Request(BASE_URL+"/v1/candles?"+params,headers={"Authorization":"Bearer "+key,"Accept":"application/json","User-Agent":"PocketSignalG read-only market data"})
    try:
        with urllib.request.urlopen(req,timeout=15) as response: payload=json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail=exc.read(500).decode("utf-8","replace")
        raise ProviderError("OTCharts HTTP "+str(exc.code)+": "+detail) from exc
    except Exception as exc: raise ProviderError("OTCharts connection failed: "+str(exc)) from exc
    raw=payload.get("candles")
    if not isinstance(raw,list) or len(raw)<50: raise ProviderError("Provider returned fewer than 50 candles.")
    gaps=payload.get("gaps") or {}
    if gaps.get("runs",0)!=0 or gaps.get("missingBars",0)!=0: raise ProviderError("Provider candle history contains gaps.")
    offset=float(os.environ.get("OTCHARTS_TIME_OFFSET_SECONDS","0"))
    now=datetime.now(timezone.utc).timestamp()
    normalized=[]
    for item in raw:
        try:
            opened=_timestamp(item.get("time",item.get("timestamp")))-offset
            close_time=opened+60
            o=float(item.get("open",item.get("o"))); h=float(item.get("high",item.get("h")))
            low=float(item.get("low",item.get("l"))); c=float(item.get("close",item.get("c")))
            if not all(x>0 and x<float("inf") for x in (o,h,low,c)): raise ValueError("OHLC must be finite and positive")
            if h<max(o,c,low) or low>min(o,c,h): raise ValueError("OHLC high/low inconsistent")
            row={"open":o,"high":h,"low":low,"close":c,"close_time":close_time,"complete":now>=close_time}
            if "volume" in item: row["volume"]=float(item["volume"])
            normalized.append(row)
        except (TypeError,ValueError,OverflowError) as exc:
            raise ProviderError("Provider must supply timestamp plus full OHLC fields; candle schema rejected.") from exc
    normalized.sort(key=lambda x:x["close_time"])
    completed=[x for x in normalized if x["complete"]]
    if len(completed)<50: raise ProviderError("Not enough completed 1-minute OTC candles yet.")
    return {"symbol":symbol,"timeframe":"1m","candles":completed[-limit:],"provider":"OTCharts OTC","received_at":now}
