"""The web page (embedded so the package needs no static files except the icons). Status, on/off, recent questions
with playback, frequency activity, statistics, sounds, live settings and the log."""

PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IrisRF</title><link rel="icon" href="/assets/favicon.ico"><link rel="apple-touch-icon" href="/assets/icon-180.png">
<style>
:root{--bg:#f6f4fc;--panel:#fff;--fg:#1d1830;--muted:#6c6588;--line:#e4dff2;--accent:#7b61ff;--accent2:#ff4d6d;--grad:linear-gradient(135deg,#7b61ff,#ff4d6d);--ink:#fff;--warn:#e0668a;--bad:#c2255c;--onair:#ff4d6d;--ok:#7b61ff}
@media (prefers-color-scheme:dark){:root{--bg:#110e1b;--panel:#1b1729;--fg:#ece8f8;--muted:#9c95b8;--line:#2e2844;--accent:#a08cff;--accent2:#ff6f8f;--grad:linear-gradient(135deg,#7b61ff,#ff4d6d);--ink:#fff;--warn:#ff8fb0;--bad:#ff6f8f;--onair:#ff6f8f;--ok:#a08cff;color-scheme:dark}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,-apple-system,sans-serif;padding:16px max(16px,env(safe-area-inset-left)) 40px max(16px,env(safe-area-inset-right))}
main{max-width:920px;margin:0 auto;display:grid;gap:14px;grid-template-columns:minmax(0,1fr)}
h1{font-size:1.35rem;margin:0;line-height:0}.logo{height:40px;width:auto;display:block;color:var(--fg)}h2{font-size:1rem;margin:0 0 8px}
.top{display:flex;align-items:center;gap:14px;flex-wrap:wrap}.top .sub{color:var(--muted);font-size:.9rem}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px;min-width:0}
.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr))}.grid>*{min-width:0}
.pill{display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:999px;font-weight:600;font-size:.85rem;border:1px solid var(--line)}
.dot{width:9px;height:9px;border-radius:50%;background:var(--muted)}.on .dot{background:var(--accent)}.off .dot{background:var(--bad)}.air .dot{background:var(--onair)}
.switch{margin-left:auto;font:600 1rem system-ui;padding:12px 18px;border-radius:10px;border:0;cursor:pointer;background:var(--grad);color:var(--ink);box-shadow:0 4px 14px rgba(123,97,255,.25)}
.switch.off{background:var(--panel);color:var(--bad);border:2px solid var(--bad);box-shadow:none}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}.stat{text-align:center}.stat b{display:block;font-size:1.4rem;font-variant-numeric:tabular-nums}.stat span{color:var(--muted);font-size:.8rem}
.qa{display:grid;gap:8px;max-height:560px;overflow:auto}.q{border-top:1px solid var(--line);padding-top:8px}.q:first-child{border-top:0;padding-top:0}
.q .meta{color:var(--muted);font-size:.8rem;display:flex;gap:8px;flex-wrap:wrap;align-items:center}.q .heard{font-weight:600}.q .ans{margin-top:2px}
.tag{font-size:.75rem;font-weight:700;padding:1px 7px;border-radius:6px;border:1px solid currentColor}.tag.tx{color:var(--accent)}.tag.no{color:var(--warn)}
audio{height:30px;max-width:100%}
label{display:grid;gap:4px;font-size:.88rem;color:var(--muted)}label span.v{color:var(--fg);font-variant-numeric:tabular-nums}
select,input[type=range]{width:100%}select{padding:6px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg);font:inherit}
.settings{display:grid;gap:12px}.row2{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.log{font:12px/1.4 ui-monospace,monospace;max-height:260px;overflow:auto;white-space:pre-wrap;color:var(--muted)}
.saved{color:var(--accent);font-size:.85rem;min-height:1.2em}
.sub2{color:var(--muted);font-size:.8rem;margin:-4px 0 8px}.chart svg{width:100%;height:150px;display:block}
.k{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 3px 0 8px;vertical-align:-1px}.k.a{background:var(--accent)}.k.o{background:var(--warn)}.k.w{background:var(--muted)}.k.wk{background:#3fa9ff}.k.g{background:var(--accent)}
.hbars{display:grid;gap:6px}.hb{display:grid;grid-template-columns:110px 1fr 34px;gap:8px;align-items:center;font-size:.85rem}.hb .bar{height:12px;border-radius:4px;background:var(--grad)}.hb .n{text-align:right;font-variant-numeric:tabular-nums;color:var(--muted)}
.calls{width:100%;border-collapse:collapse;font-size:.88rem;font-variant-numeric:tabular-nums}.calls th{text-align:left;color:var(--muted);font-weight:600;padding:4px 6px;border-bottom:1px solid var(--line)}.calls td{padding:5px 6px;border-bottom:1px solid var(--line)}.calls td:first-child{font-weight:700;font-family:ui-monospace,monospace}
.sounds{display:grid;gap:8px}.snd{display:grid;grid-template-columns:44px 1fr auto;gap:10px;align-items:center;padding:6px;border-radius:10px;border:1px solid var(--line)}
.snd.sel{border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}.snd b{display:block}.snd small{color:var(--muted)}
.snd .play{width:44px;height:44px;border-radius:50%;border:1px solid var(--line);background:var(--bg);color:var(--fg);font-size:1rem;cursor:pointer}
.snd .use{min-height:40px;padding:0 14px;border-radius:8px;border:1px solid var(--accent);background:transparent;color:var(--accent);font-weight:600;cursor:pointer}
.snd.sel .use{background:var(--grad);border-color:transparent;color:var(--ink)}
#toast{position:fixed;left:50%;bottom:calc(20px + env(safe-area-inset-bottom));transform:translateX(-50%);background:var(--grad);color:var(--ink);padding:10px 16px;border-radius:10px;font-weight:600;opacity:0;transition:opacity .3s;z-index:20}#toast.bad{background:var(--bad);color:#fff}
.falses{display:grid;gap:6px;font-size:.85rem}.falses div{border-left:3px solid var(--warn);padding-left:8px}
.switch{min-height:48px}select{min-height:40px}input[type=range]{min-height:32px}
@media (max-width:520px){.stats{grid-template-columns:repeat(2,1fr)}.row2{grid-template-columns:1fr}.top h1{font-size:1.2rem}.switch{flex:1 1 100%;margin-left:0}.hb{grid-template-columns:90px 1fr 30px}}
header.sticky{position:sticky;top:0;z-index:5;background:var(--bg);padding:6px 0 0;display:grid;gap:10px}
.tabs{display:flex;gap:4px;overflow-x:auto;border-bottom:1px solid var(--line);scrollbar-width:none}.tabs::-webkit-scrollbar{display:none}
.tabs button{flex:0 0 auto;min-height:44px;padding:0 14px;border:0;border-bottom:3px solid transparent;background:none;color:var(--muted);font:600 .95rem system-ui;cursor:pointer}
.tabs button.on{color:var(--fg);border-image:var(--grad) 1;border-bottom-style:solid}
section{display:grid;gap:14px}section[hidden]{display:none}
.btn{min-height:44px;padding:0 16px;border:0;border-radius:10px;background:var(--grad);color:var(--ink);font:600 .95rem system-ui;cursor:pointer}.btn.ghost{background:none;color:var(--fg);border:1px solid var(--line)}
.days{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0 10px}.days button{min-width:46px;min-height:40px;border-radius:20px;border:1px solid var(--line);background:none;color:var(--muted);font:600 .85rem system-ui;cursor:pointer}.days button.on{background:var(--grad);color:var(--ink);border-color:transparent}
.wins{display:grid;gap:8px;margin-bottom:10px}.win{display:flex;gap:8px;align-items:center}.win input{min-height:40px;border-radius:8px;border:1px solid var(--line);background:var(--panel);color:var(--fg);padding:0 8px;font:inherit}.win button{min-height:40px;border:0;background:none;color:var(--muted);font-size:1.1rem;cursor:pointer}
.txt{width:100%;min-height:40px;border-radius:8px;border:1px solid var(--line);background:var(--panel);color:var(--fg);padding:0 10px;font:inherit}
.calls.use td:first-child{font-family:inherit;font-weight:600}.btns{display:flex;gap:10px;flex-wrap:wrap}.prov{display:grid;gap:4px;margin-bottom:10px;font-size:.9rem}.prov .err{color:var(--bad)}
textarea,#an_role{width:100%;border-radius:8px;border:1px solid var(--line);background:var(--panel);color:var(--fg);padding:8px;font:inherit}
.preview{padding:10px 12px;border-radius:10px;background:var(--bg);border:1px solid var(--line);font-size:.92rem}
.subtabs{display:flex;gap:6px;margin:0 0 12px;flex-wrap:wrap}.subtabs button,.ranges button{font:600 .9rem system-ui;padding:7px 14px;border-radius:16px;border:1px solid var(--line);background:transparent;color:var(--muted);cursor:pointer}
.subtabs button.on,.ranges button.on{background:#e8e8ea;color:#111;border-color:#e8e8ea}.ranges{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin:8px 0}
.btn2{margin-left:auto;font:600 .9rem system-ui;padding:7px 14px;border-radius:16px;border:1px solid var(--line);color:var(--fg);text-decoration:none}.chart.tall svg{height:240px}
.markrow{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:10px 0}.tiles{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin-top:10px}.tiles div{display:flex;flex-direction:column}.tiles b{font-size:1.4rem}.tiles span{color:var(--muted);font-size:.85rem}
.plug{padding:10px 0;border-top:1px solid var(--line)}.plug:first-child{border-top:0}.pill{font-size:.75rem;padding:2px 8px;border-radius:10px;border:1px solid var(--line);color:var(--muted)}.pill.ok{background:#e8e8ea;color:#111;border-color:#e8e8ea}
textarea{width:100%;box-sizing:border-box;padding:8px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg);font:13px/1.4 ui-monospace,monospace}
@media (min-width:1000px){main{max-width:1180px;padding-left:212px;box-sizing:border-box}
 .tabs{position:fixed;top:84px;bottom:16px;left:max(16px,calc((100vw - 1180px)/2));width:188px;flex-direction:column;gap:2px;border:0;border-right:1px solid var(--line);padding:0 12px 0 0;overflow-y:auto;box-sizing:border-box}
 .tabs button{text-align:left;min-height:38px;border:0;border-radius:10px;padding:0 12px}
 .tabs button.on{background:var(--panel);color:var(--fg);border:0;border-image:none;box-shadow:inset 3px 0 0 var(--accent)}
 .tabs button:hover{color:var(--fg)}}
.tgl-row{display:flex;align-items:center;gap:12px}.tgl-row .tgl-txt{flex:1}.tgl-hint{display:block;color:var(--muted);font-size:.85rem;font-weight:400}
.tgl{flex:none;position:relative;width:52px;height:30px;border-radius:15px;border:0;padding:0;cursor:pointer;background:#3a3a3e;transition:background .15s}
.tgl::after{content:"";position:absolute;top:3px;left:3px;width:24px;height:24px;border-radius:50%;background:#8e8e93;transition:left .15s,background .15s}
.tgl.on{background:#e8e8ea}.tgl.on::after{left:25px;background:#111}
.tgl:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
</style></head><body><main>
<header class="sticky"><div class="top"><h1><svg xmlns="http://www.w3.org/2000/svg" class="logo" role="img" aria-label="IrisRF" viewBox="0 0 587 200"><defs><linearGradient id="rfg" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#3fa9ff"/><stop offset=".5" stop-color="#7b61ff"/><stop offset="1" stop-color="#ff4d6d"/></linearGradient></defs><defs><linearGradient id="t" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#7b61ff"/><stop offset="1" stop-color="#ff4d6d"/></linearGradient></defs><rect width="200" height="200" rx="46" fill="url(#t)"/><g transform="translate(100,66) scale(0.82)"><line x1="0" y1="-30" x2="0" y2="-44" stroke="#fff" stroke-width="4.5" stroke-linecap="round"/><path transform="translate(0,-46) scale(0.9)" d="M0,6 C-8,-2 -10,-8 -5,-11 C-2,-13 0,-11 0,-8 C0,-11 2,-13 5,-11 C10,-8 8,-2 0,6 Z" fill="#fff"/><path d="M8.4,-42.9 A11,11 0 0 0 8.4,-57.1" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" opacity="0.95"/><path d="M-8.4,-57.1 A11,11 0 0 0 -8.4,-42.9" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" opacity="0.95"/><path d="M14.6,-37.8 A19,19 0 0 0 14.6,-62.2" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" opacity="0.6"/><path d="M-14.6,-62.2 A19,19 0 0 0 -14.6,-37.8" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" opacity="0.6"/><rect x="-40" y="-31" width="80" height="62" rx="29" fill="#fff"/><rect x="-31" y="-22" width="62" height="43" rx="20" fill="#ffffff" stroke="#e3dbf5" stroke-width="2.5"/><path d="M-20,2 Q-13,-8 -6,2" stroke="#2a2240" stroke-width="3.4" fill="none" stroke-linecap="round"/><path d="M-19,0 l-3.5,-3.5 M-16.5,-3.5 l-2.5,-4.5" stroke="#2a2240" stroke-width="2.2" stroke-linecap="round"/><path d="M6,2 Q13,-8 20,2" stroke="#2a2240" stroke-width="3.4" fill="none" stroke-linecap="round"/><path d="M19,0 l3.5,-3.5 M16.5,-3.5 l2.5,-4.5" stroke="#2a2240" stroke-width="2.2" stroke-linecap="round"/><path d="M-8,9 Q0,18 8,9 Z" fill="#ff6f9c"/><path transform="translate(-23,10) scale(0.55)" d="M0,6 C-8,-2 -10,-8 -5,-11 C-2,-13 0,-11 0,-8 C0,-11 2,-13 5,-11 C10,-8 8,-2 0,6 Z" fill="#ff8fb1"/><path transform="translate(23,10) scale(0.55)" d="M0,6 C-8,-2 -10,-8 -5,-11 C-2,-13 0,-11 0,-8 C0,-11 2,-13 5,-11 C10,-8 8,-2 0,6 Z" fill="#ff8fb1"/><g transform="translate(27,-27) rotate(18) scale(0.8)"><path d="M0,0 C-12,-12 -22,-5 -19,5 C-15,14 -5,7 0,0 Z M0,0 C12,-12 22,-5 19,5 C15,14 5,7 0,0 Z" fill="#fff" stroke="#ff4d6d" stroke-width="3"/><circle r="5" fill="#ff4d6d"/></g></g><rect x="95" y="92" width="10" height="8" rx="3" fill="#fff"/><rect x="83" y="99" width="34" height="26" rx="11" fill="#fff"/><path transform="translate(100,113) scale(0.7)" d="M0,6 C-8,-2 -10,-8 -5,-11 C-2,-13 0,-11 0,-8 C0,-11 2,-13 5,-11 C10,-8 8,-2 0,6 Z" fill="#ff4d6d"/><path d="M84,122 L70,148 Q100,156 130,148 L116,122 Z" fill="#ffb3cf" stroke="#fff" stroke-width="3" stroke-linejoin="round"/><path d="M78,140 Q100,146 122,140" stroke="#fff" stroke-width="2" fill="none" opacity=".8"/><rect x="88" y="150" width="8" height="18" rx="4" fill="#fff"/><rect x="104" y="150" width="8" height="18" rx="4" fill="#fff"/><ellipse cx="91" cy="169" rx="8" ry="4.5" fill="#fff"/><ellipse cx="109" cy="169" rx="8" ry="4.5" fill="#fff"/><path d="M83,104 Q70,114 70,126" stroke="#fff" stroke-width="7" fill="none" stroke-linecap="round"/><circle cx="70" cy="128" r="5" fill="#fff"/><path d="M117,104 Q128,110 130,120" stroke="#fff" stroke-width="7" fill="none" stroke-linecap="round"/><rect x="124" y="98" width="16" height="30" rx="4" fill="#2a2240" stroke="#fff" stroke-width="3"/><line x1="136" y1="98" x2="136" y2="80" stroke="#fff" stroke-width="3.5" stroke-linecap="round"/><rect x="128" y="103" width="8" height="6" rx="1.5" fill="#8ff5ff"/><path d="M144.4,84.1 A11,11 0 0 0 144.4,69.9" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" opacity="0.95"/><path d="M127.6,69.9 A11,11 0 0 0 127.6,84.1" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" opacity="0.95"/><path d="M150.6,89.2 A19,19 0 0 0 150.6,64.8" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" opacity="0.6"/><path d="M121.4,64.8 A19,19 0 0 0 121.4,89.2" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" opacity="0.6"/><path d="M265.78125 60.6953125V148.0H247.91015625V60.6953125ZM279.19140625 148.0V82.4921875H296.18359375V93.91796875H296.88671875Q298.703125 87.82421875 302.951171875 84.71875Q307.19921875 81.61328125 312.70703125 81.61328125Q314.0546875 81.61328125 315.63671875 81.759765625Q317.21875 81.90625 318.390625 82.19921875V97.90234375Q317.21875 97.4921875 314.9921875 97.2578125Q312.765625 97.0234375 310.7734375 97.0234375Q306.7890625 97.0234375 303.56640625 98.751953125Q300.34375 100.48046875 298.556640625 103.556640625Q296.76953125 106.6328125 296.76953125 110.734375V148.0ZM326.05859375 148.0V82.4921875H343.63671875V148.0ZM334.84765625 73.9375Q330.86328125 73.9375 328.05078125 71.30078125Q325.23828125 68.6640625 325.23828125 64.9140625Q325.23828125 61.1640625 328.05078125 58.52734375Q330.86328125 55.890625 334.84765625 55.890625Q338.83203125 55.890625 341.673828125 58.498046875Q344.515625 61.10546875 344.515625 64.9140625Q344.515625 68.6640625 341.673828125 71.30078125Q338.83203125 73.9375 334.84765625 73.9375ZM382.59375 149.2890625Q374.68359375 149.2890625 368.58984375 147.033203125Q362.49609375 144.77734375 358.62890625 140.470703125Q354.76171875 136.1640625 353.6484375 130.0703125L369.99609375 127.2578125Q371.28515625 131.828125 374.5078125 134.11328125Q377.73046875 136.3984375 383.12109375 136.3984375Q388.16015625 136.3984375 391.060546875 134.494140625Q393.9609375 132.58984375 393.9609375 129.66015625Q393.9609375 127.08203125 391.880859375 125.44140625Q389.80078125 123.80078125 385.5234375 122.921875L374.21484375 120.578125Q364.72265625 118.64453125 360.03515625 113.986328125Q355.34765625 109.328125 355.34765625 102.00390625Q355.34765625 95.67578125 358.8046875 91.134765625Q362.26171875 86.59375 368.4140625 84.1328125Q374.56640625 81.671875 382.88671875 81.671875Q390.62109375 81.671875 396.3046875 83.810546875Q401.98828125 85.94921875 405.50390625 89.875Q409.01953125 93.80078125 410.19140625 99.1328125L394.60546875 101.88671875Q393.609375 98.546875 390.767578125 96.408203125Q387.92578125 94.26953125 383.12109375 94.26953125Q378.78515625 94.26953125 375.85546875 96.0859375Q372.92578125 97.90234375 372.92578125 100.94921875Q372.92578125 103.41015625 374.830078125 105.109375Q376.734375 106.80859375 381.36328125 107.74609375L393.140625 110.08984375Q402.6328125 112.0234375 407.26171875 116.388671875Q411.890625 120.75390625 411.890625 127.78515625Q411.890625 134.23046875 408.140625 139.064453125Q404.390625 143.8984375 397.798828125 146.59375Q391.20703125 149.2890625 382.59375 149.2890625Z" fill="currentColor"/><path d="M431.828125 148.0V60.6953125H460.3046875Q469.5625 60.6953125 475.83203125 64.064453125Q482.1015625 67.43359375 485.294921875 73.3515625Q488.48828125 79.26953125 488.48828125 87.00390625Q488.48828125 94.62109375 485.294921875 100.48046875Q482.1015625 106.33984375 475.861328125 109.62109375Q469.62109375 112.90234375 460.36328125 112.90234375H436.45703125V105.40234375H460.01171875Q466.80859375 105.40234375 471.26171875 103.1171875Q475.71484375 100.83203125 477.970703125 96.701171875Q480.2265625 92.5703125 480.2265625 87.00390625Q480.2265625 81.26171875 477.970703125 77.04296875Q475.71484375 72.82421875 471.232421875 70.48046875Q466.75 68.13671875 459.953125 68.13671875H440.1484375V148.0ZM482.51171875 148.0 461.30078125 108.56640625H470.67578125L492.12109375 148.0ZM507.94140625 148.0V60.6953125H558.7421875V68.13671875H516.26171875V101.30078125H554.69921875V108.7421875H516.26171875V148.0Z" fill="url(#rfg)"/></svg></h1><span id="status" class="pill"><span class="dot"></span><span id="statustext">…</span></span>
<span class="sub" id="lastrx"></span><button id="toggle" class="switch">…</button></div>
<nav class="tabs" role="tablist"><button data-t="live">Live</button><button data-t="repeater">Repeater</button><button data-t="stats">Stats</button><button data-t="sounds">Sounds</button><button data-t="announce">Announcements</button><button data-t="settings">Settings</button><button data-t="plugins">Plugins</button><button data-t="requests">Requests</button><button data-t="people">People</button><button data-t="account">Account</button><button data-t="log">Log</button></nav></header>
<section data-tab="live"><div class="card"><div class="stats">
<div class="stat"><b id="s_q">0</b><span>questions today</span></div><div class="stat"><b id="s_a">0</b><span>answered</span></div>
<div class="stat"><b id="s_f">0</b><span>false triggers</span></div><div class="stat"><b id="s_r">0</b><span>refused</span></div></div></div>
<div class="card"><h2>Recent questions</h2><div class="qa" id="qa"><div class="sub">Nothing yet today.</div></div></div><div class="card" id="chime_card"><h2>Chiming in (without being called)</h2><div class="settings">
<div class="sub2">Daytime only (never during the overnight guard). <span class="nm"></span> waits 20 s after the transmission and stays quiet if anyone else keys up first; no conversation mode afterwards. Each one is logged as “chimed in”.</div>
<label>Open questions nobody answered<select id="chime_questions"><option value="false">Off</option><option value="true">On (“I wonder how much snow Rangeley got” → a short answer)</option></select></label>
<label>Corrections<select id="chime_corrections"><option value="false">Off</option><option value="true">On (a date, figure or band edge stated clearly wrong → a polite correction)</option></select></label>
<label>When people talk about <span class="nm"></span><select id="chime_mentions"><option value="false">Off</option><option value="true">On (one short, friendly line)</option></select></label>
<label>At most one chime-in every <span class="v" id="v_chime_gap_min"></span><input type="range" id="chime_gap_min" min="15" max="480" step="15"></label>
<div class="saved" id="chime_saved"></div></div></div>
</section>
<section data-tab="repeater" hidden><div class="grid"><div class="card"><h2>Repeater today</h2><div class="stats"><div class="stat"><b id="r_tx">0</b><span>transmissions</span></div>
<div class="stat"><b id="r_min">0</b><span>minutes of talk</span></div><div class="stat" style="grid-column:span 2"><b id="r_busy" style="font-size:1.1rem">–</b><span>busiest hour</span></div></div></div>
<div class="card"><h2>Frequency activity, last 24 h</h2><div class="sub2">Transmissions per hour (bars) and minutes keyed (line)</div><div class="chart" id="c_hours"></div></div>
<div style="grid-column:1/-1" id="jam_wrap"><div class="card"><h2>Jammer activity</h2><div class="sub2">Dead-carrier key-ups (no speech), cut-ins (the courtesy tone in the middle of someone’s transmission) and talkers cut off (silenced by a carrier, or cut off mid-word right before a key-up). <span id="jam_off"></span></div><div class="stats"><div class="stat"><b id="j_ep">0</b><span>episodes today</span></div><div class="stat"><b id="j_dead">0</b><span>dead keys today</span></div><div class="stat"><b id="j_cut">0</b><span>cut-ins today</span></div><div class="stat"><b id="j_off">0</b><span>cut off today</span></div></div>
<div class="markrow"><button class="btn" id="jam_mark">Someone just got cut off</button><span class="sub" id="jam_marked">Keeps the last 3 minutes of recordings as an example, to sharpen the detector.</span></div><div class="chart" id="c_jam"></div><div id="jam_list"></div></div></div>
<div style="grid-column:1/-1"><div class="card"><h2>Callsigns heard today</h2><div class="sub2"><span id="c_priv">Private: only on this page, never on the air.</span> From each station's ID; approximate. <span id="c_note"></span></div>
<table class="calls"><thead><tr><th>Call</th><th>Transmissions</th><th>Minutes</th><th>Last</th></tr></thead><tbody id="calls"></tbody></table></div></div></div></section>
<section data-tab="stats" hidden><nav class="subtabs" id="st_tabs"><button data-st="answers" class="on">Answers</button><button data-st="topics">Topics</button><button data-st="usage">Usage</button><button data-st="jamming">Jamming</button></nav>
<div class="grid"><div class="card" data-sp="answers"><h2>Questions, last 24 h</h2><div class="sub2"><span class="k a"></span>answered <span class="k o"></span>not sent</div><div class="chart" id="c_q"></div></div>
<div class="card" data-sp="answers"><h2>Response time</h2><div class="sub2">Seconds from unkey to answer, last 20: <span class="k w"></span>waiting <span class="k wk"></span>wake check <span class="k g"></span>AI</div><div class="chart" id="c_lat"></div></div>
<div class="card" data-sp="answers"><h2>Wake scores, 7 days</h2><div class="sub2">How much each transmission sounded like “<span class="wp"></span>”. <span class="k a"></span>real questions. Dashed: sensitivity setting</div><div class="chart" id="c_scores"></div></div>
<div class="card" data-sp="topics"><h2>Topics, 7 days</h2><div id="c_topics" class="hbars"></div></div>
<div class="card" data-sp="topics"><h2>Outcomes, 7 days</h2><div id="c_out" class="hbars"></div></div>
<div class="card" data-sp="usage" style="grid-column:1/-1"><h2>Usage</h2><div class="sub2">Counted by this station. Tokens only where the backend reports them.</div>
<div class="prov" id="prov"></div><table class="calls use"><thead><tr><th></th><th>Today</th><th>7 days</th><th>This month</th></tr></thead><tbody id="usage"></tbody></table></div>
<div class="card" data-sp="answers"><h2>False triggers</h2><div class="sub2">What set off the wake word without anyone calling <span class="nm"></span>: helps improve it</div><div id="falses" class="falses"></div></div>
<div class="card" data-sp="jamming" hidden style="grid-column:1/-1"><h2>Jamming activity</h2><div class="sub2">Every flagged key-up since jammer watch started, per day. <span class="k a"></span>dead-carrier key-ups <span class="k o"></span>cut-ins <span class="k wk"></span>talkers cut off. The log is kept for good.</div>
<div class="ranges" id="jh_rng"><button data-r="7">7 days</button><button data-r="30" class="on">30 days</button><button data-r="90">90 days</button><button data-r="365">1 year</button><button data-r="0">All</button><a class="btn2" href="/api/jam.csv" download>Download CSV</a></div>
<div class="chart tall" id="c_jamline"></div><div class="tiles"><div><b id="jh_total">0</b><span>flagged, all time</span></div><div><b id="jh_dead">0</b><span>dead keys in range</span></div><div><b id="jh_cut">0</b><span>cut-ins in range</span></div><div><b id="jh_off">0</b><span>cut off in range</span></div><div><b id="jh_first">–</b><span>logging since</span></div></div></div>
<div class="card" data-sp="jamming" hidden style="grid-column:1/-1"><h2>By hour of day</h2><div class="sub2">When the flagged key-ups happen (all time, local time)</div><div class="chart" id="c_jamhours"></div></div></div></section>
<section data-tab="sounds" hidden><div class="card"><h2>Chirp sound</h2><div class="sub2">Played when <span class="nm"></span> hears its name in a question. Tap ▶ to hear one, then Use.</div><div id="sounds" class="sounds"></div></div></section>
<section data-tab="announce" hidden><div class="grid">
<div class="card"><h2>Self-introduction</h2><div class="sub2" id="an_status"></div><div class="settings">
<div class="row2"><label>How often<select id="announce_sel"><option value="0">Off</option><option value="30">Twice an hour</option><option value="60">Every hour</option><option value="120">Every 2 hours</option><option value="180">Every 3 hours</option><option value="360">Every 6 hours</option></select></label>
<label>Only after the frequency is quiet for <span class="v" id="v_announce_quiet_min"></span><input type="range" id="announce_quiet_min" min="3" max="60" step="1"></label></div>
<button class="btn" id="an_play">▶ Play it on the air now</button><div class="sub2">Plays at the next quiet moment (never over someone), then your ID.</div></div></div>
<div class="card"><h2>Talking clock</h2><div class="sub2">Near the top of the hour, when the frequency is quiet: the time and the weather at the repeater site right now (plus any warning, watch or advisory), then your ID. If nobody leaves a gap within 10 minutes, that hour is skipped.</div><div class="settings">
<div class="row2"><label>Talking clock<select id="clock"><option value="false">Off</option><option value="true">On</option></select></label>
<label>Wording<select id="clock_style"><option value="friendly">Friendly (“Good morning! It's ten o'clock. On the hill it's 28 degrees and clear…”)</option><option value="terse">Classic (“The time is 10 AM. 28 degrees, clear…”)</option></select></label></div>
<div class="row2"><label>From<input type="time" id="clock_from"></label><label>Until<input type="time" id="clock_until"></label></div>
<button class="btn" id="clock_play">▶ Play it on the air now</button></div></div>
<div class="card"><h2>When</h2><div class="sub2">Self-introductions follow the on-air hours, the same hours <span class="nm"></span> answers in. "Play it on the air now" works any time.</div>
<div class="sub2" id="an_hours"></div><a class="btn ghost" href="#settings" style="display:inline-flex;align-items:center;text-decoration:none">Change the on-air hours</a></div>
<div class="card" style="grid-column:1/-1"><h2>What <span class="nm"></span> says</h2><div class="settings">
<label>Greeting<textarea id="an_greet" rows="2" maxlength="300" placeholder="Welcome to the Anytown repeater!"></textarea></label>
<label><span><span class="nm"></span> calls itself</span><input id="an_role" maxlength="60" placeholder="the club's helper"></label>
<label><span>The weather</span><select id="announce_weather"><option value="true">End with the forecast at the repeater site</option><option value="false">No weather</option></select></label>
<div class="sub2" id="an_wx_note"></div>
<button class="btn" id="an_saveword">Save wording</button>
<div class="sub2">Full text (the station ID follows):</div><div class="preview" id="an_text"></div></div></div>
</div></section>
<section data-tab="plugins" hidden><div class="grid"><div class="card" style="grid-column:1/-1"><h2>Plugins</h2><div class="sub2">Extra abilities. A plugin runs once it's turned on in <code>config.toml</code> (<code>[plugins.&lt;name&gt;] enabled = true</code>); its settings are here.</div><div id="plugin_list"></div></div>
<div class="card" id="kraken_card" hidden style="grid-column:1/-1"><h2>Direction finding (KrakenSDR)</h2><div class="sub2">On every key-up jammer watch flags, each receiver's bearing is logged with it (Stats, Jamming), and two or more receivers give a crossing point. Tune the receivers to the repeater's <b>input</b> frequency.</div>
<label>Direction finding<select id="kraken"><option value="false">Off</option><option value="true">On (poll the receivers about once a second)</option></select></label>
<label>Receivers, one per line: <code>name, address, latitude, longitude</code> (position optional if the receiver has GPS)<textarea id="kraken_stations" rows="4" placeholder="Hilltop, http://192.168.1.50:8081, 43.70, -70.33"></textarea></label>
<button class="btn" id="kraken_save">Save receivers</button> <span class="saved" id="kraken_saved"></span>
<div id="kraken_status" class="sub2"></div></div></div></section>
<section data-tab="settings" hidden><div class="grid">
<div class="card"><h2>Extras</h2><div class="settings">
<div class="sub2">Each one on its own. Tools answer only when asked; alerts and heads-ups speak by themselves at a quiet moment.</div>
<label>Weather alerts<select id="wx_alerts"><option value="false">Off</option><option value="true">On (National Weather Service warnings for the station, read once as soon as issued)</option></select></label>
<label>Band conditions<select id="band_tool"><option value="false">Off</option><option value="true">On (“how are the bands?”: solar flux, K index, HF day and night)</option></select></label>
<label>Satellite passes<select id="sat_tool"><option value="false">Off</option><option value="true">On (“when’s the next ISS pass?”)</option></select></label>
<label>ISS heads-up<select id="sat_headsup"><option value="false">Off</option><option value="true">On (a short call 10 minutes before a high ISS pass, on-air hours)</option></select></label>
<label>POTA spots<select id="spots_tool"><option value="false">Off</option><option value="true">On (“anyone activating a park?”, nearby states first)</option></select></label>
<label>Net check-ins<select id="net_helper"><option value="false">Off</option><option value="true">On (“how many check-ins?” for net control, from the callsigns heard)</option></select></label>
<label>Morning briefing<select id="briefing"><option value="false">Off</option><option value="true">On (the morning introduction adds band conditions and the best ISS pass)</option></select></label>
<label>Announce updates<select id="announce_updates"><option value="false">Off</option><option value="true">On (after an update: the new version and what’s new, once)</option></select></label>
<label>Jammer watch<select id="jam_watch"><option value="false">Off</option><option value="true">On (log dead-carrier key-ups and cut-ins: Repeater tab)</option></select></label>
<label>Jammer warning<select id="jam_warning"><option value="false">Off</option><option value="true">On (when jamming starts, at most every 2 h: “interference is logged with time and audio, direction finding is being set up”)</option></select></label>
<label>Holiday mode<select id="holiday"><option value="false">Off</option><option value="true">On (jingle bells and a “Ho ho ho!” before announcements; off by itself after Christmas Day)</option></select></label>
<div class="saved" id="extras_saved"></div></div></div>
<div class="card"><h2>Station</h2><div class="settings">
<div class="row2"><label>Station callsign (the ID after every answer)<input class="txt" id="st_call" maxlength="12" autocapitalize="characters" spellcheck="false"></label>
<label>Licensee / control operator<input class="txt" id="st_owner" maxlength="12" autocapitalize="characters" spellcheck="false"></label></div>
<label><span>Operator name (optional; <span class="nm"></span> may say it when asked)</span><input class="txt" id="st_name" maxlength="40"></label>
<label><span>Location (town and state: weather and local questions without a place mean here)</span><input class="txt" id="st_loc" maxlength="80" placeholder="Falmouth, Maine"></label>
<div class="btns"><button class="btn" id="st_save">Save station</button></div>
<div class="sub2">A new callsign gets new spoken and Morse IDs (made the first time). A /suffix is said as "stroke".</div></div></div>
<div class="card"><h2>On-air hours</h2><div class="sub2"><span class="nm"></span> answers and introduces itself only on these days and inside these times. A window may run past midnight.</div>
<div class="sub2" id="aw_status"></div><div class="days" id="aw_days"></div><div id="aw_wins" class="wins"></div>
<div class="btns"><button class="btn ghost" id="aw_add">+ Add a time window</button><button class="btn" id="aw_save">Save on-air hours</button></div></div>
<div class="card" style="grid-column:1/-1"><h2>Settings</h2><div class="settings">
<div class="row2"><label>Voice<select id="voice"></select></label><label>Station ID<select id="id_style"><option value="voice" id="id_voice_opt">Voice (the callsign in the voice)</option><option value="cw">Morse (CW, 22 wpm)</option></select></label></div>
<label>Loudness <span class="v" id="v_tx_gain"></span><input type="range" id="tx_gain" min="1" max="2.5" step="0.1"></label>
<label>Wake-word sensitivity <span class="v" id="v_threshold"></span><input type="range" id="threshold" min="0.05" max="0.95" step="0.05"></label>
<label>Remembers the last <span class="v" id="v_context_s"></span><input type="range" id="context_s" min="0" max="900" step="60"></label>
<label><span>Chirp when <span class="nm"></span> hears a question</span><select id="ack"><option value="true">On (two quick beeps, then the answer)</option><option value="false">Off</option></select></label>
<label><span>While <span class="nm"></span> is working on an answer</span><select id="thinking"><option value="true">Computing bleeps (so people know it's on it)</option><option value="false">Silence</option></select></label>
<div class="row2"><label>Conversation mode<select id="follow_s"><option value="0">Off (wake word every time)</option><option value="30">On (30 s to reply)</option></select></label>
<label>Answers per 10 minutes <span class="v" id="v_rate_max"></span><input type="range" id="rate_max" min="1" max="20" step="1"></label></div>
<label>Longest answer <span class="v" id="v_max_reply_s"></span><input type="range" id="max_reply_s" min="10" max="60" step="5"></label>
<label>Save exchanges for a demo<select id="demo_capture"><option value="false">Off</option><option value="true">On (question + answer audio, kept private on this station)</option></select></label>
<label>Save wake word calls for training<select id="wake_capture"><option value="false">Off</option><option value="true">On (calls and near misses, kept private on this station)</option></select></label>
<div class="sub2">Both record other operators' voices: see docs/PRIVACY.md before turning them on or sharing anything.</div>
<div class="saved" id="saved"></div></div></div>
<div class="card" style="grid-column:1/-1"><h2>Provider account usage (optional)</h2><div class="sub2">With an admin or management key the Usage card (Stats tab) also shows the account's own figures. Keys are kept in a private file on this station and never shown again. Use read-only keys where the provider offers them.</div><div class="settings">
<div class="row2"><label><span>xAI management key <span class="v" id="k_xai"></span></span><input class="txt" id="key_xai" type="password" autocomplete="off" placeholder="paste to set; empty keeps it"></label>
<label>xAI team ID (optional)<input class="txt" id="xai_team" maxlength="64" spellcheck="false"></label></div>
<div class="row2"><label><span>OpenAI admin key <span class="v" id="k_openai"></span></span><input class="txt" id="key_openai" type="password" autocomplete="off" placeholder="paste to set; empty keeps it"></label>
<label><span>Anthropic admin key <span class="v" id="k_anthropic"></span></span><input class="txt" id="key_anthropic" type="password" autocomplete="off" placeholder="paste to set; empty keeps it"></label></div>
<div class="btns"><button class="btn" id="keys_save">Save keys</button><button class="btn ghost" id="keys_clear">Remove all keys</button></div></div></div>
<div class="card" id="ucard"><h2>Users</h2><div class="sub2">Invite someone with a one-time link. They pick their own user name and password and set up their authenticator app (and a passkey, if they like). An operator can only switch the assistant on and off.</div>
<div id="ulist"></div>
<div class="btns"><select id="urole" aria-label="Role" style="min-height:40px"><option value="operator">Operator: on/off switch only</option><option value="admin">Admin: everything</option></select><button class="btn" id="uinvite">Make an invite link</button></div>
<div id="ulinkbox" hidden><input id="ulink" readonly aria-label="Invite link" style="width:100%;min-height:40px;margin-top:8px;padding:0 10px;border-radius:8px;border:1px solid var(--line);background:transparent;color:inherit;font:inherit"><div class="sub2">Send it to them yourself (text or email). It works once, for 24 hours.</div></div></div>
</div></section>
<section data-tab="requests" hidden><div class="card"><h2>Requests</h2><div class="sub2">Problems and wishes people left on the air ("<span class="wp"></span>, make a note: ..."), newest first.</div><div id="fblist"></div></div></section>
<section data-tab="people" hidden><div class="card"><h2>People</h2><div class="sub2">What <span class="nm"></span> knows about operators: names (config), what they asked it to remember, and its impression of them from the air. Only used when that person talks to it. Admins only.</div><div id="pplist"></div></div></section>
<section data-tab="account" hidden><div class="card"><h2>Account</h2><div class="sub2" id="me"></div></div>
<div class="card"><h2>Passkeys</h2><div class="sub2">Sign in with your fingerprint, face or device PIN instead of the password and code. A passkey only works on this site, so it can't be phished.</div>
<div id="pklist"></div><div class="sub2" id="pknote"></div>
<div class="btns" id="pkform"><input id="pkname" maxlength="40" placeholder="Name it (e.g. iPhone, MacBook)" aria-label="Passkey name" style="flex:1;min-width:180px;min-height:40px;padding:0 10px;border-radius:8px;border:1px solid var(--line);background:transparent;color:inherit;font:inherit"><button class="btn" id="pkadd">Add a passkey</button></div></div>
<div class="card"><h2>Sign out</h2><div class="sub2">Ends this browser's session. Changing the password or authenticator secret signs everyone out.</div><div class="btns"><a class="btn ghost" href="/logout" style="display:inline-flex;align-items:center;text-decoration:none">Sign out</a></div></div></section>
<section data-tab="log" hidden><div class="card"><h2>Log</h2><div class="log" id="log"></div></div></section>
</main>
<script>
{const f=window.fetch.bind(window);window.fetch=async(...a)=>{const r=await f(...a);if(r.status===401)location.href="/login";return r}}
const $=id=>document.getElementById(id);let S=null,editing=0,lastQa="";
const fmt={announce_quiet_min:v=>v+" min",tx_gain:v=>"×"+(+v).toFixed(1),threshold:v=>(+v).toFixed(2)+(v<=0.25?" (sensitive; the transcript double-checks)":v>=0.7?" (strict)":""),
 context_s:v=>v==0?"nothing (each question stands alone)":(v/60)+" min",rate_max:v=>v,max_reply_s:v=>v+" s",chime_gap_min:v=>v>=60?(v/60)+" h":v+" min"};
function esc(s){return (s||"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]))}
const ADMIN_TABS=["sounds","announce","settings","plugins"];
function render(){if(!S)return;const on=S.settings.enabled;try{pluginsRender()}catch(e){}
 const op=!!(S.you&&S.you.role==="operator");if(S.you&&$("me").textContent!==("Signed in as "+S.you.name+" ("+S.you.role+")"))$("me").textContent="Signed in as "+S.you.name+" ("+S.you.role+")";document.querySelectorAll(".tabs button").forEach(b=>{if(ADMIN_TABS.includes(b.dataset.t))b.hidden=op});
 if(op&&ADMIN_TABS.includes((location.hash||"").slice(1)))location.hash="live";
 for(const [c,v] of [["nm",S.name],["wp",S.wake_phrase],["cs",S.callsign]])document.querySelectorAll("."+c).forEach(e=>{if(e.textContent!==v)e.textContent=v});
 const live=on&&!S.off_switch&&S.on_air_now;$("status").className="pill "+(S.on_air?"air":live?"on":"off");
 $("statustext").textContent=S.on_air?"Transmitting":S.off_switch?"Off: the off switch is on":!on&&S.settings.auto_on_at?"Off: tripwire (abuse overnight), back on "+new Date(S.settings.auto_on_at*1000).toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"}):!on?"Off: not answering":!S.on_air_now?"Outside the on-air hours":"Listening for “"+S.wake_phrase+"”"+(S.guarded_now?" (overnight guard on)":"");
 $("toggle").textContent=on?"Turn off":"Turn on";$("toggle").className="switch"+(on?"":" off");
 $("lastrx").textContent=S.last_rx?("Last heard "+S.last_rx):"";
 for(const k of ["q","a","f","r"])$("s_"+k).textContent=S.stats[k]||0;
 const vs=$("voice");if(vs.options.length!==S.voices.length){vs.innerHTML=S.voices.map(v=>`<option value="${v.id}">${esc(v.name)} (${v.gender})</option>`).join("")}
 if(Date.now()-editing>4000){for(const k of ["voice","id_style","follow_s","ack","thinking","announce_weather","demo_capture","wake_capture","chime_questions","chime_corrections","chime_mentions","clock","wx_alerts","band_tool","sat_tool","sat_headsup","spots_tool","net_helper","briefing","announce_updates","jam_watch","holiday","jam_warning","kraken","clock_style"])$(k).value=String(S.settings[k]);const cw=(S.settings.clock_windows||[])[0];if(cw){$("clock_from").value=cw[0];$("clock_until").value=cw[1]==="24:00"?"00:00":cw[1]}
  $("announce_sel").value=S.settings.announce?String(S.settings.announce_every_min):"0";
  for(const k of ["tx_gain","threshold","context_s","rate_max","max_reply_s","announce_quiet_min","chime_gap_min"]){if(S.settings[k]==null)continue;$(k).value=S.settings[k];$("v_"+k).textContent=fmt[k](S.settings[k])}}
 anRender();awRender();stRender();usageRender();$("c_priv").textContent=S.say_callsigns?"Shown here; the assistant may also name the most-heard calls on the air (stats.say_callsigns).":"Private: only on this page, never on the air.";
 const key=JSON.stringify(S.qa.map(q=>q.id+q.result));if(key!==lastQa){lastQa=key;
  $("qa").innerHTML=S.qa.length?S.qa.map(q=>`<div class="q"><div class="meta"><span>${esc(q.time)}</span>
  <span class="tag ${q.transmitted?"tx":"no"}">${q.transmitted?"ON AIR":"NOT SENT"}</span><span>${esc(q.result)}</span>${q.secs?`<span>${q.secs.toFixed(1)} s</span>`:""}</div>
  <div class="heard">${esc(q.heard)||"<i>(nothing understood)</i>"}</div><div class="ans">${esc(q.answer)}</div>
  ${q.audio?`<audio controls preload="none" src="/audio/${q.audio}"></audio>`:""}</div>`).join(""):'<div class="sub">Nothing yet today.</div>'}
 $("log").textContent=S.events.join("\n");}
const css=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
function svgBars(el,labels,series,opt={}){const W=600,H=150,P=22,n=labels.length,bw=(W-P*2)/n;
 const tot=labels.map((_,i)=>series.reduce((s,se)=>s+(se.v[i]||0),0)),max=Math.max(1,...tot,...(opt.line?opt.line.v:[0]));
 let g=`<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><line x1="${P}" y1="${H-P}" x2="${W-P}" y2="${H-P}" stroke="${css('--line')}"/>`;
 labels.forEach((l,i)=>{let y=H-P;series.forEach(se=>{const h=(se.v[i]||0)/max*(H-P*2);if(h>0){g+=`<rect x="${P+i*bw+1}" y="${y-h}" width="${bw-2}" height="${h}" rx="2" fill="${se.c}"><title>${l}: ${se.v[i]}</title></rect>`;y-=h}});
  if(n<=24&&(i%(n>12?3:1)==0))g+=`<text x="${P+i*bw+bw/2}" y="${H-6}" font-size="11" text-anchor="middle" fill="${css('--muted')}">${l}</text>`});
 if(opt.line){const pts=opt.line.v.map((v,i)=>`${P+i*bw+bw/2},${H-P-v/max*(H-P*2)}`).join(" ");g+=`<polyline points="${pts}" fill="none" stroke="${opt.line.c}" stroke-width="2"/>`}
 if(opt.mark!=null){const x=P+opt.mark*bw;g+=`<line x1="${x}" y1="${P/2}" x2="${x}" y2="${H-P}" stroke="${css('--fg')}" stroke-dasharray="4 4"/>`}
 g+=`<text x="${P}" y="12" font-size="11" fill="${css('--muted')}">max ${Math.round(max*10)/10}</text></svg>`;el.innerHTML=g}
function hbars(el,obj){const e=Object.entries(obj).sort((a,b)=>b[1]-a[1]),m=Math.max(1,...e.map(x=>x[1]));
 el.innerHTML=e.length?e.map(([k,v])=>`<div class="hb"><span>${esc(k)}</span><div class="bar" style="width:${v/m*100}%"></div><span class="n">${v}</span></div>`).join(""):'<div class="sub">No data yet.</div>'}
function charts(){jamRender();$("r_tx").textContent=S.repeater.tx;$("r_min").textContent=S.repeater.talk_min;$("r_busy").textContent=S.repeater.busiest;
 const cs=S.callsigns;$("c_note").textContent=cs.checked?`(${cs.with_id} of ${cs.checked} transmissions had an ID)`:"(collecting: starts with the next transmissions)";
 $("calls").innerHTML=cs.calls.length?cs.calls.map(c=>`<tr><td>${esc(c.call)}</td><td>${c.tx}</td><td>${c.min}</td><td>${esc(c.last)}</td></tr>`).join(""):'<tr><td colspan="4" class="sub">None yet.</td></tr>';const hs=S.hours.map(h=>h.h);
 svgBars($("c_hours"),hs,[{v:S.hours.map(h=>h.tx),c:css('--muted')}],{line:{v:S.hours.map(h=>h.min),c:css('--accent')}});
 svgBars($("c_q"),hs,[{v:S.hours.map(h=>h.answered),c:css('--accent')},{v:S.hours.map(h=>h.other),c:css('--warn')}]);
 svgBars($("c_lat"),S.latency.map((_,i)=>i+1),[{v:S.latency.map(l=>l.wait),c:css('--muted')},{v:S.latency.map(l=>l.wake),c:'#3fa9ff'},{v:S.latency.map(l=>l.ai),c:css('--accent')}]);
 const lab=S.scores.map(s=>s.lo<0.01?"0":String(s.lo));let mi=S.scores.findIndex(s=>s.lo>S.threshold);if(mi<0)mi=S.scores.length;
 svgBars($("c_scores"),lab,[{v:S.scores.map(s=>s.n-s.said),c:css('--muted')},{v:S.scores.map(s=>s.said),c:css('--accent')}],{mark:Math.max(0,mi-1)+1});
 hbars($("c_topics"),S.topics);hbars($("c_out"),S.outcomes);
 $("falses").innerHTML=S.false.length?S.false.map(f=>`<div>${esc(f.time)} · score ${(+f.score).toFixed(2)}<br>${esc(f.heard)||"<i>(no words)</i>"}</div>`).join(""):'<div class="sub">None. Good.</div>'}
function jamRender(){const J=S.jam;if(!J)return;$("jam_off").textContent=S.settings.jam_watch?"":"Off: switch it on under Settings, Extras.";$("j_ep").textContent=J.today.episodes;$("j_dead").textContent=J.today.dead;$("j_cut").textContent=J.today.cut_ins;$("j_off").textContent=J.today.off||0;
 svgBars($("c_jam"),J.days.map(d=>d.d),[{v:J.days.map(d=>d.dead),c:css('--accent')},{v:J.days.map(d=>d.cut),c:css('--muted')},{v:J.days.map(d=>d.off||0),c:'#3fa9ff'}]);
 $("jam_list").innerHTML=J.episodes.length?J.episodes.map(e=>`<div class="qa1"><b>${esc(e.start)}–${esc(e.end)}</b> <span class="sub">${e.minutes} min · ${e.dead} dead keys · ${e.cut_ins} cut-ins · ${e.off||0} cut off${e.repeats?` · ${e.repeats} repeats of an earlier key-up`:""}</span>${e.clips.map(c=>`<div class="sub">${esc(c.time)} ${esc(c.kind)} <audio controls preload="none" src="/audio/${encodeURIComponent(c.audio)}"></audio></div>`).join("")}</div>`).join(""):'<div class="sub">Nothing logged.</div>'}
function svgLine(el,labels,series){const W=600,H=220,L=30,R=10,T=14,B=24,n=Math.max(labels.length,2);
 const max=Math.max(1,...series.flatMap(s=>s.v)),y=v=>T+(H-T-B)*(1-v/max),x=i=>L+(W-L-R)*i/(n-1);
 const step=Math.pow(10,Math.floor(Math.log10(max)))||1,tk=max/step>5?step*2:max/step>2?step:step/2;
 let g=`<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">`;
 for(let v=0;v<=max+1e-9;v+=Math.max(1,tk))g+=`<line x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}" stroke="${css('--line')}"/><text x="${L-4}" y="${y(v)+4}" font-size="10" text-anchor="end" fill="${css('--muted')}">${Math.round(v)}</text>`;
 const every=Math.max(1,Math.ceil(labels.length/7));labels.forEach((l,i)=>{if(i%every==0||i==labels.length-1)g+=`<text x="${x(i)}" y="${H-6}" font-size="10" text-anchor="middle" fill="${css('--muted')}">${l.slice(5)}</text>`});
 series.forEach(s=>{const pts=s.v.map((v,i)=>`${x(i)},${y(v)}`).join(" ");
  g+=`<polygon points="${x(0)},${y(0)} ${pts} ${x(s.v.length-1)},${y(0)}" fill="${s.c}" opacity=".12"/><polyline points="${pts}" fill="none" stroke="${s.c}" stroke-width="2" stroke-linejoin="round"/>`;
  if(labels.length<=95)s.v.forEach((v,i)=>{if(v>0)g+=`<circle cx="${x(i)}" cy="${y(v)}" r="3" fill="${s.c}"><title>${labels[i]}: ${v} ${s.n}</title></circle>`})});
 el.innerHTML=g+"</svg>"}
let JH=null,jhRange=30;
$("jam_mark").onclick=async()=>{$("jam_marked").textContent="Keeping…";try{const r=await fetch("/api/jam_mark",{method:"POST"});const j=await r.json();$("jam_marked").textContent=r.ok?`Kept ${j.files} recordings from the last 3 minutes. Thanks: that's a real example to tune on.`:(j.error||"Couldn't keep them.")}catch(e){$("jam_marked").textContent="Couldn't keep them."}};
async function jamHistory(){try{JH=await (await fetch("/api/jam")).json()}catch(e){return}jhDraw()}
function jhDraw(){if(!JH)return;const d=jhRange?JH.days.slice(-jhRange):JH.days;
 if(!d.length){$("c_jamline").innerHTML='<div class="sub">Nothing logged yet.</div>'}else svgLine($("c_jamline"),d.map(r=>r.d),[{v:d.map(r=>r.dead),c:css('--accent'),n:"dead keys"},{v:d.map(r=>r.cut),c:css('--warn'),n:"cut-ins"},{v:d.map(r=>r.off||0),c:'#3fa9ff',n:"cut off"}]);
 const sd=d.reduce((a,r)=>a+r.dead,0),sc=d.reduce((a,r)=>a+r.cut,0);$("jh_dead").textContent=sd;$("jh_cut").textContent=sc;$("jh_off").textContent=d.reduce((a,r)=>a+(r.off||0),0);$("jh_total").textContent=JH.total?JH.total.flags:0;$("jh_first").textContent=JH.first||"–";
 svgBars($("c_jamhours"),JH.hours.map((_,i)=>String(i)),[{v:JH.hours,c:css('--accent')}])}
let stSub=new URLSearchParams(location.search).get("st")||localStorage.getItem("st_sub")||"answers";
function stShow(k){stSub=k;localStorage.setItem("st_sub",k);document.querySelectorAll("#st_tabs button").forEach(b=>b.classList.toggle("on",b.dataset.st===k));
 document.querySelectorAll("[data-sp]").forEach(c=>c.hidden=c.dataset.sp!==k);if(k==="jamming")jamHistory()}
document.querySelectorAll("#st_tabs button").forEach(b=>b.onclick=()=>stShow(b.dataset.st));
document.querySelectorAll("#jh_rng button").forEach(b=>b.onclick=()=>{jhRange=+b.dataset.r;document.querySelectorAll("#jh_rng button").forEach(x=>x.classList.toggle("on",x===b));jhDraw()});
stShow(stSub);setInterval(()=>{if(stSub==="jamming"&&!document.hidden&&location.hash==="#stats")jamHistory()},60000);
function makeToggles(){document.querySelectorAll("label > select").forEach(sel=>{const o=[...sel.options].map(x=>x.value);if(o.length!==2||o[0]!=="false"||o[1]!=="true"||sel.dataset.tgl)return;
 sel.dataset.tgl=1;const lab=sel.parentElement,hint=sel.options[1].textContent.replace(/^On\s*\(?/,"").replace(/\)$/,"");
 const txt=document.createElement("span");txt.className="tgl-txt";while(lab.firstChild&&lab.firstChild!==sel)txt.appendChild(lab.firstChild);
 if(hint&&hint!=="On"){const h=document.createElement("span");h.className="tgl-hint";h.textContent=hint;txt.appendChild(h)}
 const b=document.createElement("button");b.type="button";b.className="tgl";b.setAttribute("role","switch");
 b.onclick=e=>{e.preventDefault();sel.value=sel.value==="true"?"false":"true";sel.dispatchEvent(new Event("change"));syncToggles()};
 sel.hidden=true;lab.classList.add("tgl-row");lab.insertBefore(txt,sel);lab.insertBefore(b,sel)})}
function syncToggles(){document.querySelectorAll("select[data-tgl]").forEach(sel=>{const b=sel.previousElementSibling,on=sel.value==="true";b.classList.toggle("on",on);b.setAttribute("aria-checked",on);b.setAttribute("aria-label",sel.parentElement.querySelector(".tgl-txt").firstChild.textContent||sel.id)})}
makeToggles();setInterval(syncToggles,400);
const sndAudio=new Audio();let sndKey="";
function sounds(){const k=S.sounds.map(s=>s.id).join()+S.settings.ack_sound;if(k===sndKey)return;sndKey=k;
 $("sounds").innerHTML=S.sounds.map(s=>`<div class="snd ${s.id===S.settings.ack_sound?"sel":""}"><button class="play" data-p="${s.id}" aria-label="Play ${esc(s.name)}">▶</button>
 <div><b>${esc(s.name)}</b><small>${esc(s.desc)}</small></div><button class="use" data-u="${s.id}">${s.id===S.settings.ack_sound?"In use":"Use"}</button></div>`).join("");
 $("sounds").querySelectorAll("[data-p]").forEach(b=>b.onclick=()=>{sndAudio.src="/audio/ack_"+b.dataset.p+".wav";sndAudio.play()});
 $("sounds").querySelectorAll("[data-u]").forEach(b=>b.onclick=()=>{sndKey="";save({ack_sound:b.dataset.u,ack:true})})}
const DAYS=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
function anRender(){const a=S.announce||{},st=S.settings;
 $("an_status").textContent=!st.announce?"Off.":(a.in_schedule?"On: inside the on-air hours now.":"On, but outside the on-air hours right now.")+(a.last?" Last played "+a.last+".":"")+(a.pending?" Waiting for a quiet moment to play…":"");
 $("an_text").textContent=a.text||"";$("an_wx_note").textContent=a.weather_site?"From the National Weather Service forecast for "+a.weather_site+".":"Needs the repeater's coordinates in the config file ([station] coords) first.";$("an_hours").textContent="On-air hours: "+hoursText(st)+".";
 if(document.activeElement!==$("an_greet"))$("an_greet").value=st.announce_greeting||"";if(document.activeElement!==$("an_role"))$("an_role").value=st.announce_role||""}
function hoursText(st){const d=st.on_air_days||[],w=st.on_air_windows||[];if(!d.length||!w.length)return "none (it never answers)";
 const days=d.length===7?"every day":d.map(i=>DAYS[i]).join(", ");return days+", "+w.map(x=>x[0]+"–"+x[1]).join(" and ")}
let awDays=[],awWins=[],awDirty=0;
function awRender(){const st=S.settings;$("aw_status").textContent=S.on_air_now?"On the air now.":"Outside the on-air hours now: it stays quiet.";
 if(Date.now()-awDirty>8000){awDays=[...(st.on_air_days||[])];awWins=(st.on_air_windows||[]).map(w=>[...w]);awDraw()}}
function awDraw(){$("aw_days").innerHTML=DAYS.map((d,i)=>`<button class="${awDays.includes(i)?"on":""}" data-d="${i}">${d}</button>`).join("");
 $("aw_days").querySelectorAll("[data-d]").forEach(b=>b.onclick=()=>{awDirty=Date.now();const i=+b.dataset.d;awDays=awDays.includes(i)?awDays.filter(x=>x!==i):[...awDays,i];awDraw()});
 $("aw_wins").innerHTML=awWins.length?awWins.map((w,i)=>`<div class="win"><input type="time" value="${w[0]}" data-w="${i}" data-e="0"> to <input type="time" value="${w[1]==="24:00"?"23:59":w[1]}" data-w="${i}" data-e="1"><button data-x="${i}" aria-label="Remove">✕</button></div>`).join(""):'<div class="sub">No time windows: it never answers.</div>';
 $("aw_wins").querySelectorAll("input").forEach(el=>el.onchange=()=>{awDirty=Date.now();awWins[+el.dataset.w][+el.dataset.e]=el.value});
 $("aw_wins").querySelectorAll("[data-x]").forEach(b=>b.onclick=()=>{awDirty=Date.now();awWins.splice(+b.dataset.x,1);awDraw()})}
$("aw_add").onclick=()=>{awDirty=Date.now();awWins.push(["07:00","22:00"]);awDraw()};
$("aw_save").onclick=()=>{awDirty=0;save({on_air_days:awDays,on_air_windows:awWins.map(w=>[w[0],w[1]==="23:59"?"24:00":w[1]])})};
const ST=["st_call","st_owner","st_name","st_loc","xai_team","key_xai","key_openai","key_anthropic"];let stDirty=0;
function stRender(){const st=S.settings;$("id_voice_opt").textContent="Voice ("+(st.station_call||S.callsign)+" in the voice)";
 for(const p of ["xai","openai","anthropic"])$("k_"+p).textContent=S.usage&&S.usage.keys&&S.usage.keys[p]?"(set)":"(not set)";
 if(Date.now()-stDirty>8000&&!ST.map($).includes(document.activeElement)){$("st_call").value=st.station_call||"";$("st_owner").value=st.owner_call||"";
  $("st_name").value=st.owner_name||"";$("st_loc").value=st.location||"";$("xai_team").value=st.xai_team_id||""}}
ST.forEach(id=>$(id).oninput=()=>stDirty=Date.now());
$("st_save").onclick=()=>{stDirty=0;save({station_call:$("st_call").value,owner_call:$("st_owner").value,owner_name:$("st_name").value,location:$("st_loc").value})};
$("keys_save").onclick=()=>{stDirty=0;const d={xai_team_id:$("xai_team").value};for(const p of [["xai","xai_mgmt_key"],["openai","openai_admin_key"],["anthropic","anthropic_admin_key"]]){const v=$("key_"+p[0]).value.trim();if(v)d[p[1]]=v;$("key_"+p[0]).value=""}save(d)};
$("keys_clear").onclick=()=>{if(confirm("Remove every provider key from this station?"))save({xai_mgmt_key:"",openai_admin_key:"",anthropic_admin_key:""})};
function usageRender(){const U=S.usage;if(!U)return;const u=U.local||{},P=["today","week","month"];
 const row=(l,f)=>`<tr><td>${l}</td>${P.map(p=>`<td>${u[p]?f(u[p]):"–"}</td>`).join("")}</tr>`,n=x=>(+x).toLocaleString();
 $("usage").innerHTML=row("Answers on the air",x=>x.answers)+row("Calls to the AI",x=>x.ai_calls)
  +row("Audio to the AI (min)",x=>x.audio_in_min)+row("Audio from the AI (min)",x=>x.audio_out_min)+row("Speech-to-text (min)",x=>x.stt_min)
  +row("Tool calls",x=>Object.entries(x.tools||{}).map(([k,v])=>esc(k.replace(/_/g," "))+" "+v).join(", ")||"0")
  +row("Tokens in / out",x=>x.tokens_reported?n(x.tokens_in)+" / "+n(x.tokens_out):"not reported");
 $("prov").innerHTML=(U.provider||[]).map(p=>`<div><b>${esc(p.name)} account${p.cycle?", "+esc(p.cycle):""}:</b> `+(p.pending?"checking…":p.error?`<span class="err">couldn't read (${esc(p.error)})</span>`:
  p.percent!=null?`<b>${p.percent}%</b> of the monthly limit used`:p.spend_usd!=null?`$${(+p.spend_usd).toFixed(2)} this month`:"no figure")+(p.checked?` · checked ${esc(p.checked)}`:"")+"</div>").join("")}
$("an_saveword").onclick=()=>save({announce_greeting:$("an_greet").value,announce_role:$("an_role").value});
for(const id of ["clock_from","clock_until"])$(id).onchange=()=>{editing=Date.now();const a=$("clock_from").value,b=$("clock_until").value;if(a&&b&&a!==b)save({clock_windows:[[a,b==="00:00"?"24:00":b]]})};
$("clock_play").onclick=async()=>{if(!confirm("Play the talking clock on the air now?"))return;try{const r=await fetch("/api/clock_now",{method:"POST"});if(!r.ok)throw new Error(r.status);toast("Queued: plays at the next quiet moment")}catch(e){toast("Couldn't: "+e.message,true)}};
$("an_play").onclick=async()=>{if(!confirm("Play the self-introduction on the air now?"))return;try{const r=await fetch("/api/announce_now",{method:"POST"});if(!r.ok)throw new Error(r.status);toast("Queued: plays at the next quiet moment");poll()}catch(e){toast("Couldn't: "+e.message,true)}};
$("announce_sel").onchange=e=>{editing=Date.now();const v=+e.target.value;save(v?{announce:true,announce_every_min:v}:{announce:false})};
async function poll(){try{const r=await fetch("/api/state");S=await r.json();render();charts();sounds()}catch(e){$("statustext").textContent="No connection"}}
function toast(m,bad){let el=$("toast");if(!el){el=document.createElement("div");el.id="toast";document.body.appendChild(el)}
 el.textContent=m;el.className=bad?"bad":"";el.style.opacity=1;clearTimeout(el._t);el._t=setTimeout(()=>el.style.opacity=0,2500)}
async function save(d){$("saved").textContent="Saving…";try{const r=await fetch("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(d)});
 const j=await r.json();if(j.error)throw new Error(j.error);S.settings=j.settings||S.settings;$("saved").textContent="Saved: takes effect on the next question";toast("Saved");render();sndKey=""}catch(e){$("saved").textContent="Couldn't save: "+e.message;toast("Couldn't save: "+e.message,true)}}
$("toggle").onclick=()=>save({enabled:!S.settings.enabled});
for(const k of ["voice","id_style","follow_s","ack","thinking","announce_weather","demo_capture","wake_capture","chime_questions","chime_corrections","chime_mentions","clock","wx_alerts","band_tool","sat_tool","sat_headsup","spots_tool","net_helper","briefing","announce_updates","jam_watch","holiday","jam_warning","kraken","clock_style"])$(k).onchange=e=>{editing=Date.now();const v=e.target.value;save({[k]:k==="follow_s"?+v:["ack","thinking","announce_weather","demo_capture","wake_capture","chime_questions","chime_corrections","chime_mentions","clock","wx_alerts","band_tool","sat_tool","sat_headsup","spots_tool","net_helper","briefing","announce_updates","jam_watch","holiday","jam_warning","kraken"].includes(k)?v==="true":v})};
$("kraken_save").onclick=async()=>{editing=Date.now();const rows=$("kraken_stations").value.split("\n").map(l=>l.trim()).filter(Boolean).map(l=>{const f=l.split(",").map(x=>x.trim());return{name:f[0],url:f[1]||"",lat:f[2]||"",lon:f[3]||""}});
 $("kraken_saved").textContent="Saving…";const r=await fetch("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({kraken_stations:rows})});const j=await r.json().catch(()=>({}));$("kraken_saved").textContent=r.ok?"Saved.":(j.error||"Couldn't save.");krakenEdited=0};
let krakenEdited=0;$("kraken_stations").oninput=()=>krakenEdited=Date.now();
function pluginsRender(){const ps=S.plugins||[];
 $("plugin_list").innerHTML=ps.length?ps.map(p=>`<div class="plug"><b>${esc(p.name)}</b> <span class="pill ${p.loaded?"ok":""}">${p.loaded?"running":"not turned on"}</span><div class="sub">${esc(p.description||"")}${p.tools&&p.tools.length?" Tools: "+p.tools.map(esc).join(", ")+".":""}</div>${p.loaded?"":`<div class="sub"><code>[plugins.${esc(p.name)}] enabled = true</code> in config.toml, then restart.</div>`}</div>`).join(""):'<div class="sub">None installed.</div>';
 const k=ps.find(p=>p.name==="kraken"&&p.loaded);$("kraken_card").hidden=!k;if(!k)return;
 if(Date.now()-krakenEdited>60000&&document.activeElement!==$("kraken_stations"))$("kraken_stations").value=(S.settings.kraken_stations||[]).map(s=>[s.name,s.url,s.lat??"",s.lon??""].join(", ").replace(/(, )+$/,"")).join("\n");
 const st=(k.kraken||{}).stations||[];$("kraken_status").innerHTML=st.length?st.map(s=>`<div>${esc(s.name)}: ${s.ok?`answering · ${s.bearing}° · confidence ${s.conf} · ${s.mhz} MHz`:s.ok===false?"<span style='color:var(--bad)'>not answering</span>":"waiting"}</div>`).join(""):"No receivers yet."}
for(const k of ["tx_gain","threshold","context_s","rate_max","max_reply_s","announce_quiet_min","chime_gap_min"]){$(k).oninput=e=>{editing=Date.now();$("v_"+k).textContent=fmt[k](e.target.value)};
 $(k).onchange=e=>{editing=Date.now();save({[k]:+e.target.value})}}
function tab(){const h=(location.hash||"#live").slice(1);const ok=[...document.querySelectorAll("section[data-tab]")].some(s=>s.dataset.tab===h)?h:"live";
 document.querySelectorAll("section[data-tab]").forEach(s=>s.hidden=s.dataset.tab!==ok);document.querySelectorAll(".tabs button").forEach(b=>b.classList.toggle("on",b.dataset.t===ok))}
document.querySelectorAll(".tabs button").forEach(b=>b.onclick=()=>{location.hash=b.dataset.t});window.addEventListener("hashchange",tab);tab();
const b64d=s=>{s=s.replace(/-/g,"+").replace(/_/g,"/");while(s.length%4)s+="=";return Uint8Array.from(atob(s),c=>c.charCodeAt(0))};
const b64e=x=>btoa(String.fromCharCode(...new Uint8Array(x))).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/,"");
async function pkLoad(){try{const r=await fetch("/api/passkeys");const j=await r.json();const el=$("pklist");
 if(!j.available){$("pknote").textContent="Passkeys need the page's https address (public_url in the [web] settings).";$("pkform").hidden=true;el.innerHTML="";return}
 const here=location.origin===j.site&&!!window.PublicKeyCredential;$("pkform").hidden=!here;
 $("pknote").textContent=here?"":"To add one, open "+j.site+" (browsers allow passkeys only on the site's https address).";
 el.innerHTML=j.passkeys.length?j.passkeys.map(p=>`<div class="btns" style="align-items:center;justify-content:space-between;margin:6px 0"><span><b>${esc(p.name)}</b> <span class="sub2" style="display:inline">added ${esc(p.added)}${p.last_used?" · last used "+esc(p.last_used):""}</span></span><button class="btn ghost" data-pk="${esc(p.id)}">Remove</button></div>`).join(""):'<div class="sub2">No passkeys yet.</div>';
 el.querySelectorAll("button[data-pk]").forEach(b=>b.onclick=async()=>{if(!confirm("Remove this passkey? It won't sign in here any more."))return;
  const r=await fetch("/api/passkeys/remove",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:b.dataset.pk})});toast(r.ok?"Removed":"Couldn't remove",!r.ok);pkLoad()})}catch(e){}}
$("pkadd").onclick=async()=>{try{let r=await fetch("/api/passkeys/start",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});let j=await r.json();if(!r.ok)throw new Error(j.error);
 const o=j.options;o.challenge=b64d(o.challenge);o.user.id=b64d(o.user.id);(o.excludeCredentials||[]).forEach(c=>c.id=b64d(c.id));
 const c=await navigator.credentials.create({publicKey:o});
 r=await fetch("/api/passkeys/finish",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({token:j.token,name:$("pkname").value,
  credential:{id:c.id,rawId:b64e(c.rawId),type:c.type,response:{clientDataJSON:b64e(c.response.clientDataJSON),attestationObject:b64e(c.response.attestationObject),
  transports:c.response.getTransports?c.response.getTransports():[]},clientExtensionResults:{}}})});
 j=await r.json();if(!r.ok)throw new Error(j.error);$("pkname").value="";toast("Passkey added");pkLoad()}
 catch(e){toast(e&&e.name==="NotAllowedError"?"Cancelled":"Couldn't add the passkey: "+((e&&e.message)||e),true)}};
async function usersLoad(){try{const r=await fetch("/api/users");if(!r.ok)return;const j=await r.json();if(!j.available){$("ucard").hidden=true;return}
 const row=(l,r)=>`<div class="btns" style="align-items:center;justify-content:space-between;margin:6px 0"><span>${l}</span>${r||""}</div>`;
 $("ulist").innerHTML=[row(`<b>${esc(j.admin)}</b> <span class="sub2" style="display:inline">admin · the station login</span>`)]
  .concat(j.users.map(u=>row(`<b>${esc(u.name)}</b> <span class="sub2" style="display:inline">${esc(u.role)} · ${u.last_signin?"last signed in "+esc(u.last_signin):"not signed in yet"}</span>`,`<button class="btn ghost" data-u="${esc(u.name)}">Remove</button>`)))
  .concat(j.invites.map(i=>row(`Invitation for an ${esc(i.role)} <span class="sub2" style="display:inline">open until ${esc(i.expires)}</span>`,`<button class="btn ghost" data-i="${esc(i.id)}">Cancel</button>`))).join("");
 const post=(u,d)=>fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(d)});
 $("ulist").querySelectorAll("button[data-u]").forEach(b=>b.onclick=async()=>{if(!confirm("Remove "+b.dataset.u+"? They're signed out at once and their passkeys stop working."))return;const r=await post("/api/users/remove",{name:b.dataset.u});toast(r.ok?"Removed":"Couldn't remove",!r.ok);usersLoad()});
 $("ulist").querySelectorAll("button[data-i]").forEach(b=>b.onclick=async()=>{const r=await post("/api/users/cancel",{id:b.dataset.i});toast(r.ok?"Invitation cancelled":"Couldn't cancel",!r.ok);$("ulinkbox").hidden=true;usersLoad()})}catch(e){}}
$("uinvite").onclick=async()=>{try{const r=await fetch("/api/users/invite",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({role:$("urole").value})});const j=await r.json();if(!r.ok)throw new Error(j.error);
 $("ulink").value=j.link;$("ulinkbox").hidden=false;$("ulink").select();try{await navigator.clipboard.writeText(j.link)}catch(e){}toast("Invite link made");usersLoad()}catch(e){toast("Couldn't: "+e.message,true)}};
async function fbLoad(){try{const r=await fetch("/api/feedback");if(!r.ok)return;const j=await r.json();
 if(!j.available){$("fblist").innerHTML='<div class="sub2">Turned off ([feedback] in the config).</div>';return}
 const admin=S&&S.you&&S.you.role==="admin";
 $("fblist").innerHTML=j.items.length?j.items.map(i=>`<div style="border-top:1px solid var(--line);padding:10px 0;${i.status==="done"?"opacity:.55":""}"><div class="sub2" style="margin:0">${esc(i.time)}${i.callsign?" · "+esc(i.callsign):""}${i.status==="done"?" · done":""}</div><div style="margin:4px 0">${esc(i.text)}</div>`
  +(admin?`<div class="btns"><button class="btn ghost" data-fb="${esc(i.id)}" data-st="${i.status==="done"?"open":"done"}">${i.status==="done"?"Reopen":"Mark done"}</button><button class="btn ghost" data-fbdel="${esc(i.id)}">Delete</button></div>`:"")+"</div>").join(""):'<div class="sub2">Nothing yet.</div>';
 const post=d=>fetch("/api/feedback/update",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(d)}).then(fbLoad);
 $("fblist").querySelectorAll("button[data-fb]").forEach(b=>b.onclick=()=>post({id:b.dataset.fb,status:b.dataset.st}));
 $("fblist").querySelectorAll("button[data-fbdel]").forEach(b=>b.onclick=()=>{if(confirm("Delete this request?"))post({id:b.dataset.fbdel,delete:true})})}catch(e){}}
async function ppLoad(){try{const r=await fetch("/api/memory");if(!r.ok){$("pplist").innerHTML='<div class="sub2">Admins only.</div>';return}const j=await r.json();
 if(!j.available){$("pplist").innerHTML='<div class="sub2">Turned off ([memory] in the config).</div>';return}
 $("pplist").innerHTML=j.people.length?j.people.map(p=>`<div style="border-top:1px solid var(--line);padding:10px 0"><div><b>${esc(p.call)}</b>${p.name?" · "+esc(p.name):""}${p.opt_out?' · <span class="sub2">said "forget me"</span>':""}</div>`
  +(p.profile?`<div style="margin:4px 0">${esc(p.profile)} <button class="btn ghost" data-ppc="${esc(p.call)}" data-ppw="profile">Delete impression</button></div>`:"")
  +p.notes.map((n,i)=>`<div class="sub2" style="margin:2px 0">“${esc(n.text)}” (${esc(n.time)}) <button class="btn ghost" data-ppc="${esc(p.call)}" data-ppi="${i}">Delete</button></div>`).join("")
  +((p.profile||p.notes.length)?`<div class="btns"><button class="btn ghost" data-ppc="${esc(p.call)}" data-ppw="all">Delete all</button></div>`:"")+"</div>").join(""):'<div class="sub2">Nobody yet.</div>';
 $("pplist").querySelectorAll("button[data-ppc]").forEach(b=>b.onclick=async()=>{if(!confirm("Delete this?"))return;
  const d={call:b.dataset.ppc};if(b.dataset.ppi!==undefined)d.index=+b.dataset.ppi;else d.what=b.dataset.ppw;
  await fetch("/api/memory/delete",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(d)});ppLoad()})}catch(e){}}
pkLoad();usersLoad();setTimeout(fbLoad,1500);setInterval(fbLoad,30000);setTimeout(ppLoad,1800);setInterval(ppLoad,60000);
poll();setInterval(poll,2000);
</script></body></html>"""
