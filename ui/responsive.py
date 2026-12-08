"""Responsive layout refinements for the Streamlit NEXUS TRADER dashboard."""


def responsive_css() -> str:
    """Return mobile-first overrides without changing the existing dashboard theme."""
    return r'''<style>
@import url('https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,400,0,0');

/* Keep the existing dark institutional palette; constrain layout, not content. */
html, body, [data-testid="stAppViewContainer"], .stApp {
  max-width: 100%;
  overflow-x: clip;
}
*, *::before, *::after { box-sizing: border-box; }
.block-container { width: 100%; min-width: 0; }
[data-testid="stMainBlockContainer"] { min-width: 0; }

/* Streamlit renders icon names as ligatures. Load the icon font explicitly so
   names such as keyboard_double_arrow_right never fall back to visible text. */
span[data-testid="stIconMaterial"],
[data-testid="stIconMaterial"],
.material-symbols-rounded {
  font-family: "Material Symbols Rounded" !important;
  font-weight: normal !important;
  font-style: normal !important;
  font-size: 24px;
  line-height: 1;
  letter-spacing: normal;
  text-transform: none;
  display: inline-block;
  white-space: nowrap;
  word-wrap: normal;
  direction: ltr;
  font-feature-settings: "liga";
  -webkit-font-feature-settings: "liga";
  -webkit-font-smoothing: antialiased;
  font-variation-settings: "FILL" 0, "wght" 400, "GRAD" 0, "opsz" 24;
}

/* Keep the Streamlit header and its menu controls in the viewport. */
[data-testid="stHeader"] {
  z-index: 1001;
  width: 100%;
  min-width: 0;
}
[data-testid="stHeader"] > div { min-width: 0; }
[data-testid="stToolbar"] { flex-wrap: wrap; }
button[data-testid="stSidebarCollapsedControl"],
button[data-testid="stSidebarCollapseButton"] {
  min-width: 44px;
  min-height: 44px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  z-index: 1002;
}

/* Native Streamlit sidebar remains the navigation, with a viewport-safe drawer
   and a visible built-in close control on phones. */
section[data-testid="stSidebar"] {
  width: min(21rem, 86vw) !important;
  min-width: min(21rem, 86vw) !important;
  max-width: 86vw !important;
  z-index: 1003;
}
section[data-testid="stSidebar"] > div { width: 100%; min-width: 0; }
section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {
  height: 100dvh;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding-bottom: max(1rem, env(safe-area-inset-bottom));
}
section[data-testid="stSidebar"] [data-testid="stRadio"] label {
  min-height: 44px;
  display: flex;
  align-items: center;
  overflow-wrap: anywhere;
}
section[data-testid="stSidebar"] button[data-testid="stSidebarCollapseButton"] {
  position: sticky;
  top: 0;
}

/* Header pills and titles wrap instead of colliding with one another. */
.ph { min-width: 0; row-gap: 8px; }
.ph h2 { min-width: 0; overflow-wrap: anywhere; }
.ph .pill { max-width: 100%; white-space: normal; }

/* Prevent wide Streamlit columns and controls from forcing page-level scroll. */
[data-testid="stHorizontalBlock"],
[data-testid="stVerticalBlock"],
[data-testid="column"] { min-width: 0; }
[data-testid="stTextInput"], [data-testid="stNumberInput"],
[data-testid="stSelectbox"], [data-testid="stMultiSelect"],
[data-testid="stDateInput"], [data-testid="stTimeInput"] { min-width: 0; max-width: 100%; }
[data-testid="stDataFrame"], [data-testid="stTable"] {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}
[data-testid="stPlotlyChart"], .js-plotly-plot, .plot-container { max-width: 100%; min-width: 0; }
[data-testid="stTabs"] [role="tablist"] {
  max-width: 100%;
  overflow-x: auto;
  flex-wrap: nowrap;
  scrollbar-width: thin;
  -webkit-overflow-scrolling: touch;
}
[data-testid="stTabs"] [role="tab"] { flex: 0 0 auto; }
.stButton > button, [data-testid="stDownloadButton"] button {
  min-height: 44px;
  max-width: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
  touch-action: manipulation;
}
input, select, textarea, [role="combobox"] { max-width: 100%; }

@media (max-width: 900px) {
  .block-container { padding-left: clamp(.75rem, 3vw, 1.25rem); padding-right: clamp(.75rem, 3vw, 1.25rem); }
  .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
  .block-container {
    padding: .8rem .7rem calc(2rem + env(safe-area-inset-bottom));
  }
  .ph { align-items: flex-start; }
  .ph h2 { font-size: clamp(1.15rem, 5vw, 1.35rem); line-height: 1.25; }
  .ph .pill { font-size: 9px; padding: 5px 8px; }
  .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .kpi { min-width: 0; padding: 12px 11px; }
  .kpi b { font-size: clamp(1rem, 4.5vw, 1.25rem); overflow-wrap: anywhere; }
  .card { min-width: 0; padding: 13px 12px; overflow-wrap: anywhere; }
  .sum { table-layout: fixed; }
  .sum td { overflow-wrap: anywhere; }
  [data-testid="stHorizontalBlock"] {
    flex-wrap: wrap !important;
    align-items: stretch !important;
    gap: .55rem !important;
  }
  [data-testid="stHorizontalBlock"] > [data-testid="column"] {
    flex: 1 1 100% !important;
    width: 100% !important;
    min-width: 0 !important;
  }
  [data-testid="stMetric"] { min-width: 0; }
  [data-testid="stMetricValue"] { overflow-wrap: anywhere; }
  [data-testid="stDataFrame"] { max-height: 65vh; }
  [data-testid="stDataFrame"] iframe { max-width: 100%; }
  [data-testid="stSidebar"] { width: min(320px, 86vw) !important; min-width: min(320px, 86vw) !important; }
  [data-testid="stHeader"] { min-height: 3rem; }
  [data-testid="stToolbar"] { max-width: calc(100vw - 3.5rem); }
}
@media (max-width: 420px) {
  .block-container { padding-left: .55rem; padding-right: .55rem; }
  .kpis { gap: 7px; }
  .kpi { padding: 10px 9px; }
  .kpi small { font-size: 9px; letter-spacing: .06em; }
  .kpi b { font-size: 1rem; }
  .card { border-radius: 13px; }
  [data-testid="stSidebar"] { width: min(300px, 86vw) !important; min-width: min(300px, 86vw) !important; }
}
</style>'''
