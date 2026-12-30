"""PocketSignalG platform services: SQLite persistence, indicators, strategies, backtests and quality gates.
All market inputs must originate from a verified provider. No synthetic prices are generated.
"""
from __future__ import annotations
import hashlib, hmac, json, math, os, secrets, sqlite3, time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("POCKETSIGNALG_DB", ROOT / "pocketsignalg.sqlite3"))
TOKEN_SECRET = os.getenv("POCKETSIGNALG_TOKEN_SECRET", "")
TIMEFRAME = "1m"
EXPIRY_SECONDS = 60
REAL_MARKET_ONLY = False

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, created_at REAL NOT NULL, role TEXT NOT NULL DEFAULT 'user');
CREATE TABLE IF NOT EXISTS user_settings(user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, settings_json TEXT NOT NULL DEFAULT '{}', updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS symbols(id INTEGER PRIMARY KEY, symbol TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL, market_type TEXT NOT NULL CHECK(market_type IN ('REAL','OTC')), enabled INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS candles(id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, timeframe TEXT NOT NULL, open_time REAL NOT NULL, close_time REAL NOT NULL, open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL, volume REAL, provider TEXT NOT NULL, UNIQUE(symbol,timeframe,close_time));
CREATE INDEX IF NOT EXISTS idx_candles_symbol_time ON candles(symbol,timeframe,close_time);
CREATE TABLE IF NOT EXISTS signals(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id) ON DELETE CASCADE, symbol TEXT NOT NULL, direction TEXT NOT NULL CHECK(direction IN ('CALL','PUT','WAIT')), timeframe TEXT NOT NULL, expiry_seconds INTEGER NOT NULL, entry_price REAL, entry_time REAL, confidence REAL NOT NULL, strategy_votes TEXT NOT NULL, reasons TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ACTIVE', outcome TEXT, expiry_price REAL, created_at REAL NOT NULL, resolved_at REAL);
CREATE INDEX IF NOT EXISTS idx_signals_user_time ON signals(user_id,created_at);
CREATE TABLE IF NOT EXISTS news_events(id INTEGER PRIMARY KEY, provider TEXT NOT NULL, event_key TEXT UNIQUE NOT NULL, title TEXT NOT NULL, currency TEXT, impact TEXT, event_time REAL NOT NULL, actual TEXT, forecast TEXT, previous TEXT);
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id) ON DELETE CASCADE, channel TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING', created_at REAL NOT NULL, sent_at REAL);
CREATE TABLE IF NOT EXISTS strategy_configs(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id) ON DELETE CASCADE, name TEXT UNIQUE NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, params_json TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS backtests(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id) ON DELETE CASCADE, symbol TEXT NOT NULL, strategy TEXT NOT NULL, total INTEGER NOT NULL, wins INTEGER NOT NULL, losses INTEGER NOT NULL, draws INTEGER NOT NULL, win_rate REAL, max_drawdown REAL, created_at REAL NOT NULL, details_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY, user_id INTEGER, action TEXT NOT NULL, detail TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS trading_state(
    id INTEGER PRIMARY KEY CHECK(id=1),
    mode TEXT NOT NULL DEFAULT 'DEMO' CHECK(mode IN ('DEMO','LIVE')),
    auto_trading INTEGER NOT NULL DEFAULT 0,
    emergency_stopped INTEGER NOT NULL DEFAULT 0,
    demo_balance REAL NOT NULL DEFAULT 10000.0,
    demo_starting_balance REAL NOT NULL DEFAULT 10000.0,
    demo_peak_balance REAL NOT NULL DEFAULT 10000.0,
    trade_amount REAL NOT NULL DEFAULT 10.0,
    expiry_seconds INTEGER NOT NULL DEFAULT 60,
    min_confidence REAL NOT NULL DEFAULT 65.0,
    min_confirmations INTEGER NOT NULL DEFAULT 3,
    selected_timeframe TEXT NOT NULL DEFAULT 'M1',
    selected_symbol TEXT NOT NULL DEFAULT 'EURUSD',
    live_authorized INTEGER NOT NULL DEFAULT 0,
    halt_reason TEXT,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS risk_configs(
    id INTEGER PRIMARY KEY CHECK(id=1),
    config_json TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS trades(
    id INTEGER PRIMARY KEY,
    idempotency_key TEXT UNIQUE,
    mode TEXT NOT NULL CHECK(mode IN ('DEMO','LIVE')),
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL CHECK(direction IN ('CALL','PUT')),
    timeframe TEXT NOT NULL DEFAULT 'M1',
    amount REAL NOT NULL,
    payout_pct REAL NOT NULL,
    expiry_seconds INTEGER NOT NULL,
    entry_price REAL NOT NULL,
    exit_price REAL,
    pnl REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','SETTLED','REJECTED','CANCELLED')),
    outcome TEXT CHECK(outcome IN ('WIN','LOSS','DRAW') OR outcome IS NULL),
    source TEXT NOT NULL DEFAULT 'MANUAL',
    confidence REAL NOT NULL DEFAULT 0.0,
    ai_reason TEXT NOT NULL DEFAULT '',
    latency_ms REAL NOT NULL DEFAULT 0.0,
    data_source TEXT NOT NULL DEFAULT 'VALIDATED_FEED',
    opened_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    settled_at REAL
);
CREATE INDEX IF NOT EXISTS idx_trades_mode_time ON trades(mode, opened_at);
CREATE INDEX IF NOT EXISTS idx_trades_status_exp ON trades(status, expires_at);
CREATE TABLE IF NOT EXISTS execution_logs(
    id INTEGER PRIMARY KEY,
    trade_id INTEGER,
    level TEXT NOT NULL,
    event TEXT NOT NULL,
    detail TEXT NOT NULL,
    latency_ms REAL,
    created_at REAL NOT NULL
);
"""

@contextmanager
def db():
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()

def init_db():
    from risk_manager import DEFAULT_RISK_CONFIG
    from strategies import default_configs
    now = _now()
    with db() as con:
        con.executescript(SCHEMA)
        sql = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='symbols'").fetchone()[0]
        if "market_type='REAL'" in sql or "market_type IN ('REAL')" in sql:
            con.execute("ALTER TABLE symbols RENAME TO symbols_legacy")
            con.execute("""CREATE TABLE symbols(
                id INTEGER PRIMARY KEY, symbol TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
                market_type TEXT NOT NULL CHECK(market_type IN ('REAL','OTC')), enabled INTEGER NOT NULL DEFAULT 1)""")
            con.execute("INSERT INTO symbols(id,symbol,display_name,market_type,enabled) SELECT id,symbol,display_name,'REAL',enabled FROM symbols_legacy")
            con.execute("DROP TABLE symbols_legacy")
        # Seed singleton state & risk rows if absent
        con.execute(
            "INSERT OR IGNORE INTO trading_state(id, mode, auto_trading, emergency_stopped, demo_balance, demo_starting_balance, demo_peak_balance, trade_amount, expiry_seconds, min_confidence, min_confirmations, selected_timeframe, selected_symbol, live_authorized, updated_at) VALUES(1,'DEMO',0,0,10000.0,10000.0,10000.0,10.0,60,65.0,3,'M1','EURUSD',0,?)",
            (now,),
        )
        con.execute(
            "INSERT OR IGNORE INTO risk_configs(id, config_json, updated_at) VALUES(1, ?, ?)",
            (json.dumps(DEFAULT_RISK_CONFIG), now),
        )
        # Ensure all 11 strategy rows exist
        for key, cfg in default_configs().items():
            exists = con.execute("SELECT id FROM strategy_configs WHERE name=?", (key,)).fetchone()
            if not exists:
                con.execute(
                    "INSERT INTO strategy_configs(user_id, name, enabled, params_json) VALUES(NULL, ?, ?, ?)",
                    (key, 1 if cfg["enabled"] else 0, json.dumps({"weight": cfg["weight"], "params": cfg["params"]})),
                )

def _now(): return time.time()

def create_user(email: str, password: str) -> int:
    email = email.strip().lower()
    if "@" not in email or len(password) < 12:
        raise ValueError("Use a valid email and a password of at least 12 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310000)
    stored = salt.hex() + "$" + digest.hex()
    with db() as con:
        cur = con.execute("INSERT INTO users(email,password_hash,created_at) VALUES(?,?,?)",(email,stored,_now()))
        uid = cur.lastrowid
        con.execute("INSERT INTO user_settings(user_id,updated_at) VALUES(?,?)",(uid,_now()))
        return int(uid)

def verify_user(email: str, password: str) -> int | None:
    with db() as con:
        row = con.execute("SELECT id,password_hash FROM users WHERE email=?",(email.strip().lower(),)).fetchone()
    if not row: return None
    salt_hex, hash_hex = row["password_hash"].split("$",1)
    candidate = hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt_hex),310000).hex()
    return int(row["id"]) if hmac.compare_digest(candidate,hash_hex) else None

def issue_token(user_id: int) -> str:
    if not TOKEN_SECRET:
        raise RuntimeError("Set POCKETSIGNALG_TOKEN_SECRET before enabling authentication.")
    payload = f"{user_id}.{int(_now())}.{secrets.token_urlsafe(12)}"
    sig = hmac.new(TOKEN_SECRET.encode(),payload.encode(),hashlib.sha256).hexdigest()
    return payload + "." + sig

def verify_token(token: str) -> int | None:
    if not TOKEN_SECRET: return None
    try:
        uid, issued, nonce, sig = token.split(".",3)
        payload = ".".join((uid,issued,nonce))
        expected = hmac.new(TOKEN_SECRET.encode(),payload.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig,expected) or _now()-int(issued)>86400: return None
        return int(uid)
    except Exception: return None

def _ema(values: list[float], period: int) -> float:
    if len(values)<period: return float("nan")
    v=sum(values[:period])/period; a=2/(period+1)
    for x in values[period:]: v=x*a+v*(1-a)
    return v

def _rsi(values: list[float], period=14) -> float:
    if len(values)<=period: return float("nan")
    changes=[values[i]-values[i-1] for i in range(len(values)-period,len(values))]
    gains=sum(max(x,0) for x in changes)/period
    losses=sum(max(-x,0) for x in changes)/period
    return 100.0 if losses==0 and gains>0 else (50.0 if losses==0 else 100-100/(1+gains/losses))

def _macd(values: list[float]) -> tuple[float,float]:
    if len(values)<35: return (float("nan"),float("nan"))
    # MACD line series, then 9-period signal line
    fast=[]; slow=[]
    for i in range(26,len(values)+1):
        fast.append(_ema(values[:i],12)); slow.append(_ema(values[:i],26))
    line=[a-b for a,b in zip(fast,slow)]
    return line[-1], _ema(line,9)

def indicators(candles: list[dict[str,Any]]) -> dict[str,float]:
    closes=[float(c["close"]) for c in candles]
    highs=[float(c["high"]) for c in candles]
    lows=[float(c["low"]) for c in candles]
    if len(closes)<50: raise ValueError("At least 50 validated candles required for full indicator set.")
    mline,msignal=_macd(closes)
    trs=[max(highs[i]-lows[i],abs(highs[i]-closes[i-1]),abs(lows[i]-closes[i-1])) for i in range(1,len(closes))]
    atr=sum(trs[-14:])/14
    mean=sum(closes[-20:])/20
    variance=sum((x-mean)**2 for x in closes[-20:])/20
    std=math.sqrt(variance)
    gains=[max(0,closes[i]-closes[i-1]) for i in range(1,len(closes))]
    losses=[max(0,closes[i-1]-closes[i]) for i in range(1,len(closes))]
    stoch_low=min(lows[-14:]); stoch_high=max(highs[-14:])
    return {
      "ema9":_ema(closes,9),"ema21":_ema(closes,21),"ema50":_ema(closes,50),
      "sma20":mean,"rsi14":_rsi(closes),"macd":mline,"macd_signal":msignal,
      "stochastic_k":((closes[-1]-stoch_low)/(stoch_high-stoch_low)*100 if stoch_high>stoch_low else 50),
      "roc":((closes[-1]/closes[-10]-1)*100 if closes[-10] else 0),
      "atr14":atr,"bollinger_upper":mean+2*std,"bollinger_lower":mean-2*std,
      "candle_range":highs[-1]-lows[-1],"support20":min(lows[-20:]),"resistance20":max(highs[-20:])
    }

def _vote(name: str, side: str | None, reason: str, weight: float) -> dict:
    return {"strategy":name,"side":side or "NONE","reason":reason,"weight":weight}

def strategy_votes(candles: list[dict[str,Any]], ind: dict[str,float]) -> list[dict]:
    c=[float(x["close"]) for x in candles]; last=c[-1]
    prev=c[-2]; ema9,ema21,ema50=ind["ema9"],ind["ema21"],ind["ema50"]
    rsi,macd,macds=ind["rsi14"],ind["macd"],ind["macd_signal"]
    votes=[]
    votes.append(_vote("EMA trend","CALL" if ema9>ema21>ema50 else "PUT" if ema9<ema21<ema50 else None,"EMA 9/21/50 alignment",1.3))
    votes.append(_vote("RSI momentum","CALL" if rsi>55 else "PUT" if rsi<45 else None,f"RSI14={rsi:.1f}",1.0))
    votes.append(_vote("MACD momentum","CALL" if macd>macds else "PUT" if macd<macds else None,"MACD line vs signal",1.1))
    votes.append(_vote("Breakout/retest","CALL" if last>ind["resistance20"] and prev<=ind["resistance20"] else "PUT" if last<ind["support20"] and prev>=ind["support20"] else None,"20-candle level break",1.2))
    body=last-prev
    votes.append(_vote("Price action","CALL" if body>0 and last>ema9 else "PUT" if body<0 and last<ema9 else None,"Last completed candle direction and EMA9",0.8))
    votes.append(_vote("Volatility regime", "CALL" if ind["atr14"]>0 and body>ind["atr14"]*.15 and last>prev else "PUT" if ind["atr14"]>0 and body < -ind["atr14"]*.15 else None,"ATR-normalized impulse",0.7))
    return votes

def analyse(candles: list[dict[str,Any]], news_blocked=False, min_confidence=65) -> dict:
    if len(candles)<50: return {"signal":"WAIT","reason":"Need 50 completed candles for the full strategy set.","data_status":"UNAVAILABLE","confidence":0}
    ind=indicators(candles); votes=strategy_votes(candles,ind)
    yes=[v for v in votes if v["side"] in ("CALL","PUT")]
    call=sum(v["weight"] for v in yes if v["side"]=="CALL")
    put=sum(v["weight"] for v in yes if v["side"]=="PUT")
    total=sum(v["weight"] for v in yes)
    side="CALL" if call>put else "PUT" if put>call else "WAIT"
    confidence=(max(call,put)/total*100 if total else 0)
    if news_blocked: side="WAIT"; reason="High-impact news blackout is active."
    elif side=="WAIT": reason="Strategy votes are tied or insufficient."
    elif confidence<min_confidence: side="WAIT"; reason=f"Confidence {confidence:.1f}% is below configured threshold."
    else: reason=f"{sum(v['side']==side for v in votes)} strategy confirmations support {side}."
    return {"signal":side,"reason":reason,"data_status":"VALIDATED","confidence":round(confidence,2),"indicators":ind,"votes":votes,"timeframe":TIMEFRAME,"expiry_seconds":EXPIRY_SECONDS}

def market_type_for(symbol: str) -> str:
    return "OTC" if "otc" in symbol.lower() else "REAL"

def save_candles(symbol: str, payload: dict, provider="Pocket Option") -> int:
    market_type = market_type_for(symbol)
    from candle_feed import validate_normalized_feed
    result=validate_normalized_feed(payload,_now())
    if not result.ok: raise ValueError(result.reason)
    inserted=0
    with db() as con:
        for c in result.candles:
            cur=con.execute("""INSERT OR IGNORE INTO candles(symbol,timeframe,open_time,close_time,open,high,low,close,volume,provider)
            VALUES(?,?,?,?,?,?,?,?,?,?)""",(symbol,TIMEFRAME,c["close_time"]-60,c["close_time"],c["open"],c["high"],c["low"],c["close"],c.get("volume"),provider))
            inserted+=cur.rowcount
        con.execute("INSERT INTO symbols(symbol,display_name,market_type) VALUES(?,?,?) ON CONFLICT(symbol) DO UPDATE SET market_type=excluded.market_type,enabled=1",(symbol,symbol,market_type))
    return inserted

def get_candles(symbol: str, limit=500) -> list[dict]:
    with db() as con:
        rows=con.execute("SELECT * FROM candles WHERE symbol=? AND timeframe=? ORDER BY close_time DESC LIMIT ?",(symbol,TIMEFRAME,min(max(int(limit),1),2000))).fetchall()
    return [dict(r) for r in reversed(rows)]

def news_blackout(currencies: list[str], before=900, after=900) -> tuple[bool,list[dict]]:
    now=_now(); placeholders=",".join("?" for _ in currencies) or "''"
    with db() as con:
        rows=con.execute(f"SELECT title,currency,impact,event_time FROM news_events WHERE impact='HIGH' AND currency IN ({placeholders}) AND event_time BETWEEN ? AND ?",(*currencies,now-before,now+after)).fetchall()
    return bool(rows),[dict(r) for r in rows]

def record_signal(user_id: int | None, symbol: str, result: dict, entry: float | None) -> int:
    now = _now()
    with db() as con:
        # Polling the same still-open 1m candle must not create duplicate signals.
        existing = con.execute(
            "SELECT id FROM signals WHERE symbol=? AND created_at>=? ORDER BY created_at DESC LIMIT 1",
            (symbol, now - 55)
        ).fetchone()
        if existing:
            return int(existing["id"])
        cur=con.execute("""INSERT INTO signals(user_id,symbol,direction,timeframe,expiry_seconds,entry_price,entry_time,confidence,strategy_votes,reasons,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(user_id,symbol,result["signal"],TIMEFRAME,EXPIRY_SECONDS,entry,now,result.get("confidence",0),json.dumps(result.get("votes",[])),result.get("reason",""),now))
        return int(cur.lastrowid)

def resolve_expired_signals():
    now=_now()
    with db() as con:
        pending=con.execute("SELECT * FROM signals WHERE status='ACTIVE' AND entry_time<=?",(now-EXPIRY_SECONDS,)).fetchall()
        for s in pending:
            rows=con.execute("SELECT close FROM candles WHERE symbol=? AND close_time>=? ORDER BY close_time LIMIT 1",(s["symbol"],s["entry_time"]+EXPIRY_SECONDS)).fetchone()
            if not rows: continue
            exit_price=float(rows["close"]); entry=float(s["entry_price"] or 0)
            outcome="DRAW" if exit_price==entry else ("WIN" if (s["direction"]=="CALL" and exit_price>entry) or (s["direction"]=="PUT" and exit_price<entry) else "LOSS")
            con.execute("UPDATE signals SET status='COMPLETED',outcome=?,expiry_price=?,resolved_at=? WHERE id=?",(outcome,exit_price,now,s["id"]))

def performance(user_id: int | None=None) -> dict:
    where="WHERE status='COMPLETED'"; args=[]
    if user_id is not None: where+=" AND user_id=?"; args.append(user_id)
    with db() as con:
        row=con.execute(f"SELECT COUNT(*) total,SUM(outcome='WIN') wins,SUM(outcome='LOSS') losses,SUM(outcome='DRAW') draws FROM signals {where}",args).fetchone()
        by=con.execute(f"SELECT symbol,COUNT(*) total,SUM(outcome='WIN') wins,SUM(outcome='LOSS') losses FROM signals {where} GROUP BY symbol ORDER BY total DESC",args).fetchall()
    total=row["total"] or 0; wins=row["wins"] or 0
    return {"total":total,"wins":wins,"losses":row["losses"] or 0,"draws":row["draws"] or 0,"win_rate":round(wins/total*100,2) if total else None,"by_symbol":[dict(x) for x in by]}

def run_backtest(candles: list[dict], user_id: int | None, symbol: str, min_confidence=65) -> dict:
    wins=losses=draws=0; equity=peak=0.0; max_dd=0.0; details=[]
    # Walk forward only: signal at close i, outcome at close i+1; no look-ahead.
    for i in range(50,len(candles)-1):
        sample=candles[:i+1]
        result=analyse(sample,min_confidence=min_confidence)
        if result["signal"] not in ("CALL","PUT"): continue
        entry=float(candles[i]["close"]); exitp=float(candles[i+1]["close"])
        outcome="DRAW" if exitp==entry else "WIN" if (result["signal"]=="CALL" and exitp>entry) or (result["signal"]=="PUT" and exitp<entry) else "LOSS"
        wins+=outcome=="WIN"; losses+=outcome=="LOSS"; draws+=outcome=="DRAW"
        equity += 1 if outcome=="WIN" else -1 if outcome=="LOSS" else 0
        peak=max(peak,equity); max_dd=max(max_dd,peak-equity)
        details.append({"time":candles[i]["close_time"],"signal":result["signal"],"outcome":outcome})
    total=wins+losses+draws; wr=(wins/total*100 if total else None)
    payload={"total":total,"wins":wins,"losses":losses,"draws":draws,"win_rate":round(wr,2) if wr is not None else None,"max_drawdown":max_dd,"details":details}
    with db() as con:
        con.execute("INSERT INTO backtests(user_id,symbol,strategy,total,wins,losses,draws,win_rate,max_drawdown,created_at,details_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
          (user_id,symbol,"multi_strategy",total,wins,losses,draws,payload["win_rate"],max_dd,_now(),json.dumps(details)))
    return payload

def audit(user_id: int | None, action: str, detail: str):
    with db() as con: con.execute("INSERT INTO audit_log(user_id,action,detail,created_at) VALUES(?,?,?,?)",(user_id,action,detail[:500],_now()))

def enqueue_notification(user_id: int | None, channel: str, title: str, body: str):
    if channel not in ("dashboard","telegram","browser","mobile"): raise ValueError("Unsupported notification channel.")
    with db() as con: con.execute("INSERT INTO notifications(user_id,channel,title,body,created_at) VALUES(?,?,?,?,?)",(user_id,channel,title[:160],body[:2000],_now()))

def get_trading_state() -> dict[str, Any]:
    with db() as con:
        row = con.execute("SELECT * FROM trading_state WHERE id=1").fetchone()
    if not row:
        init_db()
        with db() as con:
            row = con.execute("SELECT * FROM trading_state WHERE id=1").fetchone()
    d = dict(row)
    d["auto_trading"] = bool(d["auto_trading"])
    d["emergency_stopped"] = bool(d["emergency_stopped"])
    d["live_authorized"] = bool(d["live_authorized"])
    d["live_env_enabled"] = os.getenv("POCKETSIGNALG_ENABLE_LIVE", "false").strip().lower() in ("1", "true", "yes")
    return d


def update_trading_state(**updates: Any) -> dict[str, Any]:
    allowed = {
        "mode", "auto_trading", "emergency_stopped", "demo_balance",
        "demo_starting_balance", "demo_peak_balance", "trade_amount",
        "expiry_seconds", "min_confidence", "min_confirmations",
        "selected_timeframe", "selected_symbol", "live_authorized", "halt_reason",
    }
    clean: dict[str, Any] = {}
    for k, v in updates.items():
        if k not in allowed:
            continue
        if k in ("auto_trading", "emergency_stopped", "live_authorized"):
            clean[k] = 1 if v else 0
        elif k == "mode":
            m = str(v).upper()
            if m not in ("DEMO", "LIVE"):
                raise ValueError("Mode must be DEMO or LIVE.")
            clean[k] = m
        elif k == "selected_timeframe":
            from timeframe_resampler import normalize_timeframe
            clean[k] = normalize_timeframe(str(v))
        else:
            clean[k] = v
    if clean:
        clean["updated_at"] = _now()
        cols = ", ".join(f"{k}=?" for k in clean.keys())
        with db() as con:
            con.execute(f"UPDATE trading_state SET {cols} WHERE id=1", tuple(clean.values()))
    return get_trading_state()


def get_risk_config() -> dict[str, Any]:
    from risk_manager import DEFAULT_RISK_CONFIG, merge_risk_config
    with db() as con:
        row = con.execute("SELECT config_json FROM risk_configs WHERE id=1").fetchone()
    if not row:
        return dict(DEFAULT_RISK_CONFIG)
    try:
        return merge_risk_config(json.loads(row["config_json"]))
    except Exception:
        return dict(DEFAULT_RISK_CONFIG)


def update_risk_config(updates: dict[str, Any]) -> dict[str, Any]:
    from risk_manager import merge_risk_config
    current = get_risk_config()
    current.update(updates or {})
    merged = merge_risk_config(current)
    with db() as con:
        con.execute("UPDATE risk_configs SET config_json=?, updated_at=? WHERE id=1", (json.dumps(merged), _now()))
    audit(None, "RISK_CONFIG_UPDATED", json.dumps(merged))
    return merged


def get_strategy_configs() -> dict[str, dict[str, Any]]:
    from strategies import default_configs, merge_configs
    base = default_configs()
    overrides: dict[str, dict[str, Any]] = {}
    with db() as con:
        rows = con.execute("SELECT name, enabled, params_json FROM strategy_configs").fetchall()
    for row in rows:
        name = row["name"]
        if name not in base:
            continue
        try:
            meta = json.loads(row["params_json"] or "{}")
        except Exception:
            meta = {}
        overrides[name] = {
            "enabled": bool(row["enabled"]),
            "weight": meta.get("weight", base[name]["weight"]),
            "params": meta.get("params", base[name]["params"]),
        }
    return merge_configs(overrides)


def update_strategy_config(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    from strategies import default_configs, merge_configs
    if name not in default_configs():
        raise ValueError(f"Unknown strategy: {name}")
    current = get_strategy_configs()[name]
    if "enabled" in payload:
        current["enabled"] = bool(payload["enabled"])
    if "weight" in payload:
        current["weight"] = float(payload["weight"])
    if isinstance(payload.get("params"), dict):
        current["params"].update(payload["params"])
    merged = merge_configs({name: current})[name]
    with db() as con:
        con.execute(
            "INSERT INTO strategy_configs(user_id, name, enabled, params_json) VALUES(NULL,?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET enabled=excluded.enabled, params_json=excluded.params_json",
            (name, 1 if merged["enabled"] else 0, json.dumps({"weight": merged["weight"], "params": merged["params"]})),
        )
    audit(None, "STRATEGY_UPDATED", f"{name}: enabled={merged['enabled']} weight={merged['weight']}")
    return merged


def compute_risk_metrics(mode: str = "DEMO", now: float | None = None) -> dict[str, Any]:
    ts = _now() if now is None else now
    day_start = datetime.fromtimestamp(ts, tz=timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    with db() as con:
        today_rows = con.execute(
            "SELECT pnl, status, outcome, settled_at, opened_at FROM trades WHERE mode=? AND opened_at>=? ORDER BY opened_at ASC",
            (mode, day_start),
        ).fetchall()
        all_settled = con.execute(
            "SELECT pnl, outcome, settled_at FROM trades WHERE mode=? AND status='SETTLED' ORDER BY COALESCE(settled_at, opened_at) DESC LIMIT 200",
            (mode,),
        ).fetchall()
        agg = con.execute(
            """SELECT COUNT(*) total,
                      SUM(outcome='WIN') wins,
                      SUM(outcome='LOSS') losses,
                      SUM(outcome='DRAW') draws,
                      COALESCE(SUM(CASE WHEN pnl>0 THEN pnl ELSE 0 END), 0) gross_profit,
                      COALESCE(SUM(CASE WHEN pnl<0 THEN ABS(pnl) ELSE 0 END), 0) gross_loss,
                      COALESCE(SUM(pnl), 0) net_pnl,
                      COALESCE(AVG(latency_ms), 0) avg_latency_ms
               FROM trades WHERE mode=? AND status='SETTLED'""",
            (mode,),
        ).fetchone()

    daily_pnl = sum(float(r["pnl"] or 0.0) for r in today_rows if r["status"] == "SETTLED")
    daily_trades = len(today_rows)
    consecutive_losses = 0
    last_loss_time: float | None = None
    for row in all_settled:
        if row["outcome"] == "LOSS":
            if last_loss_time is None and row["settled_at"] is not None:
                last_loss_time = float(row["settled_at"])
            consecutive_losses += 1
        elif row["outcome"] == "WIN":
            break

    total = int(agg["total"] or 0)
    wins = int(agg["wins"] or 0)
    losses = int(agg["losses"] or 0)
    draws = int(agg["draws"] or 0)
    gross_profit = round(float(agg["gross_profit"] or 0.0), 2)
    gross_loss = round(float(agg["gross_loss"] or 0.0), 2)
    net_pnl = round(float(agg["net_pnl"] or 0.0), 2)
    expectancy = round(net_pnl / total, 4) if total else 0.0

    state = get_trading_state()
    peak = float(state["demo_peak_balance"]) if mode == "DEMO" else 0.0
    bal = float(state["demo_balance"]) if mode == "DEMO" else 0.0
    drawdown_usd = round(max(0.0, peak - bal), 2) if mode == "DEMO" else 0.0
    drawdown_pct = round(drawdown_usd / peak * 100.0, 2) if peak > 0 else 0.0

    return {
        "mode": mode,
        "daily_pnl": round(daily_pnl, 2),
        "daily_trades": daily_trades,
        "consecutive_losses": consecutive_losses,
        "last_loss_time": last_loss_time,
        "total_trades": total,
        "wins": wins,
        "losses": losses,
        "draws": draws,
        "win_rate": round(wins / total * 100.0, 2) if total else None,
        "total_profit": gross_profit,
        "total_loss": gross_loss,
        "net_result": net_pnl,
        "expectancy": expectancy,
        "drawdown_usd": drawdown_usd,
        "drawdown_pct": drawdown_pct,
        "avg_latency_ms": round(float(agg["avg_latency_ms"] or 0.0), 3),
    }


def get_chart_payload(symbol: str, timeframe: str = "M1", limit: int = 120) -> dict[str, Any]:
    """Return validated candles (resampled if > M1) plus EMA 9/21/50 and RSI 14 series."""
    from timeframe_resampler import normalize_timeframe, resample_candles
    from strategies import ema_series, rsi_series

    tf = normalize_timeframe(timeframe)
    raw_1m = get_candles(symbol, 2000) if symbol else []
    bars = resample_candles(raw_1m, tf) if tf != "M1" else raw_1m
    bars = bars[-min(max(int(limit), 10), 500):]
    if not bars:
        return {"symbol": symbol, "timeframe": tf, "items": [], "indicators": {"ema9": [], "ema21": [], "ema50": [], "rsi14": []}, "available_1m_candles": len(raw_1m)}
    closes = [float(b["close"]) for b in bars]
    def _clean(seq):
        return [round(x, 8) if x is not None else None for x in seq]
    return {
        "symbol": symbol,
        "timeframe": tf,
        "available_1m_candles": len(raw_1m),
        "items": bars,
        "indicators": {
            "ema9": _clean(ema_series(closes, 9)),
            "ema21": _clean(ema_series(closes, 21)),
            "ema50": _clean(ema_series(closes, 50)),
            "rsi14": [round(x, 2) if x is not None else None for x in rsi_series(closes, 14)],
        },
    }


def analyse_symbol(symbol: str, timeframe: str = "M1", now: float | None = None) -> dict[str, Any]:
    """Full 11-strategy + AI analysis for a symbol/timeframe from validated stored candles."""
    from candle_feed import validate_normalized_feed
    from instruments import currencies_for
    from timeframe_resampler import normalize_timeframe, resample_candles
    from strategies import consensus_decision
    from ai_engine import evaluate_ai_analysis

    ts = _now() if now is None else now
    tf = normalize_timeframe(timeframe)
    state = get_trading_state()
    raw_1m = get_candles(symbol, 2000) if symbol else []

    if len(raw_1m) < 50:
        empty_consensus = {
            "signal": "WAIT",
            "reason": f"Need at least 50 verified 1-minute candles for {symbol or 'instrument'} (have {len(raw_1m)}).",
            "data_status": "UNAVAILABLE",
            "confidence": 0.0,
            "indicators": {},
            "votes": [],
            "timeframe": tf,
            "expiry_seconds": int(state["expiry_seconds"]),
        }
        return {
            **empty_consensus,
            "symbol": symbol or "unselected",
            "provider": "Pocket Option Playwright",
            "feed_age_seconds": None,
            "news_events": [],
            "ai": evaluate_ai_analysis(empty_consensus),
        }

    # Validate latest 1m window strictly
    check_slice = raw_1m[-500:]
    normalized = {
        "symbol": symbol,
        "timeframe": "1m",
        "candles": [
            {k: c[k] for k in ("open", "high", "low", "close", "close_time")} | {"complete": True}
            for c in check_slice
        ],
    }
    check = validate_normalized_feed(normalized, ts)
    feed_age = max(0.0, ts - float(raw_1m[-1]["close_time"]))
    if not check.ok:
        rej = {
            "signal": "WAIT",
            "reason": check.reason,
            "data_status": "UNAVAILABLE",
            "confidence": 0.0,
            "indicators": {},
            "votes": [],
            "timeframe": tf,
            "expiry_seconds": int(state["expiry_seconds"]),
        }
        return {
            **rej,
            "symbol": symbol,
            "provider": "Pocket Option Playwright",
            "feed_age_seconds": round(feed_age, 1),
            "news_events": [],
            "ai": evaluate_ai_analysis(rej, feed_age_seconds=feed_age),
        }

    bars = resample_candles(raw_1m, tf) if tf != "M1" else list(check.candles)
    cur_codes = currencies_for(symbol)
    blocked, events = news_blackout(cur_codes)
    cfgs = get_strategy_configs()
    decision = consensus_decision(
        bars,
        configs=cfgs,
        candles_1m=raw_1m,
        news_blocked=blocked,
        min_confidence=float(state["min_confidence"]),
        min_confirmations=int(state["min_confirmations"]),
        timeframe=tf,
        expiry_seconds=int(state["expiry_seconds"]),
    )
    perf = compute_risk_metrics(state["mode"], now=ts)
    ai = evaluate_ai_analysis(
        decision,
        historical_perf={"total": perf["total_trades"], "win_rate": perf["win_rate"]},
        feed_age_seconds=feed_age,
        max_feed_age=float(get_risk_config()["max_feed_age_sec"]),
    )
    # Determine actual source provider honestly from stored candles
    actual_provider = str(raw_1m[-1].get("provider") or "Pocket Option SSID WS")
    return {
        **decision,
        "symbol": symbol,
        "provider": actual_provider,
        "feed_age_seconds": round(feed_age, 1),
        "last_candle_at": float(raw_1m[-1]["close_time"]),
        "news_events": events,
        "ai": ai,
    }


def dashboard_summary(user_id: int | None = None) -> dict[str, Any]:
    state = get_trading_state()
    mode = state["mode"]
    metrics = compute_risk_metrics(mode)
    sym = state.get("selected_symbol") or "EURUSD"
    latest = get_candles(sym, 1)
    now = _now()
    max_age = float(get_risk_config()["max_feed_age_sec"])
    last_candle_at = float(latest[-1]["close_time"]) if latest else None
    feed_age = max(0.0, now - last_candle_at) if last_candle_at is not None else None
    live = bool(feed_age is not None and feed_age <= max_age)
    if feed_age is None:
        freshness = "NO_DATA"
    elif feed_age <= max_age * 0.65:
        freshness = "FRESH"
    elif feed_age <= max_age:
        freshness = "AGING"
    else:
        freshness = "STALE"
    return {
        "market_scope": "REAL_AND_OTC",
        "timeframe": state.get("selected_timeframe", "M1"),
        "expiry_seconds": int(state["expiry_seconds"]),
        "mode": mode,
        "auto_trading": state["auto_trading"],
        "emergency_stopped": state["emergency_stopped"],
        "halt_reason": state.get("halt_reason"),
        "live_env_enabled": state["live_env_enabled"],
        "live_authorized": state["live_authorized"],
        "demo_balance": round(float(state["demo_balance"]), 2),
        "demo_starting_balance": round(float(state["demo_starting_balance"]), 2),
        "demo_peak_balance": round(float(state["demo_peak_balance"]), 2),
        "trade_amount": round(float(state["trade_amount"]), 2),
        "selected_symbol": sym,
        "selected_timeframe": state.get("selected_timeframe", "M1"),
        "feed_live": live,
        "feed_age_seconds": round(feed_age, 1) if feed_age is not None else None,
        "last_candle_at": last_candle_at,
        "data_freshness": freshness,
        "feed_state": "LIVE_VALIDATED" if live else "WAITING_FOR_VERIFIED_CANDLES",
        "primary_connection": "POCKET_OPTION_SSID_WS",
        "ai_state": "ACTIVE_QUANTITATIVE_ENGINE",
        "fundamental_state": "EVENTS_REQUIRE_CONFIGURED_PROVIDER",
        "execution_mode": "DEMO_READY" if mode == "DEMO" else ("LIVE_AUTHORIZED" if (state["live_env_enabled"] and state["live_authorized"]) else "LIVE_LOCKED"),
        "metrics": metrics,
        "performance": performance(user_id),
    }

