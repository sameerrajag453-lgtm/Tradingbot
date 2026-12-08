"""Institutional Pro theme: charcoal surfaces, emerald profit, red risk."""
ACCENTS = {"Emerald": "#10b981", "Blue": "#3b82f6", "Amber": "#f59e0b"}


def css(accent: str = "#10b981") -> str:
    return """<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
:root{--bg:#0e1116;--surface:#151a21;--surface2:#1b222b;--line:#242c36;--text:#e6e8eb;--muted:#8b95a1;--green:#10b981;--red:#ef4444;--amber:#f59e0b;--accent:__ACCENT__}
html,body,[class*="st-"],button,input,select,textarea{font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,sans-serif!important;font-variant-numeric:tabular-nums}
html body span[data-testid="stIconMaterial"],html body .material-symbols-rounded,html body [class*="material-symbols"]{font-family:"Material Symbols Rounded","Material Symbols Outlined"!important;font-variant-numeric:normal!important}
.stApp{background:var(--bg)}
.block-container{padding:2.6rem 1.4rem 4rem;max-width:1280px}
section[data-testid=stSidebar]{background:#0b0e13;border-right:1px solid var(--line)}
section[data-testid=stSidebar] .stRadio label{padding:6px 4px;border-radius:8px;transition:background .15s}
section[data-testid=stSidebar] .stRadio label:hover{background:var(--surface2)}
h1,h2,h3{letter-spacing:-.01em}
.ph{display:flex;justify-content:space-between;align-items:center;gap:10px;margin:0 0 14px;flex-wrap:wrap}.ph h2{margin:0;font-size:24px;font-weight:700}
.pill{display:inline-block;border-radius:999px;padding:5px 12px;font-size:11px;font-weight:700;letter-spacing:.05em}
.pill.paper{background:#0f2a22;color:#34d399;border:1px solid #14532d}.pill.test{background:#2b2410;color:#fbbf24;border:1px solid #713f12}.pill.live{background:#2d1212;color:#f87171;border:1px solid #7f1d1d}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:6px 0 18px}
.kpi{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:14px 16px;transition:transform .15s,border-color .15s,box-shadow .15s;animation:fadeIn .35s ease both}
.kpi:hover{transform:translateY(-2px);border-color:#324050;box-shadow:0 10px 26px rgba(0,0,0,.35)}
.kpi small{color:var(--muted);font-size:11px;letter-spacing:.07em;text-transform:uppercase}.kpi b{display:block;font-size:22px;margin-top:6px;font-weight:600}
.kpi i{display:block;color:var(--muted);font-size:11px;margin-top:2px;font-style:normal}
.card{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:10px;animation:fadeIn .35s ease both;transition:border-color .15s}
.card:hover{border-color:#324050}.card h4{margin:0 0 8px;font-size:13px;color:var(--muted);letter-spacing:.06em;text-transform:uppercase;font-weight:600}
.up{color:#34d399}.dn{color:#f87171}.mut{color:var(--muted)}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}.chip{background:var(--surface);border:1px solid var(--line);border-radius:999px;padding:6px 12px;font-size:12px}
.chip i{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}
table.sum{width:100%;border-collapse:collapse;font-size:13px}table.sum td{padding:6px 0;border-bottom:1px solid var(--line)}table.sum td:last-child{text-align:right;font-weight:600}
.warn{background:#2d1212;border:1px solid #7f1d1d;color:#fecaca;border-radius:10px;padding:10px 12px;font-size:13px;margin-bottom:10px}
.stButton>button{border-radius:8px;border:1px solid var(--line);background:var(--surface2);color:var(--text);min-height:42px;font-weight:600;transition:border-color .15s,transform .1s}
.stButton>button:hover{border-color:var(--accent);color:#fff}.stButton>button:active{transform:scale(.99)}
.st-key-cta_long button{background:var(--green)!important;color:#04130c!important;border:0!important}
.st-key-cta_short button{background:var(--red)!important;color:#fff!important;border:0!important}
.st-key-dangerzone button{background:#3a1414;border-color:#7f1d1d}
@keyframes fadeIn{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
@media (max-width:640px){.block-container{padding:3rem .7rem 4rem}.kpi b{font-size:19px}}
</style>""".replace("__ACCENT__", accent)
