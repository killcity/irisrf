"""The page an invited person opens: pick a user name and password, scan the QR code into an authenticator app, type
one code, and optionally add a passkey. Same look as the sign-in page; one inline script, allowed by its hash."""

from __future__ import annotations

import base64
import hashlib
import html

from .login import ICON, STYLE

SCRIPT = r"""(function(){
var f=document.getElementById('setup'),m=document.getElementById('msg'),done=document.getElementById('done');
function dec(s){s=s.replace(/-/g,'+').replace(/_/g,'/');while(s.length%4)s+='=';return Uint8Array.from(atob(s),function(c){return c.charCodeAt(0)})}
function enc(x){return btoa(String.fromCharCode.apply(null,new Uint8Array(x))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'')}
f.addEventListener('submit',async function(ev){ev.preventDefault();m.textContent='';var b=f.querySelector('button[type=submit]');b.disabled=true;
 try{var r=await fetch('/invite/accept',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
  token:location.pathname.split('/').pop(),user:f.user.value,password:f.password.value,code:f.code.value})});
  var j=await r.json();if(!r.ok)throw new Error(j.error||'That didn\'t work.');
  f.hidden=true;document.getElementById('steps').hidden=true;done.hidden=false;document.getElementById('who').textContent=j.name;
  var pk=document.getElementById('pkbox');if(pk&&window.PublicKeyCredential&&location.origin===pk.dataset.site)pk.hidden=false;
 }catch(e){m.textContent=e.message}b.disabled=false});
var a=document.getElementById('pkadd');if(a)a.addEventListener('click',async function(){var s=document.getElementById('pkmsg');s.textContent='';a.disabled=true;
 try{var r=await fetch('/api/passkeys/start',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}),j=await r.json();if(!r.ok)throw new Error(j.error);
  var o=j.options;o.challenge=dec(o.challenge);o.user.id=dec(o.user.id);(o.excludeCredentials||[]).forEach(function(c){c.id=dec(c.id)});
  var c=await navigator.credentials.create({publicKey:o}),q=c.response;
  r=await fetch('/api/passkeys/finish',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:j.token,
   name:document.getElementById('pkname').value,credential:{id:c.id,rawId:enc(c.rawId),type:c.type,response:{clientDataJSON:enc(q.clientDataJSON),
   attestationObject:enc(q.attestationObject),transports:q.getTransports?q.getTransports():[]},clientExtensionResults:{}}})});
  j=await r.json();if(!r.ok)throw new Error(j.error);s.className='ok';s.textContent='Passkey added. Next time, use "Sign in with a passkey".';a.hidden=true;
 }catch(e){s.className='bad';s.textContent=e&&e.name==='NotAllowedError'?'Cancelled.':'Couldn\'t add it: '+((e&&e.message)||e)}a.disabled=false});
})();"""
SCRIPT_HASH = "sha256-" + base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
CSP = (f"default-src 'none'; style-src 'unsafe-inline'; script-src '{SCRIPT_HASH}'; img-src data:; connect-src 'self'; "
       "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")

EXTRA = """
ol{margin:0 0 20px;padding-left:1.2em;color:var(--muted);font-size:.92rem;width:100%}ol li{margin:4px 0}
.qr{display:flex;flex-direction:column;align-items:center;gap:8px;margin:4px 0 6px}
.qr img{width:200px;height:200px;border-radius:8px;background:#fff}
.key{font:600 .95rem ui-monospace,monospace;letter-spacing:.06em;word-break:break-all;text-align:center;user-select:all}
.hint{color:var(--muted);font-size:.85rem;text-align:center;margin:0}
#msg,#pkmsg{font-size:.92rem;text-align:center;margin:0}#msg,.bad{color:var(--bad)}.ok{color:var(--accent)}
#done{width:100%;display:grid;gap:14px;text-align:center}
.btn2{display:inline-flex;align-items:center;justify-content:center;height:48px;padding:0 28px;border-radius:24px;
 background:var(--btn);color:var(--btnfg);text-decoration:none;font:500 1.05rem system-ui,sans-serif;border:0;cursor:pointer}
.ghost{background:none;color:var(--fg);border:1px solid var(--line)}
"""


def _page(body: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<meta name="referrer" content="no-referrer">
<title>Set up · IrisRF</title><style>{STYLE}{EXTRA}</style></head><body><main>
{ICON}
{body}
</main><script>{SCRIPT}</script></body></html>"""


def invite_page(role: str, qr: str, secret: str, site: str | None) -> str:
    e = html.escape
    what = "switch the assistant on and off" if role == "operator" else "use every part of the page"
    key = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
    pk = (f'<div id="pkbox" data-site="{e(site)}" hidden><p class="hint">Optional: a passkey signs you in with your '
          'fingerprint, face or device PIN instead of the password and code.</p>'
          '<div class="f"><input id="pkname" maxlength="40" placeholder="Name this device (e.g. iPhone)" '
          'aria-label="Passkey name"></div><button type="button" class="btn2 ghost" id="pkadd">Add a passkey</button>'
          '<p id="pkmsg" role="status"></p></div>') if site else ""
    return _page(f"""<h1>Set up your IrisRF login</h1>
<p class="sub">You've been invited to {e(what)}.</p>
<ol id="steps"><li>Pick a user name and a password (at least 12 characters).</li>
<li>Open your authenticator app (Google Authenticator, Microsoft Authenticator, Authy, 1Password...), add an account
and scan the code below.</li><li>Type the 6-digit code the app shows, and create your login.</li></ol>
<form id="setup" autocomplete="off">
<div class="f"><input name="user" autocomplete="username" placeholder="User name" aria-label="User name" required autocapitalize="none" spellcheck="false" maxlength="24"></div>
<div class="f"><input name="password" type="password" autocomplete="new-password" placeholder="Password (12 or more characters)" aria-label="Password" required minlength="12"></div>
<div class="qr"><img src="{qr}" alt="QR code for your authenticator app"><p class="hint">Can't scan it? Enter this key in the app:</p>
<div class="key">{e(key)}</div></div>
<div class="f"><input name="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9 ]{{6,7}}" maxlength="7" placeholder="6-digit code from the app" aria-label="Code from the authenticator app" required></div>
<p id="msg" role="alert"></p>
<div class="row"><button type="submit">Create my login</button></div>
</form>
<div id="done" hidden><p>You're all set, <b id="who"></b>. Sign in with your user name, password and a code from the app.</p>
{pk}<a class="btn2" href="/">Open IrisRF</a></div>
<p class="note">This link works once and expires 24 hours after it was made.</p>""")


def expired_page() -> str:
    return _page('<h1>This invitation has expired</h1><p class="sub">It was already used, or it is more than 24 hours '
                 'old. Ask for a new one.</p>')
