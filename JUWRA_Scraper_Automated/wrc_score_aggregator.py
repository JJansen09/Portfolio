import json
import math
from collections import defaultdict

INPUT_FILE = "wrc_raw.jsonl"
OUTPUT_FILE = "wrc_scored.html"

# ── ERA DEFINITIONS ─────────────────────────────────────────────────────────
ERA_MULTIPLIERS = {
    "pioneer":   (1973, 1981, 1.10),  # G1-G4, pre-regulation
    "group_b":   (1982, 1986, 1.50),  # Peak factory war
    "group_a":   (1987, 2001, 1.30),  # Factory WRC golden era
    "s2000":     (2002, 2013, 1.00),  # Fragmented/support classes
    "wrc2":      (2014, 2021, 0.85),  # Support category normalised
    "rally1":    (2022, 2025, 1.00),  # Hybrid spec, reserve judgment
}

def get_era_multiplier(year):
    for name, (start, end, mult) in ERA_MULTIPLIERS.items():
        if start <= year <= end:
            return mult
    return 1.0

def weighted_era_multiplier(years):
    """Average era multipliers weighted by number of years in each era."""
    if not years:
        return 1.0
    total = sum(get_era_multiplier(y) for y in years)
    return total / len(years)

# ── CLASS COMPETITIVENESS WEIGHTS ────────────────────────────────────────────
# How prestigious is a CLASS WIN in this group?
CLASS_WEIGHT = {
    # Top-tier factory classes
    "Rally1": 0.90, "RC1": 0.85, "B": 0.85,
    "A8": 0.80, "A": 0.75, "G4": 0.70,
    # Strong privateer / support factory
    "A7": 0.65, "RC2": 0.60, "A9": 0.55, "B13": 0.55, "B12": 0.50,
    "G3": 0.50, "G2": 0.45, "G1": 0.40,
    "A6": 0.55, "B11": 0.45, "B10": 0.40, "B9": 0.40,
    # Mid-tier
    "N4": 0.45, "A5": 0.40, "RC3": 0.40, "Rally2": 0.40,
    "N3": 0.35, "A4": 0.35, "RC4": 0.30, "Rally3": 0.30,
    # Lower classes
    "N2": 0.25, "N1": 0.22, "N": 0.20,
    "R3": 0.20, "R2": 0.18,
    "RC5": 0.20, "Rally4": 0.20, "Rally5": 0.15,
    "A3": 0.18, "A2": 0.15, "A1": 0.12, "A0": 0.10, "A10": 0.12,
    # Misc / early
    "Dsl": 0.30, '"S"': 0.35,
    "A*": 0.35, "B*": 0.30, "C*": 0.25, "D*": 0.20, "E*": 0.15,
    "ASN": 0.25, "RGT": 0.35,
}
DEFAULT_CLASS_WEIGHT = 0.30

# ── YEAR FORMATTING ──────────────────────────────────────────────────────────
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

# ── GROUP ORDER ──────────────────────────────────────────────────────────────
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

# ── LOAD & AGGREGATE ─────────────────────────────────────────────────────────
print("Loading data...")
records = []
with open(INPUT_FILE, "r") as f:
    for line in f:
        line = line.strip()
        if line:
            records.append(json.loads(line))
print(f"Loaded {len(records)} records")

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

print(f"Aggregated {len(stats)} car/group combinations")

# ── SCORE CALCULATION ─────────────────────────────────────────────────────────
def calc_score(car, group, s):
    years = sorted(s["years"])
    entered = s["entered"]
    finished = s["finished"]
    overall_wins = s["overall_wins"]
    group_wins = s["group_wins"]

    if entered == 0:
        return 0.0, 0.0, 0.0, 0.0

    era_mult = weighted_era_multiplier(years)
    class_w = CLASS_WEIGHT.get(group, DEFAULT_CLASS_WEIGHT)

    # ── RESULTS SCORE ────────────────────────────────────────────────────────
    # Overall wins: full value, scaled by era
    overall_score = overall_wins * 10.0

    # Class wins: scaled by class competitiveness weight
    # Subtract overall wins to avoid double-counting
    pure_class_wins = max(0, group_wins - overall_wins)
    class_score = pure_class_wins * 10.0 * class_w

    # Finish rate bonus: reward consistent high finishes, volume-weighted
    finish_rate = finished / entered
    # log scale so 200-entry cars aren't infinitely rewarded
    volume_factor = math.log10(entered + 1)
    finish_bonus = finish_rate * volume_factor * 3.0

    results_raw = (overall_score + class_score + finish_bonus) * era_mult

    # ── RELIABILITY SUB-SCORE ────────────────────────────────────────────────
    # Independent of wins — purely about finishing
    # Penalise low entry counts (3 entries, 3 finishes = not impressive)
    # sigmoid-ish scaling: needs at least ~10 entries to score well
    entry_confidence = min(1.0, math.log(entered + 1) / math.log(20))
    reliability_raw = finish_rate * entry_confidence * 15.0

    return results_raw, reliability_raw, era_mult, class_w

# First pass — compute raw scores
raw_rows = []
for (car, group), s in stats.items():
    results_raw, reliability_raw, era_mult, class_w = calc_score(car, group, s)
    years = sorted(s["years"])
    raw_rows.append({
        "car": car,
        "group": group,
        "years_active": format_years(years),
        "year_start": years[0] if years else 9999,
        "year_end": years[-1] if years else 0,
        "num_years": len(years),
        "entered": s["entered"],
        "finished": s["finished"],
        "dnf": s["dnf"],
        "group_wins": s["group_wins"],
        "overall_wins": s["overall_wins"],
        "group_rank": GROUP_RANK.get(group, 999),
        "era_mult": round(era_mult, 3),
        "class_weight": round(class_w, 3),
        "results_raw": results_raw,
        "reliability_raw": reliability_raw,
        "drivers_champ": "",
        "mfr_champ": "",
    })

# ── NORMALISE TO 0-100 ────────────────────────────────────────────────────────
# Results: 0-80 points
# Reliability: 0-20 points
max_results = max(r["results_raw"] for r in raw_rows) or 1
max_reliability = max(r["reliability_raw"] for r in raw_rows) or 1

def letter_grade(score):
    if score >= 90: return "S"
    if score >= 80: return "A+"
    if score >= 70: return "A"
    if score >= 60: return "A-"
    if score >= 50: return "B+"
    if score >= 40: return "B"
    if score >= 30: return "B-"
    if score >= 20: return "C+"
    if score >= 12: return "C"
    if score >= 6:  return "D"
    return "F"

for r in raw_rows:
    results_norm = (r["results_raw"] / max_results) * 80
    reliability_norm = (r["reliability_raw"] / max_reliability) * 20
    total = round(results_norm + reliability_norm, 2)
    r["score_results"] = round(results_norm, 2)
    r["score_reliability"] = round(reliability_norm, 2)
    r["score"] = total
    r["grade"] = letter_grade(total)

# Default sort: score descending
raw_rows.sort(key=lambda r: -r["score"])
# Add rank
for i, r in enumerate(raw_rows):
    r["rank"] = i + 1

print(f"Scores calculated. Top 5:")
for r in raw_rows[:5]:
    print(f"  #{r['rank']} {r['car']} ({r['group']}) — {r['score']} [{r['grade']}]")

data_json = json.dumps(raw_rows, separators=(',', ':'))

# ── HTML ──────────────────────────────────────────────────────────────────────
HTML = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>WRC Dominance Index 1973–2025</title>
<link href="https://fonts.googleapis.com/css2?family=Bebas+Neue&family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@300;400;600&display=swap" rel="stylesheet">
<style>
  :root {{
    --bg: #0a0a0a;
    --surface: #111111;
    --surface2: #1a1a1a;
    --border: #2a2a2a;
    --accent: #e8c547;
    --red: #c0392b;
    --green: #27ae60;
    --text: #e8e8e8;
    --text-dim: #555;
    --text-mid: #888;
    --mono: 'IBM Plex Mono', monospace;
    --sans: 'IBM Plex Sans', sans-serif;
    --display: 'Bebas Neue', sans-serif;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: var(--bg); color: var(--text); font-family: var(--sans); font-size: 13px; min-height: 100vh; }}

  #header {{
    background: var(--surface);
    border-bottom: 2px solid var(--accent);
    padding: 18px 24px 14px;
    position: sticky; top: 0; z-index: 100;
    box-shadow: 0 4px 24px rgba(0,0,0,0.6);
  }}
  #header-top {{ display: flex; align-items: baseline; gap: 16px; margin-bottom: 12px; }}
  h1 {{ font-family: var(--display); font-size: 34px; letter-spacing: 2px; color: var(--accent); line-height: 1; }}
  #subtitle {{ font-family: var(--mono); font-size: 10px; color: var(--text-dim); letter-spacing: 1px; }}

  #controls {{ display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }}
  input[type=text], select {{
    background: var(--bg); border: 1px solid var(--border);
    color: var(--text); font-family: var(--mono); font-size: 11px;
    padding: 6px 10px; outline: none; transition: border-color 0.15s;
  }}
  input[type=text] {{ width: 200px; }}
  input[type=text]:focus, select:focus {{ border-color: var(--accent); }}
  input::placeholder {{ color: var(--text-dim); }}
  .ctrl-label {{ font-family: var(--mono); font-size: 10px; color: var(--text-dim); letter-spacing: 0.5px; text-transform: uppercase; }}
  .ctrl-group {{ display: flex; align-items: center; gap: 6px; }}
  #reset-btn {{
    background: transparent; border: 1px solid var(--border); color: var(--text-dim);
    font-family: var(--mono); font-size: 10px; padding: 6px 10px; cursor: pointer;
    letter-spacing: 1px; text-transform: uppercase; transition: all 0.15s;
  }}
  #reset-btn:hover {{ border-color: var(--red); color: var(--red); }}
  #stats-bar {{ font-family: var(--mono); font-size: 10px; color: var(--text-dim); margin-left: auto; }}
  #stats-bar span {{ color: var(--accent); }}

  /* FORMULA LEGEND */
  #legend {{
    background: var(--surface2);
    border-bottom: 1px solid var(--border);
    padding: 8px 24px;
    font-family: var(--mono);
    font-size: 10px;
    color: var(--text-dim);
    display: flex;
    gap: 24px;
    flex-wrap: wrap;
    align-items: center;
  }}
  #legend span {{ color: var(--text-mid); }}
  #legend strong {{ color: var(--accent); }}
  #legend-toggle {{
    cursor: pointer; color: var(--text-dim); border: none; background: none;
    font-family: var(--mono); font-size: 10px; letter-spacing: 1px;
    text-transform: uppercase; padding: 0; transition: color 0.15s;
  }}
  #legend-toggle:hover {{ color: var(--accent); }}

  #table-wrap {{ overflow-x: auto; padding-bottom: 48px; }}
  table {{ width: 100%; border-collapse: collapse; font-family: var(--mono); font-size: 11px; }}
  thead {{ position: sticky; top: 0; z-index: 50; }}
  thead tr {{ background: var(--surface2); border-bottom: 1px solid var(--border); }}
  th {{
    padding: 9px 10px; text-align: left; font-size: 9px; letter-spacing: 1.2px;
    text-transform: uppercase; color: var(--text-dim); white-space: nowrap;
    cursor: pointer; user-select: none; border-right: 1px solid var(--border);
    transition: color 0.15s, background 0.15s;
  }}
  th:hover {{ color: var(--accent); background: rgba(232,197,71,0.04); }}
  th.sorted-asc::after {{ content: ' ▲'; color: var(--accent); font-size: 8px; }}
  th.sorted-desc::after {{ content: ' ▼'; color: var(--accent); font-size: 8px; }}
  th:last-child {{ border-right: none; }}

  tbody tr {{ border-bottom: 1px solid #161616; transition: background 0.1s; }}
  tbody tr:hover {{ background: rgba(255,255,255,0.03); }}
  td {{
    padding: 6px 10px; white-space: nowrap; border-right: 1px solid #141414;
    color: var(--text); vertical-align: middle;
  }}
  td:last-child {{ border-right: none; }}

  .td-rank {{ color: var(--text-dim); font-size: 10px; text-align: right; width: 40px; }}
  .td-car {{ font-weight: 600; font-size: 11px; white-space: normal; max-width: 260px; min-width: 140px; }}
  .td-group {{ color: var(--accent); font-weight: 600; font-size: 10px; }}
  .td-years {{ color: var(--text-mid); font-size: 10px; white-space: normal; max-width: 180px; }}
  .td-num {{ text-align: right; color: var(--text-mid); }}
  .td-wins {{ text-align: right; color: var(--accent); font-weight: 600; }}
  .td-overall {{ text-align: right; color: var(--red); font-weight: 600; }}
  .td-champ {{ text-align: right; color: var(--text-dim); font-style: italic; min-width: 52px; }}
  .zero {{ color: #2a2a2a !important; }}

  /* SCORE BAR */
  .td-score {{ text-align: right; min-width: 110px; }}
  .score-wrap {{ display: flex; align-items: center; gap: 7px; justify-content: flex-end; }}
  .score-bar-bg {{ width: 60px; height: 4px; background: #1e1e1e; border-radius: 2px; overflow: hidden; }}
  .score-bar-fill {{ height: 100%; border-radius: 2px; transition: width 0.3s; }}
  .score-val {{ font-weight: 600; font-size: 11px; color: var(--text); min-width: 36px; text-align: right; }}

  /* GRADE BADGE */
  .td-grade {{ text-align: center; min-width: 44px; }}
  .grade-badge {{
    display: inline-block; padding: 2px 6px; border-radius: 2px;
    font-weight: 600; font-size: 11px; letter-spacing: 0.5px;
    font-family: var(--mono);
  }}
  .grade-S  {{ background: #7d3cff22; color: #b57bee; border: 1px solid #7d3cff44; }}
  .grade-Ap {{ background: #e8c54722; color: var(--accent); border: 1px solid #e8c54744; }}
  .grade-A  {{ background: #e8c54714; color: #d4b340; border: 1px solid #e8c54730; }}
  .grade-Am {{ background: #27ae6022; color: #2ecc71; border: 1px solid #27ae6044; }}
  .grade-Bp {{ background: #2980b922; color: #5dade2; border: 1px solid #2980b944; }}
  .grade-B  {{ background: #2980b914; color: #4a90c4; border: 1px solid #2980b930; }}
  .grade-Bm {{ background: #34495e22; color: #7f8c8d; border: 1px solid #34495e44; }}
  .grade-C  {{ background: #1a1a1a; color: #555; border: 1px solid #2a2a2a; }}
  .grade-D  {{ background: #1a1a1a; color: #444; border: 1px solid #222; }}
  .grade-F  {{ background: #c0392b11; color: #7a2020; border: 1px solid #c0392b22; }}

  /* RELIABILITY BAR */
  .td-reliability {{ min-width: 90px; }}
  .rel-wrap {{ display: flex; align-items: center; gap: 5px; }}
  .rel-bar-bg {{ width: 50px; height: 3px; background: #1e1e1e; border-radius: 2px; overflow: hidden; }}
  .rel-bar-fill {{ height: 100%; border-radius: 2px; }}
  .rel-val {{ font-size: 10px; color: var(--text-mid); min-width: 30px; text-align: right; }}

  tr.group-header td {{
    background: var(--surface2);
    color: var(--accent);
    font-family: var(--display);
    font-size: 13px;
    letter-spacing: 2px;
    padding: 5px 10px 4px;
    border-top: 2px solid var(--border);
    border-bottom: 1px solid var(--border);
  }}

  #footer {{
    position: fixed; bottom: 0; left: 0; right: 0;
    background: var(--surface); border-top: 1px solid var(--border);
    padding: 6px 24px; font-family: var(--mono); font-size: 10px;
    color: var(--text-dim); display: flex; justify-content: space-between; z-index: 100;
  }}

  ::-webkit-scrollbar {{ width: 6px; height: 6px; }}
  ::-webkit-scrollbar-track {{ background: var(--bg); }}
  ::-webkit-scrollbar-thumb {{ background: #2a2a2a; }}
  .highlight {{ background: rgba(232,197,71,0.15); border-radius: 2px; }}
</style>
</head>
<body>

<div id="header">
  <div id="header-top">
    <h1>WRC DOMINANCE INDEX</h1>
    <div id="subtitle">1973–2025 &nbsp;|&nbsp; ERA-ADJUSTED SCORING &nbsp;|&nbsp; SOURCE: JUWRA.COM</div>
  </div>
  <div id="controls">
    <div class="ctrl-group">
      <input type="text" id="search" placeholder="Search car..." oninput="applyFilters()">
    </div>
    <div class="ctrl-group">
      <span class="ctrl-label">Group</span>
      <select id="filter-group" onchange="applyFilters()"><option value="">All</option></select>
    </div>
    <div class="ctrl-group">
      <span class="ctrl-label">Era</span>
      <select id="filter-era" onchange="applyFilters()">
        <option value="">All Eras</option>
        <option value="1973,1981">Pioneer (1973–81)</option>
        <option value="1982,1986">Group B (1982–86)</option>
        <option value="1987,2001">Group A (1987–2001)</option>
        <option value="2002,2013">S2000/PWRC (2002–13)</option>
        <option value="2014,2021">WRC2 Era (2014–21)</option>
        <option value="2022,2025">Rally1 (2022–25)</option>
      </select>
    </div>
    <div class="ctrl-group">
      <span class="ctrl-label">Grade</span>
      <select id="filter-grade" onchange="applyFilters()">
        <option value="">All Grades</option>
        <option value="S">S only</option>
        <option value="A">A tier (S/A+/A/A-)</option>
        <option value="B">B tier (B+/B/B-)</option>
        <option value="C">C and below</option>
      </select>
    </div>
    <button id="reset-btn" onclick="resetFilters()">✕ Reset</button>
    <div id="stats-bar">Showing <span id="row-count-hdr">—</span> cars</div>
  </div>
</div>

<div id="legend">
  <button id="legend-toggle" onclick="toggleLegend()">▶ Formula</button>
  <div id="legend-body" style="display:none; display:flex; gap:20px; flex-wrap:wrap;">
    <span><strong>Score (0–100)</strong> = Results (80pts) + Reliability (20pts)</span>
    <span><strong>Results</strong> = (Overall Wins×10 + Class Wins×10×ClassWeight + FinishRate×log(entries)×3) × EraMultiplier</span>
    <span><strong>Reliability</strong> = FinishRate × min(1, log(entries)/log(20)) × 15</span>
    <span><strong>Era Mult:</strong> Pioneer 1.1× · Group B 1.5× · Group A 1.3× · S2000 1.0× · WRC2 0.85× · Rally1 1.0×</span>
    <span><strong>Grades:</strong> S≥90 · A+≥80 · A≥70 · A-≥60 · B+≥50 · B≥40 · B-≥30 · C+≥20 · C≥12 · D≥6 · F&lt;6</span>
  </div>
</div>

<div id="table-wrap">
<table id="main-table">
  <thead>
    <tr>
      <th onclick="sortBy('rank')">#</th>
      <th onclick="sortBy('car')">Car</th>
      <th onclick="sortBy('group')">Group</th>
      <th onclick="sortBy('years_active')">Years Active</th>
      <th onclick="sortBy('entered')">Ent</th>
      <th onclick="sortBy('finished')">Fin</th>
      <th onclick="sortBy('dnf')">DNF</th>
      <th onclick="sortBy('group_wins')">Grp W</th>
      <th onclick="sortBy('overall_wins')">OA W</th>
      <th onclick="sortBy('era_mult')">Era ×</th>
      <th onclick="sortBy('score_reliability')">Reliability</th>
      <th onclick="sortBy('score')">Score</th>
      <th onclick="sortBy('grade')">Grade</th>
      <th>Driver Champ</th>
      <th>Mfr Champ</th>
    </tr>
  </thead>
  <tbody id="tbody"></tbody>
</table>
</div>

<div id="footer">
  <span>WRC Dominance Index — Era-adjusted scoring — Juwra.com 1973–2025</span>
  <span><span id="row-count">—</span> cars shown &nbsp;|&nbsp; Click headers to sort</span>
</div>

<script>
const RAW_DATA = {data_json};

const GROUP_ORDER = {json.dumps(GROUP_ORDER)};

// Populate group filter
const groups = [...new Set(RAW_DATA.map(r => r.group))];
groups.sort((a,b) => {{
  const ai = GROUP_ORDER.indexOf(a), bi = GROUP_ORDER.indexOf(b);
  return (ai===-1?999:ai)-(bi===-1?999:bi);
}});
const gsel = document.getElementById('filter-group');
groups.forEach(g => {{
  const o = document.createElement('option');
  o.value=g; o.textContent=g; gsel.appendChild(o);
}});

let currentData = [...RAW_DATA];
let sortCol = 'rank';
let sortDir = 1;

function applyFilters() {{
  const search = document.getElementById('search').value.trim().toLowerCase();
  const group  = document.getElementById('filter-group').value;
  const era    = document.getElementById('filter-era').value;
  const grade  = document.getElementById('filter-grade').value;

  let eraStart=0, eraEnd=9999;
  if (era) {{ [eraStart,eraEnd]=era.split(',').map(Number); }}

  const GRADE_TIERS = {{
    'S': ['S'],
    'A': ['S','A+','A','A-'],
    'B': ['B+','B','B-'],
    'C': ['C+','C','D','F'],
  }};

  currentData = RAW_DATA.filter(r => {{
    if (search && !r.car.toLowerCase().includes(search)) return false;
    if (group && r.group !== group) return false;
    if (era && (r.year_end < eraStart || r.year_start > eraEnd)) return false;
    if (grade && !(GRADE_TIERS[grade]||[]).includes(r.grade)) return false;
    return true;
  }});

  applySort(false);
  render();
}}

function sortBy(col) {{
  document.querySelectorAll('th').forEach(t=>t.classList.remove('sorted-asc','sorted-desc'));
  if (sortCol===col) sortDir*=-1; else {{ sortCol=col; sortDir=1; }}
  applySort(true); render();
}}

function applySort(updateHeader) {{
  currentData.sort((a,b)=>{{
    let av=a[sortCol], bv=b[sortCol];
    if (typeof av==='string') av=av.toLowerCase();
    if (typeof bv==='string') bv=bv.toLowerCase();
    if (av<bv) return -sortDir;
    if (av>bv) return sortDir;
    return 0;
  }});
  if (updateHeader) {{
    const cols = ['rank','car','group','years_active','entered','finished','dnf','group_wins','overall_wins','era_mult','score_reliability','score','grade'];
    const idx = cols.indexOf(sortCol);
    if (idx!==-1) {{
      const th = document.querySelectorAll('th')[idx];
      th.classList.add(sortDir===1?'sorted-asc':'sorted-desc');
    }}
  }}
}}

function gradeClass(g) {{
  return {{'S':'grade-S','A+':'grade-Ap','A':'grade-A','A-':'grade-Am',
           'B+':'grade-Bp','B':'grade-B','B-':'grade-Bm',
           'C+':'grade-C','C':'grade-C','D':'grade-D','F':'grade-F'}}[g]||'grade-F';
}}

function scoreColor(score) {{
  if (score>=80) return '#b57bee';
  if (score>=60) return '#e8c547';
  if (score>=40) return '#5dade2';
  if (score>=20) return '#7f8c8d';
  return '#3a3a3a';
}}

function relColor(score) {{
  if (score>=15) return '#27ae60';
  if (score>=10) return '#f39c12';
  if (score>=5)  return '#e67e22';
  return '#c0392b';
}}

function z(val) {{
  return val===0?'<span class="zero">—</span>':val;
}}

function toggleLegend() {{
  const b = document.getElementById('legend-body');
  const btn = document.getElementById('legend-toggle');
  if (b.style.display==='none') {{ b.style.display='flex'; btn.textContent='▼ Formula'; }}
  else {{ b.style.display='none'; btn.textContent='▶ Formula'; }}
}}

function render() {{
  const tbody = document.getElementById('tbody');
  const search = document.getElementById('search').value.trim().toLowerCase();
  const isDefaultSort = sortCol==='rank' && !search && !document.getElementById('filter-group').value;

  let html='', lastGroup=null;

  currentData.forEach(r => {{
    if (isDefaultSort && r.group!==lastGroup) {{
      html+=`<tr class="group-header"><td colspan="15">${{r.group}}</td></tr>`;
      lastGroup=r.group;
    }}

    let carDisplay=r.car;
    if (search) {{
      const idx=carDisplay.toLowerCase().indexOf(search);
      if(idx!==-1) carDisplay=carDisplay.substring(0,idx)+
        '<span class="highlight">'+carDisplay.substring(idx,idx+search.length)+'</span>'+
        carDisplay.substring(idx+search.length);
    }}

    const barPct = Math.round(r.score);
    const relPct = Math.round((r.score_reliability/20)*100);
    const sColor = scoreColor(r.score);
    const rColor = relColor(r.score_reliability);

    html+=`<tr>
      <td class="td-rank">${{r.rank}}</td>
      <td class="td-car">${{carDisplay}}</td>
      <td class="td-group">${{r.group}}</td>
      <td class="td-years">${{r.years_active}}</td>
      <td class="td-num">${{r.entered}}</td>
      <td class="td-num">${{z(r.finished)}}</td>
      <td class="td-num">${{z(r.dnf)}}</td>
      <td class="td-wins">${{z(r.group_wins)}}</td>
      <td class="td-overall">${{z(r.overall_wins)}}</td>
      <td class="td-num" style="color:#666">${{r.era_mult.toFixed(2)}}×</td>
      <td class="td-reliability">
        <div class="rel-wrap">
          <div class="rel-bar-bg"><div class="rel-bar-fill" style="width:${{relPct}}%;background:${{rColor}}"></div></div>
          <span class="rel-val">${{r.score_reliability.toFixed(1)}}</span>
        </div>
      </td>
      <td class="td-score">
        <div class="score-wrap">
          <div class="score-bar-bg"><div class="score-bar-fill" style="width:${{barPct}}%;background:${{sColor}}"></div></div>
          <span class="score-val" style="color:${{sColor}}">${{r.score.toFixed(1)}}</span>
        </div>
      </td>
      <td class="td-grade"><span class="grade-badge ${{gradeClass(r.grade)}}">${{r.grade}}</span></td>
      <td class="td-champ">${{r.drivers_champ}}</td>
      <td class="td-champ">${{r.mfr_champ}}</td>
    </tr>`;
  }});

  tbody.innerHTML=html;
  const count=currentData.length;
  document.getElementById('row-count').textContent=count.toLocaleString();
  document.getElementById('row-count-hdr').textContent=count.toLocaleString();
}}

// Default sort by score desc
sortBy('score');
</script>
</body>
</html>'''

with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
    f.write(HTML)

import os
size_kb = os.path.getsize(OUTPUT_FILE) / 1024
print(f"\nWritten: {OUTPUT_FILE} ({size_kb:.0f} KB / {size_kb/1024:.1f} MB)")
