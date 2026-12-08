"""NEXUS TRADER mobile-first institutional trading terminal theme."""
ACCENTS = {"Emerald": "#10b981", "Blue": "#3b82f6", "Amber": "#f59e0b"}


def css(accent: str = "#10b981") -> str:
    return r'''<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
:root{--bg:#080d14;--surface:#101823;--surface2:#151f2c;--line:#233142;--text:#edf2f7;--muted:#8c9aaa;--green:#10b981;--red:#ef4444;--amber:#f59e0b;--accent:__ACCENT__}
html,body,[class*="st-"],button,input,select,textarea{font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,sans-serif!important;font-variant-numeric:tabular-nums}
.stApp{background:radial-gradient(ellipse at 50% -15%,rgba(16,185,129,.09),transparent 42%),var(--bg);color:var(--text)}
.block-container{padding:1.8rem 1.5rem 4rem;max-width:1380px}
section[data-testid=stSidebar]{background:#080d14;border-right:1px solid var(--line)}
section[data-testid=stSidebar] [data-testid=stRadio] label{padding:9px 10px;border-radius:10px;transition:background .15s;font-weight:600}
section[data-testid=stSidebar] [data-testid=stRadio] label:hover{background:var(--surface2)}
section[data-testid=stSidebar] [data-testid=stRadio] [aria-checked=true]+div{color:#fff}
section[data-testid=stSidebar] hr{border-color:var(--line)}
[data-testid=stHeader]{background:rgba(8,13,20,.82)}
h1,h2,h3{letter-spacing:-.035em;color:var(--text)}
.ph{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:0 0 18px;padding:4px 0 14px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.ph h2{margin:0;font-size:25px;font-weight:800;letter-spacing:-.04em}
.ph:before{content:'NEXUS TRADER';display:block;position:absolute;top:0;left:-9999px}
.pill{display:inline-flex;align-items:center;border-radius:999px;padding:6px 11px;font-size:10px;font-weight:800;letter-spacing:.08em}
.pill.paper{background:rgba(16,185,129,.12);color:#4adea7;border:1px solid rgba(16,185,129,.32)}.pill.test{background:rgba(245,158,11,.12);color:#fbbf24;border:1px solid rgba(245,158,11,.32)}.pill.live{background:rgba(239,68,68,.12);color:#f87171;border:1px solid rgba(239,68,68,.32)}
.kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:8px 0 20px}
.kpi{min-width:0;background:linear-gradient(145deg,rgba(21,31,44,.98),rgba(14,22,32,.98));border:1px solid var(--line);border-radius:16px;padding:15px 16px;box-shadow:0 8px 26px rgba(0,0,0,.12);transition:transform .15s,border-color .15s}
.kpi:hover{transform:translateY(-2px);border-color:#36506a}
.kpi small{color:var(--muted);font-size:10px;letter-spacing:.09em;text-transform:uppercase;font-weight:700}.kpi b{display:block;font-size:23px;margin-top:7px;font-weight:700;overflow-wrap:anywhere;letter-spacing:-.035em}.kpi i{display:block;color:var(--muted);font-size:10px;margin-top:4px;font-style:normal}
.card{background:linear-gradient(145deg,#111b27,#0e1620);border:1px solid var(--line);border-radius:16px;padding:16px 17px;margin-bottom:12px;box-shadow:0 8px 28px rgba(0,0,0,.12);transition:border-color .15s}
.card:hover{border-color:#34495e}.card h4{margin:0 0 9px;font-size:11px;color:#9eacbb;letter-spacing:.1em;text-transform:uppercase;font-weight:800}
.up{color:#34d399}.dn{color:#fb7185}.mut{color:var(--muted)}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0 16px}.chip{background:#111b27;border:1px solid var(--line);border-radius:999px;padding:7px 11px;font-size:11px;color:#cbd5e1}.chip i{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:7px}
table.sum{width:100%;border-collapse:collapse;font-size:12px}table.sum td{padding:8px 0;border-bottom:1px solid var(--line)}table.sum td:first-child{color:var(--muted)}table.sum td:last-child{text-align:right;font-weight:700;color:var(--text)}
.warn{background:rgba(127,29,29,.22);border:1px solid rgba(239,68,68,.38);color:#fecaca;border-radius:12px;padding:12px 14px;font-size:12px;margin-bottom:12px}
.stButton>button{border-radius:11px;border:1px solid var(--line);background:var(--surface2);color:var(--text);min-height:44px;font-weight:700;transition:border-color .15s,transform .1s}
.stButton>button:hover{border-color:var(--accent);color:#fff}.stButton>button:active{transform:scale(.99)}
.st-key-cta_long button{background:linear-gradient(135deg,#10b981,#059669)!important;color:#03150e!important;border:0!important;box-shadow:0 5px 18px rgba(16,185,129,.18)}
.st-key-cta_short button{background:linear-gradient(135deg,#ef4444,#dc2626)!important;color:#fff!important;border:0!important;box-shadow:0 5px 18px rgba(239,68,68,.16)}
.st-key-dangerzone button{background:#35171b;border-color:#7f1d1d}
[data-testid=stDataFrame]{border:1px solid var(--line);border-radius:12px;overflow:hidden}
[data-testid=stMetric]{background:var(--surface);border:1px solid var(--line);border-radius:13px;padding:12px}
[data-testid=stTextInput] input,[data-testid=stNumberInput] input,[data-testid=stSelectbox] [data-baseweb=select],textarea{background:#0c141e!important}
[data-testid=stSegmentedControl]{background:#0c141e;border:1px solid var(--line);border-radius:12px;padding:3px}
[data-testid=stProgressBar] div[role=progressbar]{background:#1d2a38}
@media(max-width:900px){.block-container{padding:1.1rem 1rem 3.5rem}.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.kpi b{font-size:20px}}
@media(max-width:640px){.block-container{padding:.8rem .7rem 5rem}.ph{margin-bottom:12px;padding-bottom:11px}.ph h2{font-size:21px}.kpis{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.kpi{padding:12px;border-radius:13px}.kpi small{font-size:9px}.kpi b{font-size:18px}.kpi i{font-size:9px}.card{padding:13px;border-radius:13px}.chip{font-size:10px;padding:6px 9px}.stButton>button{min-height:46px}.stDataFrame{font-size:11px} [data-testid=stHorizontalBlock]{gap:.55rem} [data-testid=stHorizontalBlock] [data-testid=column]{min-width:0}}
@media(max-width:420px){.block-container{padding-left:.55rem;padding-right:.55rem}.kpi b{font-size:16px}.ph h2{font-size:19px}}
</style>'''.replace("__ACCENT__", accent)
