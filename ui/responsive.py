"""Responsive visual theme for the NEXUS TRADER Streamlit UI."""


def responsive_css() -> str:
    """Return design-only overrides; Streamlit widgets keep their existing behavior."""
    return r'''<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,400,0,0&display=swap');

:root {
  color-scheme: dark;
  --bg: #05080F;
  --surface: #0D1320;
  --surface-input: #080D18;
  --surface-chip: #111A2B;
  --line: #1C2536;
  --text: #EDF2F7;
  --muted: #8A97AD;
  --green: #2EE6A6;
  --green-button: #10B981;
  --green-dark: #03140E;
  --green-border: #1F8F6B;
  --red: #FF6B7A;
  --red-button: #D92D43;
  --amber: #F5C451;
  --accent: #10B981;
}

*, *::before, *::after { box-sizing: border-box; }
html, body, [data-testid="stAppViewContainer"], .stApp {
  max-width: 100%;
  overflow-x: clip;
  background: #05080F;
  color: var(--text);
}
html, body, [class*="st-"], button, input, select, textarea {
  font-family: Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif !important;
  font-variant-numeric: tabular-nums lining-nums;
}
.stApp {
  background: linear-gradient(180deg, #0A1224 0, #05080F 260px, #05080F 100%) !important;
}
.block-container {
  width: 100%;
  max-width: 1380px;
  min-width: 0;
  padding: 1.15rem 1.25rem 6.5rem;
}
[data-testid="stMainBlockContainer"], [data-testid="stVerticalBlock"],
[data-testid="stHorizontalBlock"], [data-testid="column"] { min-width: 0; }

/* Streamlit Material icons are font ligatures; explicitly load the matching
   family so icon names render as glyphs, never as readable fallback strings. */
span[data-testid="stIconMaterial"], [data-testid="stIconMaterial"], .material-symbols-rounded {
  font-family: "Material Symbols Rounded" !important;
  font-weight: 400 !important;
  font-style: normal !important;
  font-size: 24px;
  line-height: 1;
  letter-spacing: normal;
  text-transform: none;
  white-space: nowrap;
  word-wrap: normal;
  direction: ltr;
  font-feature-settings: "liga";
  -webkit-font-feature-settings: "liga";
  -webkit-font-smoothing: antialiased;
  font-variation-settings: "FILL" 0, "wght" 400, "GRAD" 0, "opsz" 24;
}

/* Keep existing page titles and account-mode pills intact. */
h1, h2, h3, h4, h5, h6 { color: var(--text); letter-spacing: -.025em; }
.ph {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 12px;
  min-width: 0;
  margin: 0 0 16px;
  padding: 4px 0 12px;
  border-bottom: 1px solid var(--line);
}
.ph h2 { min-width: 0; margin: 0; font-size: 22px; line-height: 1.25; font-weight: 700; overflow-wrap: anywhere; }
.ph:before { content: none; }
.pill {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  border-radius: 999px;
  padding: 6px 10px;
  font-size: 10px;
  line-height: 1.3;
  font-weight: 700;
  letter-spacing: .06em;
  white-space: normal;
}
.pill.paper { color: var(--amber); background: rgba(245,196,81,.1); border: 1px solid rgba(245,196,81,.3); }
.pill.test { color: var(--amber); background: rgba(245,196,81,.1); border: 1px solid rgba(245,196,81,.3); }
.pill.live { color: var(--green); background: rgba(46,230,166,.1); border: 1px solid rgba(46,230,166,.3); }

/* Shared card, label, and metric styling across all existing pages. */
.card, [data-testid="stMetric"], [data-testid="stExpander"] {
  min-width: 0;
  color: var(--text);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 16px;
  box-shadow: none;
}
.card { padding: 14px; margin: 0 0 16px; overflow-wrap: anywhere; }
.card h4 { margin: 0 0 10px; color: var(--muted); font-size: 15px; line-height: 1.35; font-weight: 600; letter-spacing: 0; text-transform: none; }
[data-testid="stMetric"] { padding: 12px; }
[data-testid="stMetricLabel"], .kpi small, .mut, [data-testid="stCaptionContainer"] {
  color: var(--muted) !important;
}
.kpis {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  min-width: 0;
  margin: 8px 0 16px;
}
.kpi {
  min-width: 0;
  padding: 14px;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: var(--surface);
  box-shadow: none;
  transition: border-color .15s ease;
}
.kpi:hover { transform: none; border-color: #2A3A51; }
.kpi small { display: block; font-size: 11px; line-height: 1.35; font-weight: 600; letter-spacing: .06em; text-transform: uppercase; }
.kpi b { display: block; min-width: 0; margin-top: 7px; color: var(--text); font-size: clamp(17px, 5vw, 23px); line-height: 1.2; font-weight: 700; overflow-wrap: anywhere; }
.kpi i { display: block; margin-top: 5px; color: var(--muted); font-size: 11px; font-style: normal; }
.kpi .up, .up { color: var(--green) !important; }
.kpi .dn, .dn { color: var(--red) !important; }

.chips { display: flex; flex-wrap: nowrap; gap: 8px; max-width: 100%; margin: 8px 0 16px; overflow-x: auto; scrollbar-width: none; -webkit-overflow-scrolling: touch; }
.chips::-webkit-scrollbar { display: none; }
.chip { flex: 0 0 auto; min-height: 36px; display: inline-flex; align-items: center; padding: 0 11px; color: #CBD5E1; background: var(--surface-chip); border: 1px solid var(--line); border-radius: 10px; font-size: 11px; }
.chip i { width: 8px; height: 8px; flex: 0 0 auto; margin-right: 7px; border-radius: 50%; box-shadow: 0 0 8px currentColor; }

/* Controls retain Streamlit's real form elements, labels, and event handlers. */
.stButton > button, [data-testid="stDownloadButton"] button,
[data-testid="stPopover"] button, [data-testid="stFormSubmitButton"] button {
  min-width: 44px;
  min-height: 44px;
  max-width: 100%;
  padding: 9px 12px;
  color: var(--text);
  background: #111A2B;
  border: 1px solid var(--line);
  border-radius: 12px;
  font-size: 14px;
  font-weight: 700;
  white-space: normal;
  overflow-wrap: anywhere;
  touch-action: manipulation;
  transition: filter .12s ease, border-color .12s ease;
}
.stButton > button:hover, [data-testid="stDownloadButton"] button:hover { border-color: var(--green-border); color: var(--text); }
.stButton > button:active, [data-testid="stDownloadButton"] button:active { filter: brightness(.92); }
.st-key-cta_long button {
  min-height: 52px;
  color: var(--green-dark) !important;
  background: var(--green-button) !important;
  border: 0 !important;
  border-radius: 12px !important;
  box-shadow: 0 0 18px rgba(16,185,129,.28) !important;
  font-size: 15px !important;
  font-weight: 700 !important;
}
.st-key-cta_short button {
  min-height: 48px;
  color: #fff !important;
  background: var(--red-button) !important;
  border: 0 !important;
  border-radius: 12px !important;
}
.st-key-dangerzone button { color: var(--red) !important; background: transparent !important; border-color: var(--red-button) !important; }
[data-testid="stTextInput"] input, [data-testid="stNumberInput"] input,
[data-testid="stDateInput"] input, [data-testid="stTimeInput"] input,
[data-testid="stSelectbox"] [data-baseweb="select"],
[data-testid="stMultiSelect"] [data-baseweb="select"], textarea {
  min-height: 44px;
  max-width: 100%;
  color: var(--text) !important;
  background: var(--surface-input) !important;
  border-color: var(--line) !important;
  border-radius: 12px !important;
  font-size: 16px;
  font-weight: 600;
  font-variant-numeric: tabular-nums lining-nums;
}
[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label,
[data-testid="stWidgetLabel"] { color: var(--muted); font-size: 11px; letter-spacing: .03em; }
[data-testid="stSegmentedControl"] { padding: 3px; background: var(--surface-input); border: 1px solid var(--line); border-radius: 12px; }
[data-testid="stSegmentedControl"] button[aria-pressed="true"] { color: var(--text) !important; background: #18233A !important; }
[data-testid="stCheckbox"] label, [data-testid="stRadio"] label { min-height: 44px; align-items: center; }

/* Tables stay contained in their own viewport; the page itself never scrolls sideways. */
[data-testid="stDataFrame"], [data-testid="stTable"] {
  width: 100%; max-width: 100%; min-width: 0; overflow-x: auto;
  border: 1px solid var(--line); border-radius: 12px;
  -webkit-overflow-scrolling: touch;
}
[data-testid="stPlotlyChart"], .js-plotly-plot, .plot-container { min-width: 0; max-width: 100%; }
[data-testid="stTabs"] [role="tablist"] { max-width: 100%; overflow-x: auto; flex-wrap: nowrap; scrollbar-width: thin; -webkit-overflow-scrolling: touch; }
[data-testid="stTabs"] [role="tab"] { min-height: 44px; flex: 0 0 auto; }
[data-testid="stHeader"] { z-index: 1001; width: 100%; background: rgba(5,8,15,.92); }
button[data-testid="stSidebarCollapsedControl"], button[data-testid="stSidebarCollapseButton"] { min-width: 44px; min-height: 44px; }
section[data-testid="stSidebar"] { color: var(--text); background: #080D18; border-right: 1px solid var(--line); }
section[data-testid="stSidebar"] [data-testid="stRadio"] label { min-height: 44px; padding: 9px 10px; border-radius: 10px; font-weight: 600; }
section[data-testid="stSidebar"] [data-testid="stRadio"] label:hover { background: #111A2B; }
section[data-testid="stSidebar"] hr { border-color: var(--line); }

@media (max-width: 640px) {
  .block-container { padding: .8rem 16px calc(6.5rem + env(safe-area-inset-bottom)); }
  .ph { align-items: flex-start; margin-bottom: 14px; padding-bottom: 11px; }
  .ph h2 { font-size: 20px; }
  .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin-bottom: 16px; }
  .kpi { padding: 12px; border-radius: 16px; }
  .kpi b { font-size: clamp(16px, 4.5vw, 19px); }
  .card { padding: 14px; margin-bottom: 16px; }
  [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; align-items: stretch !important; gap: 8px !important; }
  [data-testid="stHorizontalBlock"] > [data-testid="column"] { flex: 1 1 100% !important; width: 100% !important; min-width: 0 !important; }
  [data-testid="stDataFrame"] { max-height: 65vh; }
  [data-testid="stDataFrame"] iframe { max-width: 100%; }
  section[data-testid="stSidebar"] { width: min(320px, 86vw) !important; min-width: min(320px, 86vw) !important; max-width: 86vw !important; }
  section[data-testid="stSidebar"] [data-testid="stSidebarContent"] { height: 100dvh; overflow-y: auto; overscroll-behavior: contain; padding-bottom: max(1rem, env(safe-area-inset-bottom)); }
}
@media (max-width: 420px) {
  .block-container { padding-left: 16px; padding-right: 16px; }
  .kpis { gap: 8px; }
  .kpi { padding: 11px; }
  .kpi small { font-size: 10px; }
  .kpi b { font-size: 16px; }
  .ph h2 { font-size: 19px; }
}
</style>'''
