"""The usage meter: what this station used (from its own records), and optionally the provider account's own figures.

Local figures, for today, the last 7 days and this month: answers on the air, calls to the AI backend, audio sent
to it and received from it (minutes), speech-to-text minutes (the background transcript and, with the pipeline
backend, the questions), tool calls, and token counts when the backend reports them. No prices: plans differ.

Provider account usage needs an admin or management key, entered on the web page. Keys are kept in
``<data_dir>/secrets/provider-keys.json`` (mode 0600) and are never sent back to the page. Each provider is read at
most every ``usage.refresh_min`` minutes, in the background; a failure is shown on the page and changes nothing else.

* xAI (management API): this billing cycle's invoice preview against the team's spending limit, as a percentage.
* OpenAI (``/v1/organization/costs``, admin key): this month's total in USD.
* Anthropic (``/v1/organizations/analytics/cost``, admin key; the legacy ``cost_report`` as a fallback): this
  month's total in USD.
"""

from __future__ import annotations

import calendar
import json
import os
import threading
import time
import urllib.parse
from collections.abc import Callable

from .backends.http import get_json

PROVIDERS = ("xai", "openai", "anthropic")
NAMES = {"xai": "xAI", "openai": "OpenAI", "anthropic": "Anthropic"}
XAI_MGMT = "https://management-api.x.ai"
OPENAI_API = "https://api.openai.com"
ANTHROPIC_API = "https://api.anthropic.com"
ANTHROPIC_ANALYTICS_BETA = "analytics-usage-cost-2026-08-24"


# ---------------------------------------------------------------- local figures
def period_starts(now: float) -> dict[str, float]:
    lt = time.localtime(now)
    return {"today": time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)),
            "week": now - 7 * 86400,
            "month": time.mktime((lt.tm_year, lt.tm_mon, 1, 0, 0, 0, 0, 0, -1))}


def summary(recs: list[dict], now: float | None = None, stt_min_s: float | None = None) -> dict:
    """``stt_min_s``: the background transcript's shortest transmission (None: no background transcript)."""
    now = time.time() if now is None else now
    out = {}
    for period, since in period_starts(now).items():
        rs = [r for r in recs if (r.get("t") or 0) >= since]
        ai = [r for r in rs if r.get("asked")]
        tools: dict[str, int] = {}
        for r in ai:
            for t in r.get("tools") or []:
                tools[t] = tools.get(t, 0) + 1
        tok = [r["tokens"] for r in ai if r.get("tokens")]
        stt = sum(r.get("secs_rx") or 0 for r in rs if stt_min_s is not None and (r.get("secs_rx") or 0) >= stt_min_s)
        stt += sum(r.get("stt_s") or 0 for r in ai)
        out[period] = {
            "answers": sum(1 for r in rs if r.get("transmitted")),
            "ai_calls": len(ai),
            "audio_in_min": round(sum(r.get("secs_q") or 0 for r in ai) / 60, 1),
            "audio_out_min": round(sum(r.get("secs_a") or 0 for r in ai) / 60, 1),
            "on_air_min": round(sum(r.get("secs_tx") or 0 for r in rs if r.get("transmitted")) / 60, 1),
            "stt_min": round(stt / 60, 1),
            "tools": tools,
            "tokens_in": sum(t.get("input_tokens", 0) for t in tok),
            "tokens_out": sum(t.get("output_tokens", 0) for t in tok),
            "tokens_total": sum(t.get("total_tokens", 0) for t in tok),
            "tokens_reported": len(tok),
        }
    return out


# ---------------------------------------------------------------- keys (secrets: 0600 file, never sent back)
class KeyStore:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()

    def _read(self) -> dict:
        try:
            with open(self.path) as f:
                d = json.load(f)
            return {k: v for k, v in d.items() if k in PROVIDERS and isinstance(v, str) and v}
        except (OSError, ValueError):
            return {}

    def get(self, provider: str) -> str:
        return self._read().get(provider, "")

    def which(self) -> dict[str, bool]:
        """Which providers have a key: the only thing the web page learns about them."""
        d = self._read()
        return {p: p in d for p in PROVIDERS}

    def set(self, provider: str, key: str) -> None:
        """An empty key removes it."""
        if provider not in PROVIDERS:
            raise ValueError("unknown provider")
        key = key.strip()
        if key and (len(key) < 20 or len(key) > 300 or any(c.isspace() or not c.isprintable() for c in key)):
            raise ValueError("that doesn't look like an admin or management key")
        with self._lock:
            d = self._read()
            if key:
                d[provider] = key
            else:
                d.pop(provider, None)
            os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
            tmp = self.path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(d, f)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)


# ---------------------------------------------------------------- provider account usage
Get = Callable[[str, dict], dict]   # (url, headers) -> JSON


def _get(url: str, headers: dict) -> dict:
    return get_json(url, headers, timeout=15)


def _cents(x) -> float | None:
    """xAI's money fields: a number or {"val": ...} in US cents (the wrapper form is what the deployed prototype
    saw; not in the public docs we could find)."""
    x = x.get("val") if isinstance(x, dict) else x
    try:
        return float(x) if x not in (None, "") else None
    except (TypeError, ValueError):
        return None


def month_start_utc(now: float) -> int:
    g = time.gmtime(now)
    return calendar.timegm((g.tm_year, g.tm_mon, 1, 0, 0, 0))


def _iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def xai_usage(key: str, team: str = "", get: Get = _get) -> dict:
    """Percent of the monthly spending limit used this billing cycle (management key with read access to billing).
    Endpoints per xAI's management API docs; field names (teamId, coreInvoice.amountBeforeVat,
    effectiveSpendingLimit, spendingLimits.effectiveSl, billingCycle) as the prototype saw them: not verified
    against published docs."""
    h = {"Authorization": f"Bearer {key}"}
    if not team:
        v = get(f"{XAI_MGMT}/auth/management-keys/validation", h)
        team = v.get("teamId") or v.get("team_id") or ""
        if not team:
            raise RuntimeError("no team ID: enter it on the web page (console.x.ai)")
    t = urllib.parse.quote(team, safe="")
    pv = get(f"{XAI_MGMT}/v1/billing/teams/{t}/postpaid/invoice/preview", h)
    spend = _cents((pv.get("coreInvoice") or {}).get("amountBeforeVat"))
    limit = _cents(pv.get("effectiveSpendingLimit"))
    if not limit:
        sl = get(f"{XAI_MGMT}/v1/billing/teams/{t}/postpaid/spending-limits", h)
        limit = _cents((sl.get("spendingLimits") or sl).get("effectiveSl"))
    bc = pv.get("billingCycle") or {}
    cycle = f"{bc.get('year')}-{int(bc.get('month') or 0):02d}" if bc.get("year") else None
    return {"spend_usd": None if spend is None else round(spend / 100, 2),
            "limit_usd": round(limit / 100, 2) if limit else None,
            "percent": round(100 * spend / limit, 1) if spend is not None and limit else None, "cycle": cycle}


def openai_usage(key: str, now: float | None = None, get: Get = _get) -> dict:
    """This month's (UTC) costs in USD with an admin key: GET /v1/organization/costs, daily buckets, summing
    data[].results[].amount.value (field names from OpenAI's API reference)."""
    now = time.time() if now is None else now
    h = {"Authorization": f"Bearer {key}"}
    q = {"start_time": month_start_utc(now), "bucket_width": "1d", "limit": 31}
    total, page = 0.0, None
    for _ in range(10):
        url = f"{OPENAI_API}/v1/organization/costs?" + urllib.parse.urlencode({**q, **({"page": page} if page else {})})
        r = get(url, h)
        for b in r.get("data") or []:
            for res in b.get("results") or []:
                total += float((res.get("amount") or {}).get("value") or 0)
        page = r.get("next_page")
        if not r.get("has_more") or not page:
            break
    return {"spend_usd": round(total, 2), "cycle": time.strftime("%Y-%m", time.gmtime(now))}


def anthropic_usage(key: str, now: float | None = None, get: Get = _get) -> dict:
    """This month's (UTC) cost in USD with an Admin API key (sk-ant-admin...). The Usage and Cost Analytics API
    (GET /v1/organizations/analytics/cost, beta header) is the current one: without a bucket width each row covers
    the whole range, ``amount`` is a decimal string in cents. Falls back to the legacy GET
    /v1/organizations/cost_report (data[].results[].amount, also cents; it stops at the last UTC midnight)."""
    now = time.time() if now is None else now
    h = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    start = _iso(month_start_utc(now))
    try:
        total, page = 0.0, None
        for _ in range(10):
            q = {"starting_at": start, **({"page": page} if page else {})}
            r = get(f"{ANTHROPIC_API}/v1/organizations/analytics/cost?" + urllib.parse.urlencode(q),
                    {**h, "anthropic-beta": ANTHROPIC_ANALYTICS_BETA})
            total += sum(float(row.get("amount") or 0) for row in r.get("data") or [])
            page = r.get("next_page")
            if not r.get("has_more") or not page:
                break
        src = "analytics"
    except Exception as first:
        try:
            total, page = 0.0, None
            for _ in range(10):
                q = {"starting_at": start, "bucket_width": "1d", "limit": 31, **({"page": page} if page else {})}
                r = get(f"{ANTHROPIC_API}/v1/organizations/cost_report?" + urllib.parse.urlencode(q), h)
                for b in r.get("data") or []:
                    total += sum(float(res.get("amount") or 0) for res in b.get("results") or [])
                page = r.get("next_page")
                if not r.get("has_more") or not page:
                    break
            src = "cost_report"
        except Exception:
            raise first from None
    return {"spend_usd": round(total / 100, 2), "cycle": time.strftime("%Y-%m", time.gmtime(now)), "source": src}


class ProviderMeter:
    """Provider figures, fetched in the background and cached: ``state()`` never waits on the network."""

    def __init__(self, keys: KeyStore, team_id: Callable[[], str] = lambda: "", refresh_s: float = 900.0,
                 get: Get = _get, log=None):
        self.keys, self.team_id, self.refresh_s, self.get = keys, team_id, refresh_s, get
        self.log = log or (lambda *a: None)
        self._data: dict[str, dict] = {}
        self._t = 0.0
        self._busy = threading.Lock()

    def refresh_soon(self) -> None:
        self._t = 0.0

    def refresh(self) -> None:
        """Fetch every provider that has a key (blocking). Failures are kept as the provider's error."""
        if not self._busy.acquire(blocking=False):
            return
        try:
            data = {}
            for p, has in self.keys.which().items():
                if not has:
                    continue
                d = {"provider": p, "name": NAMES[p], "checked": time.strftime("%H:%M")}
                try:
                    key = self.keys.get(p)
                    if p == "xai":
                        d.update(xai_usage(key, self.team_id(), self.get))
                    elif p == "openai":
                        d.update(openai_usage(key, get=self.get))
                    else:
                        d.update(anthropic_usage(key, get=self.get))
                except Exception as e:
                    msg = str(e)
                    for k in self.keys._read().values():   # never echo a key, even if a provider sends one back
                        msg = msg.replace(k, "…")
                    msg = msg[:160]
                    d["error"] = msg or type(e).__name__
                    self.log(f"{NAMES[p]} usage: couldn't read ({d['error'][:100]})")
                data[p] = d
            self._data, self._t = data, time.time()
        finally:
            self._busy.release()

    def state(self) -> list[dict]:
        which = self.keys.which()
        if any(which.values()) and time.time() - self._t > self.refresh_s:
            self._t = time.time()   # one refresh at a time
            threading.Thread(target=self.refresh, daemon=True, name="provider-usage").start()
        return [self._data.get(p) or {"provider": p, "name": NAMES[p], "pending": True}
                for p in PROVIDERS if which.get(p)]
