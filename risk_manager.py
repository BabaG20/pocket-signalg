"""Strict Risk Management Engine for PocketSignalG.

Enforces all 9 institutional safeguards before any DEMO or LIVE trade:
  1. Maximum risk per trade (% of balance and USD cap)
  2. Maximum daily loss ($)
  3. Maximum consecutive losses
  4. Maximum trades per day
  5. Minimum payout requirement (%)
  6. Maximum drawdown (%)
  7. Cooldown after losses (seconds)
  8. Automatic stop when market data becomes stale
  9. No martingale by default (martingale_enabled=False)

When any limit is breached, trading is blocked and auto-halt flag is surfaced.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any

DEFAULT_RISK_CONFIG: dict[str, Any] = {
    "max_risk_pct": 2.0,
    "max_trade_amount": 500.0,
    "min_trade_amount": 1.0,
    "max_daily_loss": 200.0,
    "max_consecutive_losses": 3,
    "max_trades_per_day": 30,
    "min_payout_pct": 75.0,
    "max_drawdown_pct": 10.0,
    "cooldown_after_loss_sec": 120,
    "max_feed_age_sec": 100.0,
    "martingale_enabled": False,
}


@dataclass
class RiskCheckResult:
    allowed: bool
    reason: str
    auto_halt: bool = False
    code: str = "OK"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def merge_risk_config(overrides: dict[str, Any] | None) -> dict[str, Any]:
    cfg = dict(DEFAULT_RISK_CONFIG)
    if not overrides:
        return cfg
    bounds = {
        "max_risk_pct": (0.1, 25.0, float),
        "max_trade_amount": (1.0, 50_000.0, float),
        "min_trade_amount": (0.5, 10_000.0, float),
        "max_daily_loss": (1.0, 100_000.0, float),
        "max_consecutive_losses": (1, 50, int),
        "max_trades_per_day": (1, 500, int),
        "min_payout_pct": (50.0, 100.0, float),
        "max_drawdown_pct": (1.0, 80.0, float),
        "cooldown_after_loss_sec": (0, 3600, int),
        "max_feed_age_sec": (15.0, 600.0, float),
    }
    for key, (lo, hi, cast) in bounds.items():
        if key in overrides:
            try:
                val = cast(overrides[key])
                if lo <= val <= hi:
                    cfg[key] = val
            except (TypeError, ValueError):
                pass
    if "martingale_enabled" in overrides:
        cfg["martingale_enabled"] = bool(overrides["martingale_enabled"])
    return cfg


def evaluate_trade_risk(
    *,
    amount: float,
    balance: float,
    peak_balance: float,
    payout_pct: float,
    daily_pnl: float,
    daily_trades: int,
    consecutive_losses: int,
    last_loss_time: float | None,
    feed_age_seconds: float | None,
    now: float,
    config: dict[str, Any] | None = None,
    emergency_stopped: bool = False,
) -> RiskCheckResult:
    cfg = merge_risk_config(config)

    if emergency_stopped:
        return RiskCheckResult(False, "Emergency Stop is active. Reset Emergency Stop before trading.", auto_halt=True, code="EMERGENCY_STOP")

    # 8. Stale feed auto-stop
    if feed_age_seconds is None or feed_age_seconds > float(cfg["max_feed_age_sec"]):
        age_str = "missing" if feed_age_seconds is None else f"{feed_age_seconds:.0f}s old"
        return RiskCheckResult(False, f"Market data is stale ({age_str}). Auto-trading stopped.", auto_halt=True, code="STALE_DATA")

    # 1. Amount & max risk per trade
    if amount < float(cfg["min_trade_amount"]):
        return RiskCheckResult(False, f"Trade amount ${amount:.2f} is below minimum ${cfg['min_trade_amount']:.2f}.", code="AMOUNT_TOO_LOW")
    if amount > float(cfg["max_trade_amount"]):
        return RiskCheckResult(False, f"Trade amount ${amount:.2f} exceeds hard cap ${cfg['max_trade_amount']:.2f}.", code="AMOUNT_CAP")
    if balance <= 0 or amount > balance:
        return RiskCheckResult(False, f"Insufficient balance (${balance:.2f}) for trade amount ${amount:.2f}.", auto_halt=True, code="INSUFFICIENT_BALANCE")
    max_risk_usd = balance * (float(cfg["max_risk_pct"]) / 100.0)
    if amount > max_risk_usd + 1e-9:
        return RiskCheckResult(False, f"Trade amount ${amount:.2f} exceeds max risk per trade ({cfg['max_risk_pct']:.1f}% = ${max_risk_usd:.2f}).", code="MAX_RISK_PCT")

    # 5. Minimum payout requirement
    if payout_pct < float(cfg["min_payout_pct"]):
        return RiskCheckResult(False, f"Payout {payout_pct:.1f}% is below minimum required {cfg['min_payout_pct']:.1f}%.", code="MIN_PAYOUT")

    # 2. Maximum daily loss
    if daily_pnl <= -abs(float(cfg["max_daily_loss"])):
        return RiskCheckResult(False, f"Daily loss limit reached (${daily_pnl:.2f} / -${cfg['max_daily_loss']:.2f}). Trading halted.", auto_halt=True, code="MAX_DAILY_LOSS")

    # 3. Maximum consecutive losses
    if consecutive_losses >= int(cfg["max_consecutive_losses"]):
        return RiskCheckResult(False, f"Max consecutive losses reached ({consecutive_losses}/{cfg['max_consecutive_losses']}). Trading halted.", auto_halt=True, code="MAX_CONSECUTIVE_LOSSES")

    # 4. Maximum trades per day
    if daily_trades >= int(cfg["max_trades_per_day"]):
        return RiskCheckResult(False, f"Max trades per day reached ({daily_trades}/{cfg['max_trades_per_day']}). Trading halted.", auto_halt=True, code="MAX_TRADES_PER_DAY")

    # 6. Maximum drawdown
    if peak_balance > 0:
        dd_pct = max(0.0, (peak_balance - balance) / peak_balance * 100.0)
        if dd_pct >= float(cfg["max_drawdown_pct"]):
            return RiskCheckResult(False, f"Maximum drawdown reached ({dd_pct:.2f}% / {cfg['max_drawdown_pct']:.1f}%). Trading halted.", auto_halt=True, code="MAX_DRAWDOWN")

    # 7. Cooldown after loss
    cooldown = int(cfg["cooldown_after_loss_sec"])
    if cooldown > 0 and last_loss_time is not None:
        elapsed = now - last_loss_time
        if elapsed < cooldown:
            remaining = int(cooldown - elapsed)
            return RiskCheckResult(False, f"Loss cooldown active ({remaining}s remaining).", code="LOSS_COOLDOWN")

    return RiskCheckResult(True, "All risk checks passed.", auto_halt=False, code="OK")
