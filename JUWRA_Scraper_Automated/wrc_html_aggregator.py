import json
from collections import defaultdict

INPUT_FILE = "wrc_raw.jsonl"
OUTPUT_FILE = "wrc_sorter.html"

def format_years(years):
    years = sorted(set(years))
    if not years:
        return ""
    ranges = []
    start = prev = years[0]
    for y in years[1:]:
        if y == prev + 1:
            prev = y
        else:
            ranges.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = y
    ranges.append(f"{start}-{prev}" if start != prev else str(start))
    return ", ".join(ranges)

GROUP_ORDER = [
    "G1","G2","G3","G4",
    "A*","B*","C*","D*","E*",
    '"S"',"A","Dsl",
    "B","B9","B10","B11","B12","B13",
    "A4","A5","A6","A7","A8","A9",
    "N","N1","N2","N3","N4",
    "R2","R3",
    "A0","A1","A2","A3","A10",
    "RC1","RC2","RC3","RC4","RC5","RGT",
    "ASN",
    "Rally1","Rally2","Rally3","Rally4","Rally5"
]
GROUP_RANK = {g: i for i, g in enumerate(GROUP_ORDER)}

def load_data(path):
    records = []
    with open(path, "r") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records

def aggregate(records):
    stats = defaultdict(lambda: {
        "years": set(),
        "entered": 0,
        "finished": 0,
        "dnf": 0,
        "group_wins": 0,
        "overall_wins": 0,
    })
    for r in records:
        group = r.get("group", "??")
        if not group or group == "??":
            continue
        key = (r.get("car", "Unknown"), group)
        s = stats[key]
        s["years"].add(r["season"])
        s["entered"] += 1
        if r.get("status") == "finished":
            s["finished"] += 1
        else:
            s["dnf"] += 1
        if r.get("group_win"):
            s["group_wins"] += 1
        if r.get("position") == 1:
            s["overall_wins"] += 1
    return stats

def build_rows(stats):
    rows = []
    for (car, group), s in stats.items():
        years_list = sorted(s["years"])
        rows.append({
            "car": car,
            "group": group,
            "years_active": format_years(years_list),
            "num_years": len(years_list),
            "year_start": years_list[0] if years_list else 9999,
            "year_end": years_list[-1] if years_list else 0,
            "entered": s["entered"],
            "finished": s["finished"],
            "dnf": s["dnf"],
            "group_wins": s["group_wins"],
            "overall_wins": s["overall_wins"],
            "group_rank": GROUP_RANK.get(group, 999),
            "drivers_champ": "",
            "mfr_champ": "",
        })
    # Default sort: group chronological, then car alphabetical
    rows.sort(key=lambda r: (r["group_rank"], r["car"].lower()))
    return rows

print("Loading data...")
records = load_data(INPUT_FILE)
print(f"Loaded {len(records)} records")
stats = aggregate(records)
print(f"Aggregated {len(stats)} car/group combinations")
rows = build_rows(stats)
print(f"Built {len(rows)} rows")

# Encode as JSON for embedding
data_json = json.dumps(rows, separators=(',', ':'))

HTML = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>WRC Car Statistics 1973–2025</title>
<link href="https://fonts.googleapis.com/css2?family=Bebas+Neue&family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@300;400;600&display=swap" rel="stylesheet">
<style>
  :root {{
    --bg: #0a0a0a;
    --surface: #111111;
    --surface2: #1a1a1a;
    --border: #2a2a2a;
    --accent: #e8c547;
    --accent2: #c0392b;
    --text: #e8e8e8;
    --text-dim: #666;
    --text-mid: #999;
    --mono: 'IBM Plex Mono', monospace;
    --sans: 'IBM Plex Sans', sans-serif;
    --display: 'Bebas Neue', sans-serif;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: var(--bg);
    color: var(--text);
    font-family: var(--sans);
    font-size: 13px;
    min-height: 100vh;
  }}
  /* HEADER */
  #header {{
    background: var(--surface);
    border-bottom: 2px solid var(--accent);
    padding: 20px 24px 16px;
    position: sticky;
    top: 0;
    z-index: 100;
    box-shadow: 0 4px 24px rgba(0,0,0,0.6);
  }}
  #header-top {{
    display: flex;
    align-items: baseline;
    gap: 16px;
    margin-bottom: 14px;
  }}
  h1 {{
    font-family: var(--display);
    font-size: 36px;
    letter-spacing: 2px;
    color: var(--accent);
    line-height: 1;
  }}
  #subtitle {{
    font-family: var(--mono);
    font-size: 11px;
    color: var(--text-dim);
    letter-spacing: 1px;
  }}
  #stats-bar {{
    font-family: var(--mono);
    font-size: 10px;
    color: var(--text-dim);
    letter-spacing: 0.5px;
  }}
  #stats-bar span {{ color: var(--accent); }}
  /* CONTROLS */
  #controls {{
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
    align-items: center;
  }}
  #search {{
    background: var(--bg);
    border: 1px solid var(--border);
    color: var(--text);
    font-family: var(--mono);
    font-size: 12px;
    padding: 6px 10px;
    width: 220px;
    outline: none;
    transition: border-color 0.15s;
  }}
  #search:focus {{ border-color: var(--accent); }}
  #search::placeholder {{ color: var(--text-dim); }}
  select {{
    background: var(--bg);
    border: 1px solid var(--border);
    color: var(--text);
    font-family: var(--mono);
    font-size: 11px;
    padding: 6px 8px;
    outline: none;
    cursor: pointer;
    transition: border-color 0.15s;
  }}
  select:focus {{ border-color: var(--accent); }}
  .ctrl-label {{
    font-family: var(--mono);
    font-size: 10px;
    color: var(--text-dim);
    letter-spacing: 0.5px;
    text-transform: uppercase;
  }}
  .ctrl-group {{
    display: flex;
    align-items: center;
    gap: 6px;
  }}
  #reset-btn {{
    background: transparent;
    border: 1px solid var(--border);
    color: var(--text-dim);
    font-family: var(--mono);
    font-size: 10px;
    padding: 6px 10px;
    cursor: pointer;
    letter-spacing: 1px;
    text-transform: uppercase;
    transition: all 0.15s;
  }}
  #reset-btn:hover {{ border-color: var(--accent2); color: var(--accent2); }}

  /* TABLE WRAPPER */
  #table-wrap {{
    overflow-x: auto;
    padding: 0 0 40px;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-family: var(--mono);
    font-size: 11px;
  }}
  thead {{
    position: sticky;
    top: 0;
    z-index: 50;
  }}
  thead tr {{
    background: var(--surface2);
    border-bottom: 1px solid var(--border);
  }}
  th {{
    padding: 10px 12px;
    text-align: left;
    font-size: 9px;
    letter-spacing: 1.5px;
    text-transform: uppercase;
    color: var(--text-dim);
    white-space: nowrap;
    cursor: pointer;
    user-select: none;
    border-right: 1px solid var(--border);
    transition: color 0.15s, background 0.15s;
  }}
  th:hover {{ color: var(--accent); background: rgba(232,197,71,0.04); }}
  th.sorted-asc::after {{ content: ' ▲'; color: var(--accent); font-size: 8px; }}
  th.sorted-desc::after {{ content: ' ▼'; color: var(--accent); font-size: 8px; }}
  th:last-child {{ border-right: none; }}

  tbody tr {{
    border-bottom: 1px solid #181818;
    transition: background 0.1s;
  }}
  tbody tr:hover {{ background: rgba(255,255,255,0.03); }}
  tbody tr.group-boundary td {{
    border-top: 2px solid #2a2a2a;
  }}

  td {{
    padding: 7px 12px;
    white-space: nowrap;
    border-right: 1px solid #161616;
    color: var(--text);
    vertical-align: middle;
  }}
  td:last-child {{ border-right: none; }}
  
  .td-car {{
    color: var(--text);
    font-weight: 600;
    font-size: 11px;
    white-space: normal;
    max-width: 280px;
    min-width: 160px;
  }}
  .td-group {{
    color: var(--accent);
    font-weight: 600;
    font-size: 10px;
    letter-spacing: 0.5px;
  }}
  .td-years {{
    color: var(--text-mid);
    font-size: 10px;
    white-space: normal;
    max-width: 200px;
  }}
  .td-num {{ text-align: right; color: var(--text-mid); }}
  .td-wins {{ text-align: right; color: #e8c547; font-weight: 600; }}
  .td-overall {{ text-align: right; color: #c0392b; font-weight: 600; }}
  .td-champ {{ text-align: right; color: var(--text-dim); font-style: italic; min-width: 60px; }}
  .zero {{ color: #333 !important; }}

  /* GROUP HEADER ROWS */
  tr.group-header td {{
    background: var(--surface2);
    color: var(--accent);
    font-family: var(--display);
    font-size: 13px;
    letter-spacing: 2px;
    padding: 6px 12px 5px;
    border-top: 2px solid var(--border);
    border-bottom: 1px solid var(--border);
  }}

  /* FOOTER */
  #footer {{
    position: fixed;
    bottom: 0; left: 0; right: 0;
    background: var(--surface);
    border-top: 1px solid var(--border);
    padding: 6px 24px;
    font-family: var(--mono);
    font-size: 10px;
    color: var(--text-dim);
    display: flex;
    justify-content: space-between;
    z-index: 100;
  }}
  #row-count {{ color: var(--accent); }}

  /* SCROLLBAR */
  ::-webkit-scrollbar {{ width: 6px; height: 6px; }}
  ::-webkit-scrollbar-track {{ background: var(--bg); }}
  ::-webkit-scrollbar-thumb {{ background: #2a2a2a; }}
  ::-webkit-scrollbar-thumb:hover {{ background: #444; }}

  .highlight {{ background: rgba(232,197,71,0.15); border-radius: 2px; }}
</style>
</head>
<body>

<div id="header">
  <div id="header-top">
    <h1>WRC CAR STATISTICS</h1>
    <div id="subtitle">1973 MONACO &mdash; 2025 SAUDI ARABIA &nbsp;|&nbsp; SOURCE: JUWRA.COM</div>
  </div>
  <div id="controls">
    <div class="ctrl-group">
      <input type="text" id="search" placeholder="Search car model..." oninput="applyFilters()">
    </div>
    <div class="ctrl-group">
      <span class="ctrl-label">Group</span>
      <select id="filter-group" onchange="applyFilters()">
        <option value="">All Groups</option>
      </select>
    </div>
    <div class="ctrl-group">
      <span class="ctrl-label">Era</span>
      <select id="filter-era" onchange="applyFilters()">
        <option value="">All Eras</option>
        <option value="1973,1981">Pre-Regulation (1973–1981)</option>
        <option value="1982,1986">Group B Era (1982–1986)</option>
        <option value="1987,2001">Group A Era (1987–2001)</option>
        <option value="2002,2011">PWRC/S2000 Era (2002–2011)</option>
        <option value="2012,2021">WRC2/WRC3 Era (2012–2021)</option>
        <option value="2022,2025">Rally1 Era (2022–2025)</option>
      </select>
    </div>
    <div class="ctrl-group">
      <span class="ctrl-label">Wins</span>
      <select id="filter-wins" onchange="applyFilters()">
        <option value="0">Any</option>
        <option value="1">Overall Winners Only</option>
      </select>
    </div>
    <button id="reset-btn" onclick="resetFilters()">✕ Reset</button>
    <div id="stats-bar" style="margin-left:auto">
      Showing <span id="row-count-header">—</span> entries &nbsp;|&nbsp; <span id="total-entered-header">—</span> total starts
    </div>
  </div>
</div>

<div id="table-wrap">
<table id="main-table">
  <thead>
    <tr>
      <th onclick="sortBy('car')">Car</th>
      <th onclick="sortBy('group')">Group</th>
      <th onclick="sortBy('years_active')">Years Active</th>
      <th onclick="sortBy('num_years')"># Yrs</th>
      <th onclick="sortBy('entered')">Entered</th>
      <th onclick="sortBy('finished')">Finished</th>
      <th onclick="sortBy('dnf')">DNF</th>
      <th onclick="sortBy('group_wins')">Grp Wins</th>
      <th onclick="sortBy('overall_wins')">Overall Wins</th>
      <th>Driver's Champ</th>
      <th>Mfr Champ</th>
    </tr>
  </thead>
  <tbody id="tbody"></tbody>
</table>
</div>

<div id="footer">
  <span>WRC Historical Data &mdash; Juwra.com &mdash; 1973–2025</span>
  <span>Showing <span id="row-count">—</span> rows &nbsp;|&nbsp; Click headers to sort</span>
</div>

<script>
const RAW_DATA = {data_json};

// Populate group filter
const groups = [...new Set(RAW_DATA.map(r => r.group))];
const groupOrder = {json.dumps(GROUP_ORDER)};
groups.sort((a,b) => {{
  const ai = groupOrder.indexOf(a), bi = groupOrder.indexOf(b);
  return (ai === -1 ? 999 : ai) - (bi === -1 ? 999 : bi);
}});
const gsel = document.getElementById('filter-group');
groups.forEach(g => {{
  const o = document.createElement('option');
  o.value = g; o.textContent = g;
  gsel.appendChild(o);
}});

let currentData = [...RAW_DATA];
let sortCol = null;
let sortDir = 1;

function applyFilters() {{
  const search = document.getElementById('search').value.trim().toLowerCase();
  const group = document.getElementById('filter-group').value;
  const era = document.getElementById('filter-era').value;
  const winsOnly = document.getElementById('filter-wins').value === '1';
  
  let eraStart = 0, eraEnd = 9999;
  if (era) {{ [eraStart, eraEnd] = era.split(',').map(Number); }}

  currentData = RAW_DATA.filter(r => {{
    if (search && !r.car.toLowerCase().includes(search)) return false;
    if (group && r.group !== group) return false;
    if (era && (r.year_end < eraStart || r.year_start > eraEnd)) return false;
    if (winsOnly && r.overall_wins === 0) return false;
    return true;
  }});

  if (sortCol) applySort(false);
  render();
}}

function sortBy(col) {{
  const ths = document.querySelectorAll('th');
  ths.forEach(th => th.classList.remove('sorted-asc','sorted-desc'));
  
  if (sortCol === col) {{ sortDir *= -1; }}
  else {{ sortCol = col; sortDir = 1; }}
  
  applySort(true);
  render();
}}

function applySort(updateHeader) {{
  currentData.sort((a, b) => {{
    let av = a[sortCol], bv = b[sortCol];
    if (typeof av === 'string') av = av.toLowerCase();
    if (typeof bv === 'string') bv = bv.toLowerCase();
    if (av < bv) return -sortDir;
    if (av > bv) return sortDir;
    return 0;
  }});
  if (updateHeader) {{
    const colMap = {{'car':0,'group':1,'years_active':2,'num_years':3,'entered':4,'finished':5,'dnf':6,'group_wins':7,'overall_wins':8}};
    const idx = colMap[sortCol];
    if (idx !== undefined) {{
      const th = document.querySelectorAll('th')[idx];
      th.classList.add(sortDir === 1 ? 'sorted-asc' : 'sorted-desc');
    }}
  }}
}}

function resetFilters() {{
  document.getElementById('search').value = '';
  document.getElementById('filter-group').value = '';
  document.getElementById('filter-era').value = '';
  document.getElementById('filter-wins').value = '0';
  sortCol = null; sortDir = 1;
  document.querySelectorAll('th').forEach(th => th.classList.remove('sorted-asc','sorted-desc'));
  currentData = [...RAW_DATA];
  render();
}}

function z(val) {{
  return val === 0 ? '<span class="zero">—</span>' : val;
}}

function render() {{
  const tbody = document.getElementById('tbody');
  const search = document.getElementById('search').value.trim().toLowerCase();
  const showGroupHeaders = !sortCol && !search && !document.getElementById('filter-group').value;
  
  let html = '';
  let lastGroup = null;
  let totalEntered = 0;
  
  currentData.forEach(r => {{
    totalEntered += r.entered;
    if (showGroupHeaders && r.group !== lastGroup) {{
      html += `<tr class="group-header"><td colspan="11">${{r.group}}</td></tr>`;
      lastGroup = r.group;
    }}
    
    let carDisplay = r.car;
    if (search) {{
      const idx = carDisplay.toLowerCase().indexOf(search);
      if (idx !== -1) {{
        carDisplay = carDisplay.substring(0, idx) +
          '<span class="highlight">' + carDisplay.substring(idx, idx + search.length) + '</span>' +
          carDisplay.substring(idx + search.length);
      }}
    }}
    
    html += `<tr>
      <td class="td-car">${{carDisplay}}</td>
      <td class="td-group">${{r.group}}</td>
      <td class="td-years">${{r.years_active}}</td>
      <td class="td-num">${{r.num_years}}</td>
      <td class="td-num">${{r.entered}}</td>
      <td class="td-num">${{z(r.finished)}}</td>
      <td class="td-num">${{z(r.dnf)}}</td>
      <td class="td-wins">${{z(r.group_wins)}}</td>
      <td class="td-overall">${{z(r.overall_wins)}}</td>
      <td class="td-champ">${{r.drivers_champ}}</td>
      <td class="td-champ">${{r.mfr_champ}}</td>
    </tr>`;
  }});
  
  tbody.innerHTML = html;
  const count = currentData.length;
  document.getElementById('row-count').textContent = count.toLocaleString();
  document.getElementById('row-count-header').textContent = count.toLocaleString();
  document.getElementById('total-entered-header').textContent = totalEntered.toLocaleString();
}}

// Initial render
render();
</script>
</body>
</html>'''

with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
    f.write(HTML)

print(f"Written to {OUTPUT_FILE}")
import os
size_kb = os.path.getsize(OUTPUT_FILE) / 1024
print(f"File size: {size_kb:.0f} KB ({size_kb/1024:.1f} MB)")
