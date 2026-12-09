"""Institutional Pro theme: charcoal surfaces, emerald profit, red risk."""
ACCENTS = {"Emerald": "#10b981", "Blue": "#3b82f6", "Amber": "#f59e0b"}


def css(accent: str = "#10b981") -> str:
    return """<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
:root{--bg:#070b12;--surface:#0d1520;--surface2:#121e2d;--line:#1c2a3a;--text:#e6e8eb;--muted:#8b95a1;--green:#10b981;--red:#e11d48;--amber:#f59e0b;--accent:__ACCENT__}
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
.up{color:#34d399}.amber{color:#f5c542}.dn{color:#f87171}.mut{color:var(--muted)}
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
.block-container:has(.nx-dash){max-width:560px;padding-top:1.2rem}
.nx-top{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}
.nx-logo{display:flex;align-items:center;gap:12px}.nx-logo span{width:44px;height:44px;border:1.5px solid #10b981;border-radius:12px;display:grid;place-items:center;color:#10b981;font-weight:800;font-size:22px;background:#0a2a22}
.nx-logo b{letter-spacing:.2em;font-size:19px;font-weight:700}.nx-logo i{font-style:normal;color:#10b981}
.nx-icons{display:flex;gap:10px}.nx-ic{position:relative;width:52px;height:52px;border:1px solid var(--line);border-radius:14px;display:grid;place-items:center;background:var(--surface)}
.nx-ic em{position:absolute;top:11px;right:13px;width:9px;height:9px;border-radius:50%;background:#ff5470}
.nx-pill{display:flex;align-items:center;gap:10px;border:1px solid var(--line);border-radius:14px;padding:0 16px;height:56px;color:#cbd5e1;font-size:15px;background:var(--surface)}
.nx-pill i{width:10px;height:10px;border-radius:50%;background:#10b981;box-shadow:0 0 8px #10b981}
.st-key-nx_mode [data-testid=stButtonGroup]{width:100%}
.st-key-nx_mode button{min-height:48px}
.st-key-balcard,.st-key-quicktrade,.st-key-poscard,.st-key-ordcard,.st-key-qt_ac{background:linear-gradient(180deg,#0e1826,#0b1320);border:1px solid var(--line);border-radius:22px;padding:18px 18px 14px;margin-bottom:16px;animation:fadeIn .35s ease both}
.st-key-poscard{border-color:#14532d}.st-key-qt_ac{border-radius:16px;padding:12px 14px;margin:10px 0}
.bal-lbl{color:#8793a3;font-size:13px;letter-spacing:.12em;text-transform:uppercase}
.bal-row{display:flex;justify-content:space-between;align-items:flex-end;gap:8px;flex-wrap:wrap}
.bal-big{font-size:38px;font-weight:700;letter-spacing:-.02em;line-height:1.1}
.bal-pnl{text-align:right}.bal-pnl small{display:block;color:#8793a3;letter-spacing:.1em;font-size:12px;text-transform:uppercase}.bal-pnl b{font-size:22px}
.mini{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:10px}.mini div{border:1px solid var(--line);border-radius:14px;padding:12px 14px;background:#0a111b}
.mini small{display:block;color:#8793a3;letter-spacing:.1em;font-size:11px;text-transform:uppercase}.mini b{font-size:22px}
.nx-h{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}.nx-h b{font-size:22px}
.tag{display:inline-block;border-radius:8px;padding:4px 10px;font-size:12px;font-weight:700}.tag.mode{background:#3b2f0b;color:#f5c542}.tag.buy{background:#0f2f26;color:#34d399}.tag.sell{background:#3a1420;color:#fb7185}
.nx-price{text-align:right}.nx-price b{font-size:24px;display:block}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:10px 16px;margin:12px 0}.grid2 small{display:block;color:#8793a3;letter-spacing:.08em;font-size:11px;text-transform:uppercase}.grid2 b{font-size:18px}
.big-pnl{font-size:34px;font-weight:700}
.ord{display:flex;justify-content:space-between;align-items:center;padding:12px 0;border-top:1px solid var(--line)}.ord small{color:#8793a3;display:block}.ord b{font-size:17px}
.st-key-qt_exchips [data-testid=stButtonGroup],.st-key-qt_exchips div[data-baseweb=button-group]{flex-wrap:nowrap!important;overflow-x:auto}
.st-key-qt_buy_on button,.st-key-qt_buy_off button{background:#10b981!important;color:#04130c!important;border:0!important;min-height:56px;font-size:17px}
.st-key-qt_sell_on button,.st-key-qt_sell_off button{background:#e11d48!important;color:#fff!important;border:0!important;min-height:56px;font-size:17px}
.st-key-qt_buy_off button,.st-key-qt_sell_off button{opacity:.45}
.st-key-qt_buy_on button,.st-key-qt_sell_on button{box-shadow:0 0 0 2px rgba(255,255,255,.35)}
.st-key-qt_tp input{border-color:#14532d!important}.st-key-qt_sl input{border-color:#7f1d1d!important}
.st-key-qt_row_side [data-testid=stHorizontalBlock],.st-key-qt_row_tpsl [data-testid=stHorizontalBlock],.st-key-qt_row_pct [data-testid=stHorizontalBlock],.st-key-nx_row2 [data-testid=stHorizontalBlock]{flex-direction:row!important;flex-wrap:nowrap!important;gap:.6rem!important}
.st-key-qt_row_side [data-testid=stColumn],.st-key-qt_row_tpsl [data-testid=stColumn],.st-key-qt_row_pct [data-testid=stColumn],.st-key-nx_row2 [data-testid=stColumn]{min-width:0!important;width:auto!important;flex:1 1 0!important}
[class*="st-key-closepos"] button{background:transparent!important;border:1.5px solid #e11d48!important;color:#fb7185!important;min-height:52px}
.st-key-bottomnav{position:fixed;left:0;right:0;bottom:0;z-index:999;background:#070b12ee;border-top:1px solid var(--line);padding:6px 10px 12px;backdrop-filter:blur(8px)}
.st-key-bottomnav [data-testid=stButtonGroup],.st-key-bottomnav div[data-baseweb=button-group]{display:flex!important;flex-wrap:nowrap!important;width:100%}
.st-key-bottomnav button{flex:1 1 0!important;min-width:0!important;min-height:50px;background:transparent!important;border:0!important}
@media (max-width:640px){.block-container{padding:3rem .7rem 4rem}.kpi b{font-size:19px}}
</style>""".replace("__ACCENT__", accent)
