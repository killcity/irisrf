"""The sign-in page: centered logo, user name, password (show / hide), authenticator code, Sign in. No scripts
from elsewhere, no inline event handlers; one small inline script for the show / hide button (allowed by its hash)."""

from __future__ import annotations

import base64
import hashlib
import html
import re

from .page import PAGE


def _icon() -> str:
    """The square IrisRF mascot from the page's logo (everything before the word mark), 200 x 200."""
    m = re.search(r'<svg[^>]*class="logo"[^>]*>(.*?)<path d="M265', PAGE, re.S)
    inner = m.group(1) if m else ""
    return ('<svg xmlns="http://www.w3.org/2000/svg" class="icon" role="img" aria-label="IrisRF" '
            f'viewBox="0 0 200 200">{inner}</svg>')


ICON = _icon()

SCRIPT = ("document.getElementById('eye').addEventListener('click',function(){var p=document.getElementById('pw');"
          "var s=p.type==='password';p.type=s?'text':'password';this.setAttribute('aria-pressed',s);"
          "this.setAttribute('aria-label',s?'Hide password':'Show password')});")
SCRIPT_HASH = "sha256-" + base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
CSP = (f"default-src 'none'; style-src 'unsafe-inline'; script-src '{SCRIPT_HASH}'; img-src data:; "
       "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")

STYLE = """
:root{--bg:#f6f4fc;--fg:#1d1830;--muted:#6c6588;--line:#cfc8e4;--field:#fff;--accent:#7b61ff;--btn:#7b61ff;--btnfg:#fff;--bad:#c2255c}
@media (prefers-color-scheme:dark){:root{--bg:#121119;--fg:#ece8f8;--muted:#a39dbb;--line:#5b566b;--field:#121119;--accent:#b8b2ff;--btn:#bcc3ff;--btnfg:#1b1f4a;--bad:#ff8fa8;color-scheme:dark}}
*{box-sizing:border-box}html,body{height:100%}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;display:flex;align-items:center;justify-content:center;padding:24px}
main{width:100%;max-width:420px;display:flex;flex-direction:column;align-items:center}
.icon{width:120px;height:120px;border-radius:28px;display:block;margin-bottom:22px}
h1{font-size:1.25rem;font-weight:500;margin:0 0 4px;text-align:center}
.sub{color:var(--muted);font-size:.9rem;margin:0 0 24px;text-align:center}
form{width:100%;display:grid;gap:16px}
.f{position:relative}
input{width:100%;height:56px;padding:0 16px;border:1px solid var(--line);border-radius:6px;background:var(--field);color:var(--fg);font:inherit;font-size:1.05rem}
input:focus{outline:none;border:2px solid var(--accent);padding:0 15px}
input::placeholder{color:var(--muted)}
#pw{padding-right:56px}
#eye{position:absolute;right:6px;top:6px;width:44px;height:44px;border:0;background:none;color:var(--muted);cursor:pointer;border-radius:22px;display:flex;align-items:center;justify-content:center}
#eye:focus-visible{outline:2px solid var(--accent)}
#eye[aria-pressed=true] .slash{display:block}.slash{display:none}
.row{display:flex;justify-content:flex-end;margin-top:4px}
button[type=submit]{height:48px;padding:0 32px;border:0;border-radius:24px;background:var(--btn);color:var(--btnfg);font:500 1.05rem system-ui,sans-serif;cursor:pointer}
button[type=submit]:focus-visible{outline:2px solid var(--fg);outline-offset:2px}
.err{width:100%;margin:0 0 4px;padding:10px 14px;border-radius:6px;border:1px solid var(--bad);color:var(--bad);font-size:.92rem}
.note{color:var(--muted);font-size:.85rem;text-align:center;margin:36px 0 0;max-width:420px}
"""

EYE = ('<svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 5C6.5 5 '
       '2.7 8.6 1 12c1.7 3.4 5.5 7 11 7s9.3-3.6 11-7c-1.7-3.4-5.5-7-11-7zm0 11a4 4 0 1 1 0-8 4 4 0 0 1 0 8zm0-6a2 2 0 1 0 '
       '0 4 2 2 0 0 0 0-4z"/><path class="slash" d="M3 3l18 18" stroke="currentColor" stroke-width="2"/></svg>')


def login_page(error: str = "", totp: bool = False, user: str = "") -> str:
    """No station details: the page is the first thing anyone who finds it sees."""
    e = html.escape
    err = f'<p class="err" role="alert">{e(error)}</p>' if error else ""
    code = ('<div class="f"><input name="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9 ]{6,7}" '
            'maxlength="7" placeholder="Authenticator code" aria-label="Authenticator code" required></div>') if totp else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>Sign in · IrisRF</title><style>{STYLE}</style></head><body><main>
{ICON}
<h1>Sign in to IrisRF</h1><p class="sub">Station control page</p>
{err}
<form method="post" action="/login" autocomplete="on">
<div class="f"><input name="user" autocomplete="username" placeholder="User name" aria-label="User name" value="{e(user)}" required autocapitalize="none" spellcheck="false"></div>
<div class="f"><input id="pw" name="password" type="password" autocomplete="current-password" placeholder="Password" aria-label="Password" required><button type="button" id="eye" aria-label="Show password" aria-pressed="false">{EYE}</button></div>
{code}
<div class="row"><button type="submit">Sign in</button></div>
</form>
<p class="note">Authorized operators only. This page controls an amateur radio station; every sign-in is logged.</p>
</main><script>{SCRIPT}</script></body></html>"""
