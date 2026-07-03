# dashboard.py — Production-Ready Flash UI (Dropdown Theme Support)
DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>AI Call Agent | Command Center</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600;700&family=JetBrains+Mono&display=swap" rel="stylesheet">
<style>
  :root {
    --bg:          #0b0e14;
    --card:        #151921;
    --card-hover:  #1c222d;
    --border:      rgba(255, 255, 255, 0.08);
    --text:        #f8fafc;
    --muted:       #94a3b8;
    --accent:      #6366f1;
    --accent-glow: rgba(99, 102, 241, 0.3);
    
    --green:       #10b981;
    --red:         #ef4444;
    --yellow:      #f59e0b;
    --blue:        #3b82f6;
    --purple:      #a855f7;
    
    --font-main:  'Outfit', sans-serif;
    --font-mono:  'JetBrains Mono', monospace;
    
    --header-bg: rgba(21, 25, 33, 0.8);
    --msg-caller: #1e293b;
    --search-input-bg: #151921;
    --dropdown-bg: #1c222d;
  }

  [data-theme="light"] {
    --bg:          #f8fafc;
    --card:        #ffffff;
    --card-hover:  #f1f5f9;
    --border:      rgba(0, 0, 0, 0.08);
    --text:        #0f172a;
    --muted:       #64748b;
    --accent:      #4f46e5;
    --accent-glow: rgba(79, 70, 229, 0.2);
    
    --header-bg: rgba(255, 255, 255, 0.8);
    --msg-caller: #e2e8f0;
    --search-input-bg: #ffffff;
    --dropdown-bg: #ffffff;
  }

  * { box-sizing: border-box; margin: 0; padding: 0; }
  
  body {
    background: var(--bg);
    color: var(--text);
    font-family: var(--font-main);
    font-size: 16px;
    min-height: 100vh;
    overflow-x: hidden;
    transition: background 0.3s ease, color 0.3s ease;
    background-image: 
        radial-gradient(circle at 0% 0%, rgba(99, 102, 241, 0.05) 0%, transparent 50%),
        radial-gradient(circle at 100% 100%, rgba(168, 85, 247, 0.05) 0%, transparent 50%);
  }

  /* ── Layout ── */
  header {
    height: 70px;
    background: var(--header-bg);
    backdrop-filter: blur(12px);
    border-bottom: 1px solid var(--border);
    padding: 0 32px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    position: sticky;
    top: 0;
    z-index: 50;
  }

  .logo {
    display: flex;
    align-items: center;
    gap: 12px;
    font-weight: 700;
    font-size: 20px;
    letter-spacing: -0.02em;
    color: var(--text);
  }

  .status-cluster {
    display: flex;
    align-items: center;
    gap: 20px;
  }

  main {
    padding: 32px;
    max-width: 1600px;
    margin: 0 auto;
  }

  /* ── Theme Dropdown ── */
  .theme-select-container {
    position: relative;
    width: 120px;
  }
  .theme-select {
    width: 100%;
    background: var(--card);
    border: 1px solid var(--border);
    color: var(--text);
    padding: 8px 12px;
    border-radius: 10px;
    font-family: var(--font-main);
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    appearance: none;
    outline: none;
    transition: all 0.2s;
  }
  .theme-select:hover { border-color: var(--accent); }
  .theme-select-container::after {
    content: '';
    position: absolute;
    right: 12px;
    top: 50%;
    transform: translateY(-50%);
    width: 8px;
    height: 8px;
    border-right: 2px solid var(--muted);
    border-bottom: 2px solid var(--muted);
    transform: translateY(-70%) rotate(45deg);
    pointer-events: none;
  }

  /* ── Section Headers ── */
  .section-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 20px;
    margin-top: 40px;
  }
  .section-header:first-child { margin-top: 0; }
  
  .section-title {
    font-size: 12px;
    font-weight: 700;
    color: var(--muted);
    text-transform: uppercase;
    letter-spacing: 0.1em;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .section-title::before {
    content: '';
    width: 4px;
    height: 16px;
    background: var(--accent);
    border-radius: 2px;
    box-shadow: 0 0 8px var(--accent-glow);
  }

  /* ── System Health Bar ── */
  .health-bar {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 16px;
    margin-bottom: 32px;
  }
  .health-item {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px;
    display: flex;
    align-items: center;
    gap: 16px;
    transition: all 0.2s ease;
  }
  .health-item:hover {
    border-color: rgba(255, 255, 255, 0.15);
    transform: translateY(-2px);
  }
  .health-icon {
    width: 40px;
    height: 40px;
    border-radius: 10px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 20px;
  }
  .health-info .label { font-size: 12px; color: var(--muted); font-weight: 600; text-transform: uppercase; }
  .health-info .status { font-size: 16px; font-weight: 700; }
  
  .status-ok { color: var(--green); }
  .status-warn { color: var(--yellow); }
  .status-err { color: var(--red); }
  
  .bg-green { background: rgba(16, 185, 129, 0.1); color: var(--green); }
  .bg-red { background: rgba(239, 68, 68, 0.1); color: var(--red); }
  .bg-blue { background: rgba(59, 130, 246, 0.1); color: var(--blue); }
  .bg-purple { background: rgba(168, 85, 247, 0.1); color: var(--purple); }

  /* ── KPI Grid ── */
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
    gap: 16px;
  }
  .kpi-card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 24px;
    position: relative;
    overflow: hidden;
  }
  .kpi-card .label { font-size: 12px; color: var(--muted); font-weight: 600; margin-bottom: 12px; }
  .kpi-card .value { font-size: 32px; font-weight: 700; line-height: 1; margin-bottom: 8px; }
  
  /* ── Charts & Lists ── */
  .grid-2 { display: grid; grid-template-columns: 2fr 1fr; gap: 24px; }
  @media (max-width: 1100px) { .grid-2 { grid-template-columns: 1fr; } }

  .panel {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 24px;
  }
  
  /* ── Tables ── */
  .table-container { width: 100%; overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; min-width: 800px; }
  th {
    text-align: left;
    padding: 12px 16px;
    font-size: 12px;
    font-weight: 700;
    color: var(--muted);
    text-transform: uppercase;
    letter-spacing: 0.05em;
    border-bottom: 1px solid var(--border);
  }
  td { padding: 16px; border-bottom: 1px solid var(--border); font-size: 13px; }
  tr:hover td { background: var(--card-hover); }
  .player-cell {
        display: flex;
        align-items: center;
        gap: 12px;
    }
    .seek-bar {
        flex: 1;
        height: 4px;
        -webkit-appearance: none;
        background: var(--border);
        border-radius: 2px;
        outline: none;
        cursor: pointer;
    }
    .seek-bar::-webkit-slider-thumb {
        -webkit-appearance: none;
        width: 10px;
        height: 10px;
        background: var(--accent);
        border-radius: 50%;
        transition: transform 0.1s;
    }
    .seek-bar:hover::-webkit-slider-thumb {
        transform: scale(1.4);
    }
    .play-btn {
        background: none;
        border: none;
        color: var(--accent);
        cursor: pointer;
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 4px;
        transition: transform 0.1s;
    }
    .play-btn:hover { transform: scale(1.1); color: var(--green); }
  
  .badge {
    padding: 4px 10px; border-radius: 6px; font-size: 11px; font-weight: 700;
    text-transform: uppercase;
  }

  .range-btn {
    background: var(--card);
    border: 1px solid var(--border);
    color: var(--text);
    cursor: pointer;
    padding: 6px 12px;
    border-radius: 8px;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    transition: all 0.2s ease;
  }
  .range-btn.active {
    background: var(--accent);
    color: #ffffff;
    border-color: var(--accent);
    box-shadow: 0 0 10px var(--accent-glow);
  }
  .range-btn:hover:not(.active) {
    background: var(--card-hover);
    border-color: rgba(255, 255, 255, 0.2);
  }

  /* ── Action Buttons ── */
  .btn-group { display: flex; gap: 8px; }
  .btn-sm {
    padding: 6px 12px; border-radius: 8px; border: 1px solid var(--border);
    font-size: 11px; font-weight: 700; cursor: pointer; transition: all 0.2s;
    text-transform: uppercase; font-family: var(--font-main);
  }
  .btn-approve { background: rgba(16, 185, 129, 0.1); color: var(--green); border-color: rgba(16, 185, 129, 0.2); }
  .btn-approve:hover { background: var(--green); color: #fff; }
  .btn-reject { background: rgba(239, 68, 68, 0.1); color: var(--red); border-color: rgba(239, 68, 68, 0.2); }
  .btn-reject:hover { background: var(--red); color: #fff; }
  
  /* ── Search ── */
  .search-box { position: relative; max-width: 400px; width: 100%; }
  .search-box input {
    width: 100%; background: var(--search-input-bg); border: 1px solid var(--border);
    color: var(--text); padding: 10px 16px 10px 40px; border-radius: 10px;
    font-family: var(--font-main); outline: none;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%2394a3b8' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Ccircle cx='11' cy='11' r='8'/%3E%3Cline x1='21' y1='21' x2='16.65' y2='16.65'/%3E%3C/svg%3E");
    background-repeat: no-repeat;
    background-position: 14px center;
  }

  /* ── Modal ── */
  .modal-overlay {
    position: fixed; inset: 0; background: rgba(0,0,0,0.6);
    backdrop-filter: blur(4px); z-index: 100; display: none;
    align-items: center; justify-content: center; padding: 20px;
  }
  .modal-overlay.open { display: flex; }
  .modal {
    background: var(--card); border: 1px solid var(--border);
    border-radius: 20px; width: 100%; max-width: 800px;
    max-height: 90vh; overflow-y: auto; position: relative;
  }
  .modal-header {
    padding: 20px 24px; border-bottom: 1px solid var(--border);
    display: flex; justify-content: space-between; align-items: center;
    position: sticky; top: 0; background: var(--card); z-index: 10;
  }

  .message.agent { align-self: flex-end; background: var(--accent); color: #fff; border-bottom-right-radius: 4px; }

  .transcript-container { padding: 24px; display: flex; flex-direction: column; gap: 12px; }
  .message { max-width: 80%; padding: 12px 16px; border-radius: 16px; font-size: 15px; }
  .message.caller { align-self: flex-start; background: var(--msg-caller); border-bottom-left-radius: 4px; }

  .modal-summary { 
    display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); 
    gap: 16px; padding: 16px 24px; background: var(--card-hover); border-bottom: 1px solid var(--border);
  }
  .summary-item .label { font-size: 10px; color: var(--muted); text-transform: uppercase; font-weight: 700; margin-bottom: 4px; }
  .summary-item .val { font-size: 14px; font-weight: 600; }
  
  .tool-tag {
    display: flex; align-items: center; gap: 8px; padding: 6px 0; 
    font-size: 13px; font-weight: 600; color: var(--text);
    border-bottom: 1px solid var(--border); margin-bottom: 4px;
    opacity: 0.85;
  }
  .tool-tag svg { width: 14px; height: 14px; }
  .tool-tag.success svg { color: var(--green); }
  .tool-tag.fail svg { color: var(--red); }

  .download-bar {
    padding: 16px 24px; border-top: 1px solid var(--border); display: flex; gap: 12px;
    background: var(--header-bg); position: sticky; bottom: 0;
  }
  .dl-btn {
    flex: 1; padding: 10px; border-radius: 10px; border: 1px solid var(--border);
    background: var(--card); color: var(--text); font-family: var(--font-main);
    font-size: 13px; font-weight: 600; cursor: pointer; display: flex; align-items: center;
    justify-content: center; gap: 8px; transition: all 0.2s; text-decoration: none;
  }
  .dl-btn:hover { background: var(--accent); color: #fff; border-color: var(--accent); }
</style>
</head>
<body>

<header>
  <div class="logo">
    <div style="width:32px; height:32px; background:var(--accent); border-radius:8px; display:flex; align-items:center; justify-content:center; color:#fff; box-shadow:0 0 15px var(--accent-glow)">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 8V4H8"/><rect width="16" height="12" x="4" y="8" rx="2"/><path d="M2 14h2"/><path d="M20 14h2"/><path d="M15 13v2"/><path d="M9 13v2"/></svg>
    </div>
    AI Command Center
  </div>
  
  <div class="status-cluster">
    <div class="theme-select-container">
        <select class="theme-select" id="theme-selector" onchange="setTheme(this.value)">
            <option value="dark">🌙 Dark</option>
            <option value="light">☀️ Light</option>
            <option value="system">💻 System</option>
        </select>
    </div>
    <div class="search-box">
      <input type="text" id="search-input" placeholder="Search..." onkeydown="if(event.key==='Enter')doSearch()">
    </div>
  </div>
</header>

<main>
  <div class="section-title">System Infrastructure</div>
  <div class="health-bar" id="health-grid">
    <div class="health-item">
        <div class="health-icon bg-green">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/></svg>
        </div>
        <div class="health-info">
            <div class="label">Gemini API</div>
            <div class="status status-ok" id="h-gemini">Connected</div>
        </div>
    </div>
    <div class="health-item">
        <div class="health-icon bg-blue">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>
        </div>
        <div class="health-info">
            <div class="label">Circuit Breaker</div>
            <div class="status status-ok" id="h-cb">Closed</div>
        </div>
    </div>
    <div class="health-item">
        <div class="health-icon bg-purple">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>
        </div>
        <div class="health-info">
            <div class="label">Resource Usage</div>
            <div class="status" id="h-res">Mem: 34%</div>
        </div>
    </div>
    <div class="health-item">
        <div class="health-icon bg-red">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="4.93" y1="4.93" x2="19.07" y2="19.07"/></svg>
        </div>
        <div class="health-info">
            <div class="label">Rate Limiter</div>
            <div class="status" id="h-limit">0 Blocks/hr</div>
        </div>
    </div>
  </div>

  <div class="section-header">
    <div class="section-title">Performance Metrics</div>
    <div style="display:flex; gap:8px;">
        <button id="btn-range-1" class="range-btn" onclick="selectRange(1)">Today</button>
        <button id="btn-range-7" class="range-btn active" onclick="selectRange(7)">Week</button>
        <button id="btn-range-90" class="range-btn" onclick="selectRange(90)">All Time</button>
    </div>
  </div>
  
  <div class="kpi-grid">
    <div class="kpi-card"><div class="label">Total Calls</div><div class="value" id="k-total">0</div></div>
    <div class="kpi-card"><div class="label">Avg Duration</div><div class="value" id="k-duration">0s</div></div>
    <div class="kpi-card"><div class="label">Total Duration</div><div class="value" id="k-total-duration">0s</div></div>
    <div class="kpi-card"><div class="label">Avg Latency</div><div class="value" id="k-latency">0ms</div></div>
    <div class="kpi-card"><div class="label">Resolution Rate</div><div class="value" id="k-res">0%</div></div>
    <div class="kpi-card"><div class="label">Handoffs</div><div class="value" id="k-handoff">0</div></div>
  </div>

  <div class="grid-2" style="margin-top:24px;">
    <div class="panel">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-top:0; margin-bottom:20px;">
            <div class="section-title" style="margin-top:0; margin-bottom:0;">Live Call Stream</div>
            <div style="font-size:12px; font-weight:700; color:var(--muted); font-family:var(--font-mono); letter-spacing:0.05em; display:flex; gap:12px; align-items:center;">
                <span style="display:inline-flex; align-items:center; gap:6px;"><span style="width:8px; height:8px; border-radius:50%; background:var(--blue);"></span>Inbound: <span id="p-inbound" style="color:var(--text); font-weight:800;">0</span></span>
                <span style="color:var(--border);">|</span>
                <span style="display:inline-flex; align-items:center; gap:6px;"><span style="width:8px; height:8px; border-radius:50%; background:var(--purple);"></span>Outbound: <span id="p-outbound" style="color:var(--text); font-weight:800;">0</span></span>
            </div>
        </div>
        <div class="table-container">
            <table>
                <thead>
                    <tr><th>Call SID</th><th>User</th><th>Duration</th><th>Latency</th><th>Outcome</th><th>Rec</th><th></th></tr>
                </thead>
                <tbody id="calls-tbody"></tbody>
            </table>
        </div>
        <div id="pagination-controls" style="display:flex; justify-content:space-between; align-items:center; margin-top:16px;">
            <div id="page-info" style="font-size:13px; color:var(--muted)">Loading...</div>
            <div class="btn-group">
                <button id="btn-prev" class="btn-sm" onclick="changePage(-1)" disabled>Previous</button>
                <button id="btn-next" class="btn-sm" onclick="changePage(1)">Next</button>
            </div>
        </div>
    </div>

    <div style="display:flex; flex-direction:column; gap:24px;">
        <div class="panel" style="background: var(--card-hover); border-color: var(--accent);">
            <div class="section-title" style="margin-top:0; margin-bottom:16px;">System Alerts</div>
            <div id="alerts-container"><div style="color:var(--muted); font-size:13px; text-align:center;">Scanning...</div></div>
        </div>
        <div class="panel">
            <div class="section-title" style="margin-top:0; margin-bottom:16px;">Common Queries</div>
            <div id="tool-breakdown"></div>
        </div>
    </div>
  </div>

  <div class="panel" style="margin-top:24px; overflow-x: auto;">
      <div class="section-title" style="margin-top:0; margin-bottom:20px;">Pending Property Updates</div>
      <div class="table-container">
          <table>
              <thead>
                  <tr><th>Req ID</th><th>Property</th><th>Field</th><th>New Value</th><th>Actions</th></tr>
              </thead>
              <tbody id="updates-tbody">
                  <tr><td colspan="5" style="text-align:center; color:var(--muted); padding:40px;">No pending requests</td></tr>
              </tbody>
          </table>
      </div>
  </div>
</main>

<div class="modal-overlay" id="modal-overlay" onclick="closeModal(event)">
  <div class="modal" id="modal-body">
    <div class="modal-header">
        <div>
            <div id="m-sid" style="font-family:var(--font-mono); font-size:11px; color:var(--muted); margin-bottom:4px;"></div>
            <div id="m-user" style="font-size:20px; font-weight:700;"></div>
        </div>
        <button onclick="closeModalBtn()" style="background:none; border:none; color:var(--muted); font-size:24px; cursor:pointer;">✕</button>
    </div>
    <div class="modal-summary" id="m-summary"></div>
    <div style="padding: 24px 24px 0 24px;"><div class="section-title">Timeline & Tools</div></div>
    <div class="transcript-container" id="m-transcript"></div>
    <div class="download-bar" id="m-downloads"></div>
  </div>
</div>

<script>
let currentDays = 7;
let currentOffset = 0;
const pageLimit = 11;
let totalCalls = 0;
let currentTheme = localStorage.getItem('theme') || 'system';

function setTheme(theme) {
    currentTheme = theme;
    localStorage.setItem('theme', theme);
    document.getElementById('theme-selector').value = theme;
    
    if (theme === 'system') {
        const isDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
        document.documentElement.setAttribute('data-theme', isDark ? 'dark' : 'light');
    } else {
        document.documentElement.setAttribute('data-theme', theme);
    }
}

async function fetchJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(r.statusText);
  return r.json();
}

async function loadAll() {
  try {
    const [sumResp, alertsResp, healthResp] = await Promise.all([
      fetchJSON(`/api/metrics/summary?days=${currentDays}`),
      fetchJSON('/api/alerts?days=1'),
      fetchJSON('/health')
    ]);
    renderKPIs(sumResp.summary || {});
    renderHealth(healthResp);
    renderAlerts(alertsResp.alerts || []);
    renderToolBreakdown(sumResp.summary?.top_tools || []);
    
    // Load first page of calls
    currentOffset = 0;
    await loadCalls();
  } catch(e) { console.error(e); }
}

async function loadCalls() {
    try {
        const resp = await fetchJSON(`/api/calls?limit=${pageLimit}&offset=${currentOffset}`);
        totalCalls = resp.total || 0;
        renderCallsTable(resp.calls || []);
        updatePaginationUI();
    } catch(e) { console.error("Load Calls Error:", e); }
}

function updatePaginationUI() {
    const btnPrev = document.getElementById('btn-prev');
    const btnNext = document.getElementById('btn-next');
    const pageInfo = document.getElementById('page-info');

    btnPrev.disabled = (currentOffset === 0);
    btnNext.disabled = (currentOffset + pageLimit >= totalCalls);

    const start = totalCalls === 0 ? 0 : currentOffset + 1;
    const end = Math.min(currentOffset + pageLimit, totalCalls);
    pageInfo.innerText = `Showing ${start}-${end} of ${totalCalls} calls`;
}

async function changePage(dir) {
    const newOffset = currentOffset + (dir * pageLimit);
    if (newOffset >= 0 && (dir < 0 || newOffset < totalCalls)) {
        currentOffset = newOffset;
        await loadCalls();
    }
}

async function loadUpdates() {
    try {
        const resp = await fetchJSON('/api/updates/pending');
        const updates = resp.data || [];
        const tbody = document.getElementById('updates-tbody');
        
        if (!updates.length) {
            tbody.innerHTML = '<tr><td colspan="5" style="text-align:center; color:var(--muted); padding:40px;">No pending requests</td></tr>';
            return;
        }

        tbody.innerHTML = updates.map(u => `
            <tr>
                <td style="font-family:var(--font-mono); font-size:11px;">#${u.requestId}</td>
                <td style="font-weight:600;">${u.propertyNo}</td>
                <td><span class="badge" style="background:var(--accent-glow); color:var(--accent)">${u.fieldName}</span></td>
                <td style="font-family:var(--font-mono); font-size:12px; color:var(--green)">${u.newValue}</td>
                <td>
                    <div class="btn-group">
                        <button class="btn-sm btn-approve" onclick="processUpdate(${u.requestId}, 'approve')">Approve</button>
                        <button class="btn-sm btn-reject" onclick="processUpdate(${u.requestId}, 'reject')">Reject</button>
                    </div>
                </td>
            </tr>
        `).join('');
    } catch(e) { console.error("Updates Load Error:", e); }
}

async function processUpdate(id, action) {
    let reason = "";
    if (action === 'reject') {
        reason = prompt("Please enter rejection reason:", "Incorrect data provided");
        if (reason === null) return;
    }

    try {
        const url = `/api/updates/${action}`;
        const resp = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ 
                requestId: id, 
                reviewedBy: "Officer-UI",
                rejectionReason: reason
            })
        });
        const data = await resp.json();
        if (data.success) {
            alert(`Request #${id} ${action}d successfully!`);
            loadUpdates();
        } else {
            alert(`Error: ${data.message}`);
        }
    } catch(e) { alert("Failed to process request."); }
}

function renderHealth(h) {
    const geminiState = h.circuit_breakers?.gemini?.state || 'closed';
    const geminiEl = document.getElementById('h-gemini');
    if (geminiState === 'closed') {
        geminiEl.textContent = 'Stable';
        geminiEl.className = 'status status-ok';
    } else if (geminiState === 'half_open') {
        geminiEl.textContent = 'Recovering';
        geminiEl.className = 'status status-warn';
    } else {
        geminiEl.textContent = 'Degraded';
        geminiEl.className = 'status status-err';
    }

    const toolsState = (h.circuit_breakers?.tools?.state || 'closed').toUpperCase();
    const cbEl = document.getElementById('h-cb');
    cbEl.textContent = toolsState;
    if (toolsState === 'CLOSED') {
        cbEl.className = 'status status-ok';
    } else if (toolsState === 'HALF_OPEN') {
        cbEl.className = 'status status-warn';
    } else {
        cbEl.className = 'status status-err';
    }

    document.getElementById('h-res').textContent = `Uptime: ${Math.floor(h.uptime_s / 3600)}h ${Math.floor((h.uptime_s % 3600)/60)}m`;
}

function renderKPIs(s) {
    document.getElementById('k-total').textContent = s.total_calls ?? 0;
    document.getElementById('k-duration').textContent = fmt_dur(s.avg_duration_secs ?? 0);
    document.getElementById('k-total-duration').textContent = fmt_dur(s.total_duration_secs ?? 0);
    document.getElementById('k-latency').textContent = (s.avg_latency_ms ?? 0) + 'ms';
    document.getElementById('k-res').textContent = Math.round(s.resolution_rate || 0) + '%';
    document.getElementById('k-handoff').textContent = s.escalated ?? 0;
    document.getElementById('p-inbound').textContent = s.inbound ?? 0;
    document.getElementById('p-outbound').textContent = s.outbound ?? 0;
}

function renderAlerts(alerts) {
    const c = document.getElementById('alerts-container');
    if (!alerts.length) { 
        c.innerHTML = `
            <div style="color:var(--green); text-align:center; display:flex; flex-direction:column; align-items:center; gap:8px;">
                <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>
                <span>Systems Nominal</span>
            </div>
        `; 
        return; 
    }
    c.innerHTML = alerts.map(a => `
        <div style="color:var(--red); font-size:13px; margin-bottom:8px; display:flex; gap:8px; align-items:center;">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>
            <span>${a.message}</span>
        </div>
    `).join('');
}

function renderCallsTable(calls) {
    const tbody = document.getElementById('calls-tbody');
    tbody.innerHTML = calls.map(c => {
        const isPlaying = activeAudio && activeAudio.src.includes(c.call_sid) && !activeAudio.paused;
        return `
            <tr onclick="openCallDetail('${c.call_sid}')" style="cursor:pointer" id="row-${c.call_sid}">
                <td style="font-family:var(--font-mono); font-size:11px;">...${c.call_sid.slice(-8)}</td>
                <td style="font-weight:600;">${c.caller_phone || 'Anonymous'}</td>
                <td>${fmt_dur(c.duration_secs)}</td>
                <td style="color:${c.avg_latency > 1500 ? 'var(--red)' : (c.avg_latency > 800 ? 'var(--yellow)' : 'var(--muted)')}">${c.avg_latency}ms</td>
                <td><span class="badge" style="background:${getOutcomeColor(c.outcome)}15; color:${getOutcomeColor(c.outcome)}">${c.outcome}</span></td>
                <td style="width:160px;">
                    ${c.recording ? `
                        <div class="player-cell" onclick="event.stopPropagation()">
                            <button class="play-btn" onclick="togglePlayback('${c.call_sid}')" id="btn-${c.call_sid}">
                                ${isPlaying ? pauseIcon : playIcon}
                            </button>
                            <input type="range" class="seek-bar" id="seek-${c.call_sid}" value="0" min="0" max="100" oninput="manualSeek('${c.call_sid}')">
                        </div>
                    ` : '<span style="opacity:0.3">—</span>'}
                </td>
                <td style="color:var(--accent); font-weight:800;">→</td>
            </tr>
        `;
    }).join('');
}

const playIcon = `<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>`;
const pauseIcon = `<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16"></rect><rect x="14" y="4" width="4" height="16"></rect></svg>`;

let activeAudio = new Audio();
let currentPlayingSid = null;

function togglePlayback(sid) {
    const url = `/api/recordings/${sid}.mp3`;
    const btn = document.getElementById(`btn-${sid}`);
    const seek = document.getElementById(`seek-${sid}`);

    if (currentPlayingSid === sid) {
        if (activeAudio.paused) {
            activeAudio.play();
            btn.innerHTML = pauseIcon;
        } else {
            activeAudio.pause();
            btn.innerHTML = playIcon;
        }
    } else {
        // Stop current
        if (currentPlayingSid) {
            const oldBtn = document.getElementById(`btn-${currentPlayingSid}`);
            if (oldBtn) oldBtn.innerHTML = playIcon;
        }
        
        currentPlayingSid = sid;
        activeAudio.src = url;
        activeAudio.play().catch(() => alert("Recording not ready."));
        btn.innerHTML = pauseIcon;
        
        activeAudio.ontimeupdate = () => {
            if (currentPlayingSid === sid && seek) {
                const pct = (activeAudio.currentTime / activeAudio.duration) * 100;
                seek.value = pct || 0;
            }
        };
        activeAudio.onended = () => {
            btn.innerHTML = playIcon;
            seek.value = 0;
            currentPlayingSid = null;
        };
    }
}

function manualSeek(sid) {
    if (currentPlayingSid === sid) {
        const seek = document.getElementById(`seek-${sid}`);
        const time = (seek.value / 100) * activeAudio.duration;
        activeAudio.currentTime = time;
    }
}

function renderToolBreakdown(tools) {
    const container = document.getElementById('tool-breakdown');
    if (!tools || !tools.length) {
        container.innerHTML = '<div style="color:var(--muted); font-size:13px; text-align:center; padding:20px;">No queries recorded</div>';
        return;
    }
    const max = tools[0].calls;
    container.innerHTML = tools.map(t => `
        <div style="margin-bottom:12px;">
            <div style="display:flex; justify-content:space-between; font-size:14px; margin-bottom:4px;"><span>${t.name}</span><span>${t.calls}</span></div>
            <div style="height:4px; background:var(--border); border-radius:2px; overflow:hidden;"><div style="height:100%; width:${(t.calls/max)*100}%; background:var(--accent);"></div></div>
        </div>
    `).join('');
}

async function openCallDetail(sid) {
    document.getElementById('modal-overlay').classList.add('open');
    document.getElementById('m-sid').textContent = sid;
    document.getElementById('m-user').textContent = 'Loading...';
    document.getElementById('m-summary').innerHTML = '';
    document.getElementById('m-transcript').innerHTML = '<div style="text-align:center; padding:40px; color:var(--muted);">Loading session data...</div>';
    document.getElementById('m-downloads').innerHTML = '';

    try {
        const c = await fetchJSON(`/api/calls/${sid}`);
        document.getElementById('m-user').textContent = c.caller_phone || 'Incoming Call';
        
        // Render Summary Grid
        document.getElementById('m-summary').innerHTML = `
            <div class="summary-item"><div class="label">Duration</div><div class="val">${fmt_dur(c.duration_secs)}</div></div>
            <div class="summary-item"><div class="label">Outcome</div><div class="val" style="color:${getOutcomeColor(c.outcome)}">${c.outcome.toUpperCase()}</div></div>
            <div class="summary-item"><div class="label">Started</div><div class="val">${new Date(c.started_at).toLocaleTimeString()}</div></div>
            <div class="summary-item"><div class="label">Tools</div><div class="val">${c.tool_calls?.length || 0} used</div></div>
        `;

        // Render Combined Transcript & Tool Calls
        let html = '';
        const timeline = [];
        (c.transcript || []).forEach(t => timeline.push({...t, type:'msg'}));
        (c.tool_calls || []).forEach(t => timeline.push({...t, type:'tool', timestamp: t.timestamp}));
        
        timeline.sort((a,b) => new Date(a.timestamp) - new Date(b.timestamp));

        html = timeline.map(item => {
            if (item.type === 'msg') {
                return `<div class="message ${item.role}">${item.text}</div>`;
            } else {
                return `
                    <div class="tool-tag ${item.success ? 'success' : 'fail'}">
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
                        <span>${item.name} <small style="opacity:0.6">(${item.duration_ms}ms)</small></span>
                    </div>
                `;
            }
        }).join('');
        
        document.getElementById('m-transcript').innerHTML = html || '<div style="color:var(--muted); text-align:center;">No activity recorded.</div>';

        // Render Download Bar
        const iconDL = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>`;
        document.getElementById('m-downloads').innerHTML = `
            <a href="/api/calls/${sid}" download="${sid}.json" class="dl-btn">${iconDL} Call Log</a>
            ${c.recording ? `<a href="/api/recordings/${sid}.mp3" download="${sid}.mp3" class="dl-btn">${iconDL} Recording</a>` : ''}
        `;

    } catch(e) { 
        document.getElementById('m-transcript').innerHTML = `<div style="color:var(--red); text-align:center;">Error loading call details.</div>`;
    }
}

function getOutcomeColor(o) { return o==='resolved' ? '#10b981' : (o==='escalated'?'#f59e0b':'#94a3b8'); }
function closeModalBtn() { document.getElementById('modal-overlay').classList.remove('open'); }
function closeModal(e) { if (e.target.id === 'modal-overlay') closeModalBtn(); }
function selectRange(d) {
    currentDays = d;
    document.querySelectorAll('.range-btn').forEach(btn => {
        btn.classList.remove('active');
    });
    const activeBtn = document.getElementById(`btn-range-${d}`);
    if (activeBtn) activeBtn.classList.add('active');
    loadAll();
}
function fmt_dur(s) { const m=Math.floor(s/60), sec=s%60; return m>0?`${m}m ${sec}s`:`${sec}s`; }

setTheme(currentTheme);
loadAll();
loadUpdates();
setInterval(loadAll, 15000);
setInterval(loadUpdates, 30000);
window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { if (currentTheme === 'system') setTheme('system'); });
</script>
</body>
</html>
"""
