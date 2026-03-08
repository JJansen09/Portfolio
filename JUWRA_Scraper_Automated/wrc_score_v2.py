import json
import math
from collections import defaultdict

INPUT_FILE  = "wrc_raw.jsonl"
OUTPUT_FILE = "wrc_scored_v2.html"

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

def format_years(years):
    years = sorted(set(years))
    if not years: return ""
    ranges = []
    start = prev = years[0]
    for y in years[1:]:
        if y == prev + 1: prev = y
        else:
            ranges.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = y
    ranges.append(f"{start}-{prev}" if start != prev else str(start))
    return ", ".join(ranges)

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

# ── LOAD ─────────────────────────────────────────────────────────────────────
print("Loading...")
records = []
with open(INPUT_FILE) as f:
    for line in f:
        line = line.strip()
        if line: records.append(json.loads(line))
print(f"{len(records)} records loaded")

# ── AGGREGATE PER (car, group) ────────────────────────────────────────────────
stats = defaultdict(lambda: {
    "years": set(), "entered": 0, "finished": 0,
    "dnf": 0, "group_wins": 0, "overall_wins": 0,
})
for r in records:
    grp = r.get("group", "??")
    if not grp or grp == "??": continue
    key = (r.get("car", "Unknown"), grp)
    s = stats[key]
    s["years"].add(r["season"])
    s["entered"] += 1
    if r.get("status") == "finished":
        s["finished"] += 1
    else:
        s["dnf"] += 1
    if r.get("group_win"):  s["group_wins"] += 1
    if r.get("position") == 1: s["overall_wins"] += 1

print(f"{len(stats)} car/group combinations")

# ── GROUP-LEVEL STATS ─────────────────────────────────────────────────────────
# For each group: total entries, unique models, entries per year
# Market share = car entries / total group entries DURING car's active years
# (so a 1987 Delta isn't diluted by 1995 privateers who entered after its peak)

# Build: group -> year -> total entries that year
# Also: group -> year -> total rallies run that year (unique rally names)
group_year_entries = defaultdict(lambda: defaultdict(int))
group_year_models  = defaultdict(lambda: defaultdict(set))
group_year_rallies = defaultdict(lambda: defaultdict(set))  # for participation rate

for r in records:
    grp = r.get("group", "??")
    if not grp or grp == "??": continue
    yr = r["season"]
    group_year_entries[grp][yr] += 1
    group_year_models[grp][yr].add(r.get("car", "Unknown"))
    group_year_rallies[grp][yr].add(r.get("rally", "unknown"))

# Total unique models per group (for field depth)
group_unique_models = {
    grp: len(set().union(*[models for models in group_year_models[grp].values()]))
    for grp in group_year_entries
}

# Peak concurrent models in any single year per group (for effective market share)
group_peak_concurrent = {
    grp: max(len(models) for models in group_year_models[grp].values())
    for grp in group_year_models
}
# ── SCORE EACH CAR ───────────────────────────────────────────────────────────
rows = []
for (car, group), s in stats.items():
    years      = sorted(s["years"])
    entered    = s["entered"]
    finished   = s["finished"]
    oa_wins    = s["overall_wins"]

    if entered == 0: continue

    # ── MARKET SHARE ──────────────────────────────────────────────────────
    # Weighted by how many options existed each year — dominating a crowded
    # field scores more than being the only car in a ghost group.
    # Per year: share × log(models_that_year) / log(peak_models_in_group)
    # Average across active years for final score.
    peak_concurrent = group_peak_concurrent.get(group, 1)
    log_peak = math.log(peak_concurrent + 1)

    yearly_eff_share = []
    for y in years:
        yr_entries = group_year_entries[group].get(y, 0)
        yr_models  = len(group_year_models[group].get(y, set()))
        # car's entries this year (approximate from total ratio)
        # we don't have per-year per-car entries so use avg across active years
        yr_share = (entered / len(years)) / yr_entries if yr_entries > 0 else 0
        competition_weight = math.log(yr_models + 1) / log_peak if log_peak > 0 else 0
        yearly_eff_share.append(yr_share * competition_weight)

    market_share = sum(yearly_eff_share) / len(yearly_eff_share) if yearly_eff_share else 0
    raw_market_share_pct = entered / sum(
        group_year_entries[group].get(y, 0) for y in years
        if group_year_entries[group].get(y, 0) > 0
    ) * 100 if years else 0  # for display only

    # ── WIN % ─────────────────────────────────────────────────────────────
    # Overall wins / entries — how often do you win when you show up
    win_pct = oa_wins / entered

    # ── RELIABILITY ───────────────────────────────────────────────────────
    finish_rate = finished / entered
    # Volume confidence: needs ~20 entries to score full reliability
    # log scale so huge entry counts don't dominate
    vol_conf = min(1.0, math.log(entered + 1) / math.log(21))
    reliability = finish_rate * vol_conf

    # ── FIELD DEPTH MULTIPLIER ────────────────────────────────────────────
    # Dominating a 30-model class > dominating a 4-model class
    # log so it doesn't go crazy on huge groups
    unique_models = group_unique_models.get(group, 1)
    depth_mult = math.log(unique_models + 1) / math.log(2)  # log2 scale, min ~1

    # ── PARTICIPATION RATE ────────────────────────────────────────────────
    # How often did this car actually show up vs. how often it "should have"?
    # Expected entries = avg rallies per year (in group, concurrent years) × years active
    concurrent_rallies_per_year = [
        len(group_year_rallies[group].get(y, set())) for y in years
    ]
    avg_rallies = sum(concurrent_rallies_per_year) / len(concurrent_rallies_per_year) if concurrent_rallies_per_year else 1
    expected_entries = avg_rallies * len(years)
    participation_rate = min(1.0, entered / expected_entries) if expected_entries > 0 else 0.0

    # ── RAW SCORE (weights: 40 / 35 / 25) ────────────────────────────────
    raw = (
        (market_share  * 40.0) +
        (win_pct       * 35.0) +
        (reliability   * 25.0)
    ) * depth_mult * participation_rate

    rows.append({
        "car":           car,
        "group":         group,
        "group_rank":    GROUP_RANK.get(group, 999),
        "years_active":  format_years(years),
        "year_start":    years[0],
        "year_end":      years[-1],
        "num_years":     len(years),
        "entered":       entered,
        "finished":      finished,
        "dnf":           s["dnf"],
        "group_wins":    s["group_wins"],
        "overall_wins":  oa_wins,
        "market_share":  round(raw_market_share_pct, 2),   # as % (display only)
        "win_pct":       round(win_pct * 100, 2),        # as %
        "finish_rate":   round(finish_rate * 100, 2),    # as %
        "unique_models": unique_models,
        "depth_mult":    round(depth_mult, 3),
        "participation_rate": round(participation_rate * 100, 2),  # as %
        "raw_score":     raw,
        "drivers_champ": "",
        "mfr_champ":     "",
        # score & grade filled after normalisation
        "score":         0.0,
        "grade":         "F",
        "group_rank_pos": 0,
    })

# ── NORMALISE WITHIN EACH GROUP ───────────────────────────────────────────────
# Best car per group = 100. All others scale linearly from that ceiling.
# Championship bonus added later (post-normalisation) as flat +pts.

by_group = defaultdict(list)
for r in rows:
    by_group[r["group"]].append(r)

for grp, grp_rows in by_group.items():
    max_raw = max(r["raw_score"] for r in grp_rows)
    if max_raw == 0: max_raw = 1
    grp_rows.sort(key=lambda r: -r["raw_score"])
    for i, r in enumerate(grp_rows):
        r["score"]          = round((r["raw_score"] / max_raw) * 100, 2)
        r["grade"]          = letter_grade(r["score"])
        r["group_rank_pos"] = i + 1

# ── CHAMPIONSHIP BONUS (formula stub — auto-applies once data filled in) ──────
# +3 pts per driver championship, +3 pts per mfr championship, capped at +15
# Scores recalculated when user fills in championship columns via JS
CHAMP_BONUS_PER = 3

# Final sort: group order, then score desc within group
rows.sort(key=lambda r: (r["group_rank"], -r["score"]))

# Debug top 3 per group
printed = defaultdict(int)
print("\nTop 3 per group (sample):")
for r in rows:
    if printed[r["group"]] < 3:
        print(f"  [{r['group']}] #{r['group_rank_pos']} {r['car']} — {r['score']} {r['grade']} | mkt:{r['market_share']}% win:{r['win_pct']}% depth×{r['depth_mult']}")
        printed[r["group"]] += 1

data_json   = json.dumps(rows, separators=(',',':'))
go_json     = json.dumps(GROUP_ORDER)

# ─────────────────────────────────────────────────────────────────────────────
HTML = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>WRC Dominance Index v2 — By Group</title>
<link href="https://fonts.googleapis.com/css2?family=Bebas+Neue&family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@300;400;600&display=swap" rel="stylesheet">
<style>
:root {{
  --bg:#0a0a0a; --surface:#111; --surface2:#161616; --border:#242424;
  --accent:#e8c547; --red:#c0392b; --green:#27ae60; --blue:#2980b9;
  --text:#e2e2e2; --dim:#555; --mid:#888;
  --mono:'IBM Plex Mono',monospace; --sans:'IBM Plex Sans',sans-serif;
  --display:'Bebas Neue',sans-serif;
}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:var(--bg);color:var(--text);font-family:var(--sans);font-size:13px}}

/* HEADER */
#header{{background:var(--surface);border-bottom:2px solid var(--accent);
  padding:16px 22px 12px;position:sticky;top:0;z-index:200;
  box-shadow:0 4px 28px rgba(0,0,0,.7)}}
#header-top{{display:flex;align-items:baseline;gap:14px;margin-bottom:11px}}
h1{{font-family:var(--display);font-size:32px;letter-spacing:2px;color:var(--accent);line-height:1}}
#subtitle{{font-family:var(--mono);font-size:10px;color:var(--dim);letter-spacing:.8px}}
#controls{{display:flex;gap:9px;flex-wrap:wrap;align-items:center}}
input[type=text],select{{
  background:var(--bg);border:1px solid var(--border);color:var(--text);
  font-family:var(--mono);font-size:11px;padding:5px 9px;outline:none;
  transition:border-color .15s;cursor:pointer}}
input[type=text]{{width:190px;cursor:text}}
input:focus,select:focus{{border-color:var(--accent)}}
input::placeholder{{color:var(--dim)}}
.lbl{{font-family:var(--mono);font-size:10px;color:var(--dim);
  letter-spacing:.5px;text-transform:uppercase}}
.cg{{display:flex;align-items:center;gap:5px}}
#reset{{background:transparent;border:1px solid var(--border);color:var(--dim);
  font-family:var(--mono);font-size:10px;padding:5px 9px;cursor:pointer;
  letter-spacing:1px;text-transform:uppercase;transition:all .15s}}
#reset:hover{{border-color:var(--red);color:var(--red)}}
#hdr-stat{{font-family:var(--mono);font-size:10px;color:var(--dim);margin-left:auto}}
#hdr-stat span{{color:var(--accent)}}

/* FORMULA BAR */
#formula{{background:var(--surface2);border-bottom:1px solid var(--border);
  padding:7px 22px;font-family:var(--mono);font-size:10px;color:var(--dim);
  display:flex;gap:4px;align-items:center;flex-wrap:wrap}}
#formula strong{{color:var(--accent)}}
#formula em{{color:var(--mid)}}
#ftoggle{{cursor:pointer;color:var(--dim);border:none;background:none;
  font-family:var(--mono);font-size:10px;letter-spacing:1px;
  text-transform:uppercase;transition:color .15s;white-space:nowrap}}
#ftoggle:hover{{color:var(--accent)}}
#fbody{{display:none;gap:18px;flex-wrap:wrap}}

/* TABLE */
#wrap{{overflow-x:auto;padding-bottom:48px}}
table{{width:100%;border-collapse:collapse;font-family:var(--mono);font-size:11px}}
thead{{position:sticky;top:0;z-index:50}}
thead tr{{background:var(--surface2);border-bottom:1px solid var(--border)}}
th{{padding:8px 9px;text-align:left;font-size:9px;letter-spacing:1.2px;
  text-transform:uppercase;color:var(--dim);white-space:nowrap;
  cursor:pointer;user-select:none;border-right:1px solid var(--border);
  transition:color .15s,background .15s}}
th:hover{{color:var(--accent);background:rgba(232,197,71,.04)}}
th.asc::after{{content:' ▲';color:var(--accent);font-size:8px}}
th.desc::after{{content:' ▼';color:var(--accent);font-size:8px}}
th:last-child{{border-right:none}}
tbody tr{{border-bottom:1px solid #141414;transition:background .1s}}
tbody tr:hover{{background:rgba(255,255,255,.025)}}
td{{padding:6px 9px;white-space:nowrap;border-right:1px solid #131313;vertical-align:middle}}
td:last-child{{border-right:none}}

/* GROUP HEADER ROWS */
tr.gh td{{background:var(--surface2);color:var(--accent);
  font-family:var(--display);font-size:14px;letter-spacing:2.5px;
  padding:7px 9px 5px;border-top:2px solid var(--border);
  border-bottom:1px solid var(--border)}}

/* CELL TYPES */
.c-rank{{color:var(--dim);font-size:10px;text-align:right;width:36px}}
.c-car{{font-weight:600;font-size:11px;white-space:normal;max-width:260px;min-width:140px}}
.c-grp{{color:var(--accent);font-weight:600;font-size:10px}}
.c-yr{{color:var(--mid);font-size:10px;white-space:normal;max-width:170px}}
.c-n{{text-align:right;color:var(--mid)}}
.c-w{{text-align:right;color:var(--accent);font-weight:600}}
.c-oa{{text-align:right;color:var(--red);font-weight:600}}
.c-pct{{text-align:right;font-size:10px}}
.zero{{color:#272727!important}}
.c-champ{{text-align:right;color:var(--dim);font-style:italic;min-width:48px}}

/* SCORE */
.c-score{{min-width:108px}}
.sw{{display:flex;align-items:center;gap:6px;justify-content:flex-end}}
.sb{{width:56px;height:4px;background:#1c1c1c;border-radius:2px;overflow:hidden}}
.sf{{height:100%;border-radius:2px}}
.sv{{font-weight:600;font-size:11px;min-width:34px;text-align:right}}

/* RELIABILITY MINI */
.c-rel{{min-width:80px}}
.rw{{display:flex;align-items:center;gap:5px}}
.rb{{width:44px;height:3px;background:#1c1c1c;border-radius:2px;overflow:hidden}}
.rf{{height:100%;border-radius:2px}}
.rv{{font-size:10px;color:var(--mid);min-width:28px;text-align:right}}

/* GRADE */
.c-grd{{text-align:center;min-width:42px}}
.gb{{display:inline-block;padding:2px 5px;border-radius:2px;
  font-weight:600;font-size:11px;letter-spacing:.5px;font-family:var(--mono)}}
.gSp{{background:linear-gradient(135deg,#e8c54733,#7d3cff33);color:#fff;border:1px solid #e8c547;box-shadow:0 0 6px #e8c54755;font-style:italic}}
.gS {{background:#7d3cff22;color:#b57bee;border:1px solid #7d3cff44}}
.gAp{{background:#e8c54722;color:var(--accent);border:1px solid #e8c54744}}
.gA {{background:#e8c54714;color:#d4b340;border:1px solid #e8c54730}}
.gAm{{background:#27ae6022;color:#2ecc71;border:1px solid #27ae6044}}
.gBp{{background:#2980b922;color:#5dade2;border:1px solid #2980b944}}
.gB {{background:#2980b914;color:#4a90c4;border:1px solid #2980b930}}
.gBm{{background:#34495e22;color:#7f8c8d;border:1px solid #34495e44}}
.gCp,.gC{{background:#1a1a1a;color:#555;border:1px solid #2a2a2a}}
.gD {{background:#1a1a1a;color:#444;border:1px solid #222}}
.gF {{background:#c0392b11;color:#7a2020;border:1px solid #c0392b22}}

/* FOOTER */
#footer{{position:fixed;bottom:0;left:0;right:0;background:var(--surface);
  border-top:1px solid var(--border);padding:5px 22px;font-family:var(--mono);
  font-size:10px;color:var(--dim);display:flex;justify-content:space-between;z-index:100}}

::-webkit-scrollbar{{width:5px;height:5px}}
::-webkit-scrollbar-track{{background:var(--bg)}}
::-webkit-scrollbar-thumb{{background:#252525}}
.hl{{background:rgba(232,197,71,.15);border-radius:2px}}
</style>
</head>
<body>

<div id="header">
  <div id="header-top">
    <h1>WRC DOMINANCE INDEX</h1>
    <div id="subtitle">SCORED WITHIN GROUP &nbsp;·&nbsp; 1973–2025 &nbsp;·&nbsp; JUWRA.COM</div>
  </div>
  <div id="controls">
    <div class="cg"><input type="text" id="search" placeholder="Search car..." oninput="go()"></div>
    <div class="cg"><span class="lbl">Group</span>
      <select id="fg" onchange="go()"><option value="">All Groups</option></select></div>
    <div class="cg"><span class="lbl">Era</span>
      <select id="fe" onchange="go()">
        <option value="">All Eras</option>
        <option value="1973,1981">Pioneer (1973–81)</option>
        <option value="1982,1986">Group B (1982–86)</option>
        <option value="1987,2001">Group A (1987–2001)</option>
        <option value="2002,2013">S2000/PWRC (2002–13)</option>
        <option value="2014,2021">WRC2 Era (2014–21)</option>
        <option value="2022,2025">Rally1 (2022–25)</option>
      </select></div>
    <div class="cg"><span class="lbl">Grade</span>
      <select id="gg" onchange="go()">
        <option value="">All</option>
        <option value="S">S</option>
        <option value="A">A tier</option>
        <option value="B">B tier</option>
        <option value="C">C and below</option>
      </select></div>
    <button id="reset" onclick="reset()">✕ Reset</button>
    <div id="hdr-stat">Showing <span id="cnt">—</span> cars</div>
  </div>
</div>

<div id="formula">
  <button id="ftoggle" onclick="toggleF()">▶ Formula</button>
  <div id="fbody">
    <span><strong>Score (0–100, within group)</strong> = normalised to best car in group = 100</span>
    <span><em>Raw</em> = (MarketShare×40 + WinPct×35 + Reliability×25) × FieldDepth × ParticipationRate</span>
    <span><strong>Market Share</strong> = entries / concurrent group entries, weighted by how many models competed each year — large share in a crowded field scores more than monopolising an empty class</span>
    <span><strong>Win%</strong> = overall wins / entries</span>
    <span><strong>Reliability</strong> = finish rate × volume confidence (log-scaled, needs ~20 entries)</span>
    <span><strong>Field Depth</strong> = log₂(unique models in group + 1) — dominating a 30-car class scores higher than a 4-car class</span>
    <span><strong>Participation Rate</strong> = entries / (avg rallies per year in class × years active) — penalises cars that barely showed up</span>
    <span><strong>Champ Bonus</strong> = +3pts per Driver champ + 3pts per Mfr champ — if total exceeds 100, car earns S+ rank</span>
  </div>
</div>

<div id="wrap">
<table>
  <thead><tr>
    <th onclick="sb('group_rank_pos')">#</th>
    <th onclick="sb('car')">Car</th>
    <th onclick="sb('group')">Group</th>
    <th onclick="sb('years_active')">Years</th>
    <th onclick="sb('entered')">Ent</th>
    <th onclick="sb('finished')">Fin</th>
    <th onclick="sb('dnf')">DNF</th>
    <th onclick="sb('group_wins')">Grp W</th>
    <th onclick="sb('overall_wins')">OA W</th>
    <th onclick="sb('market_share')">Mkt%</th>
    <th onclick="sb('win_pct')">Win%</th>
    <th onclick="sb('finish_rate')">Rel%</th>
    <th onclick="sb('unique_models')">Field</th>
    <th onclick="sb('score')">Score</th>
    <th onclick="sb('grade')">Grade</th>
    <th>Driver Champ</th>
    <th>Mfr Champ</th>
  </tr></thead>
  <tbody id="tb"></tbody>
</table>
</div>

<div id="footer">
  <span>WRC Dominance Index v2 — Group-normalised scoring — Juwra.com 1973–2025</span>
  <span><span id="fcnt">—</span> cars &nbsp;|&nbsp; Click headers to sort</span>
</div>

<script>
const DATA = {data_json};
const GO   = {go_json};

const GRADE_TIERS = {{
  S:['S+','S'], A:['S+','S','A+','A','A-'], B:['B+','B','B-'], C:['C+','C','D','F']
}};
const CHAMP_BONUS = 3;

// Populate group filter
const groups = [...new Set(DATA.map(r=>r.group))];
groups.sort((a,b)=>{{
  const ai=GO.indexOf(a),bi=GO.indexOf(b);
  return (ai<0?999:ai)-(bi<0?999:bi);
}});
const gs = document.getElementById('fg');
groups.forEach(g=>{{ const o=document.createElement('option'); o.value=g; o.textContent=g; gs.appendChild(o); }});

let cur=[...DATA], scol=null, sdir=1;

function applyChampBonus(rows) {{
  return rows.map(r=>{{
    const dc = parseInt(r.drivers_champ)||0;
    const mc = parseInt(r.mfr_champ)||0;
    const bonus = (dc+mc)*CHAMP_BONUS;
    const s = r.score + bonus;
    return {{...r, score_display: s, grade_display: grade(s)}};
  }});
}}

function grade(s) {{
  if(s>100)return'S+'; if(s>=90)return'S'; if(s>=80)return'A+'; if(s>=70)return'A'; if(s>=60)return'A-';
  if(s>=50)return'B+'; if(s>=40)return'B'; if(s>=30)return'B-';
  if(s>=20)return'C+'; if(s>=12)return'C'; if(s>=6)return'D'; return'F';
}}

function gc(g) {{
  return {{'S+':'gSp','S':'gS','A+':'gAp','A':'gA','A-':'gAm','B+':'gBp','B':'gB','B-':'gBm',
           'C+':'gCp','C':'gC','D':'gD','F':'gF'}}[g]||'gF';
}}
function sc(s) {{
  if(s>100)return'#ffd700'; if(s>=80)return'#b57bee'; if(s>=60)return'#e8c547'; if(s>=40)return'#5dade2';
  if(s>=20)return'#7f8c8d'; return'#2a2a2a';
}}
function rc(s) {{
  if(s>=80)return'#27ae60'; if(s>=60)return'#f39c12'; if(s>=40)return'#e67e22'; return'#c0392b';
}}
function z(v){{ return v===0?'<span class="zero">—</span>':v; }}

function go() {{
  const q  = document.getElementById('search').value.trim().toLowerCase();
  const grp= document.getElementById('fg').value;
  const era= document.getElementById('fe').value;
  const grd= document.getElementById('gg').value;
  let es=0,ee=9999;
  if(era){{[es,ee]=era.split(',').map(Number);}}
  cur = DATA.filter(r=>{{
    if(q && !r.car.toLowerCase().includes(q)) return false;
    if(grp && r.group!==grp) return false;
    if(era && (r.year_end<es || r.year_start>ee)) return false;
    if(grd && !(GRADE_TIERS[grd]||[]).includes(r.grade)) return false;
    return true;
  }});
  if(scol) sort(false);
  render();
}}

function sb(col) {{
  document.querySelectorAll('th').forEach(t=>t.classList.remove('asc','desc'));
  if(scol===col) sdir*=-1; else {{scol=col;sdir=1;}}
  sort(true); render();
}}

const GRADE_ORDER = {{'S+':0,'S':1,'A+':2,'A':3,'A-':4,'B+':5,'B':6,'B-':7,'C+':8,'C':9,'D':10,'F':11}};

function sort(updateH) {{
  cur.sort((a,b)=>{{
    let av=a[scol],bv=b[scol];
    if(scol==='grade'){{
      const ag=a.grade_display, bg=b.grade_display;
      return (GRADE_ORDER[ag]??99 - GRADE_ORDER[bg]??99) * sdir;
    }}
    if(typeof av==='string')av=av.toLowerCase();
    if(typeof bv==='string')bv=bv.toLowerCase();
    if(av<bv)return -sdir; if(av>bv)return sdir; return 0;
  }});
  if(updateH){{
    const cols=['group_rank_pos','car','group','years_active','entered','finished',
                'dnf','group_wins','overall_wins','market_share','win_pct',
                'finish_rate','unique_models','score','grade'];
    const idx=cols.indexOf(scol);
    if(idx>=0){{
      const th=document.querySelectorAll('th')[idx];
      th.classList.add(sdir===1?'asc':'desc');
    }}
  }}
}}

function render() {{
  const tb   = document.getElementById('tb');
  const q    = document.getElementById('search').value.trim().toLowerCase();
  const noFilter = !scol && !q && !document.getElementById('fg').value;
  const rows = applyChampBonus(cur);

  let html='', lastG=null;
  rows.forEach(r=>{{
    if(noFilter && r.group!==lastG){{
      html+=`<tr class="gh"><td colspan="17">${{r.group}} <span style="font-family:var(--mono);font-size:10px;color:var(--dim);letter-spacing:1px">— ${{r.unique_models}} models in class</span></td></tr>`;
      lastG=r.group;
    }}
    let cd=r.car;
    if(q){{
      const i=cd.toLowerCase().indexOf(q);
      if(i>=0) cd=cd.slice(0,i)+'<span class="hl">'+cd.slice(i,i+q.length)+'</span>'+cd.slice(i+q.length);
    }}
    const sd=r.score_display, gd=r.grade_display;
    const bp=Math.min(100,Math.round(sd)), rp=Math.round(r.finish_rate);
    html+=`<tr>
      <td class="c-rank">${{r.group_rank_pos}}</td>
      <td class="c-car">${{cd}}</td>
      <td class="c-grp">${{r.group}}</td>
      <td class="c-yr">${{r.years_active}}</td>
      <td class="c-n">${{r.entered}}</td>
      <td class="c-n">${{z(r.finished)}}</td>
      <td class="c-n">${{z(r.dnf)}}</td>
      <td class="c-w">${{z(r.group_wins)}}</td>
      <td class="c-oa">${{z(r.overall_wins)}}</td>
      <td class="c-pct" style="color:${{r.market_share>30?'#e8c547':r.market_share>10?'#888':'#444'}}">${{r.market_share.toFixed(1)}}%</td>
      <td class="c-pct" style="color:${{r.win_pct>10?'#c0392b':r.win_pct>3?'#888':'#444'}}">${{r.win_pct.toFixed(2)}}%</td>
      <td class="c-rel">
        <div class="rw">
          <div class="rb"><div class="rf" style="width:${{rp}}%;background:${{rc(rp)}}"></div></div>
          <span class="rv">${{r.finish_rate.toFixed(0)}}%</span>
        </div>
      </td>
      <td class="c-n" style="color:var(--dim)">${{r.unique_models}}</td>
      <td class="c-score">
        <div class="sw">
          <div class="sb"><div class="sf" style="width:${{bp}}%;background:${{sc(sd)}}"></div></div>
          <span class="sv" style="color:${{sc(sd)}}">${{sd>100?'100+':sd.toFixed(1)}}</span>
        </div>
      </td>
      <td class="c-grd"><span class="gb ${{gc(gd)}}">${{gd}}</span></td>
      <td class="c-champ">${{r.drivers_champ}}</td>
      <td class="c-champ">${{r.mfr_champ}}</td>
    </tr>`;
  }});
  tb.innerHTML=html;
  const n=cur.length;
  document.getElementById('cnt').textContent=n.toLocaleString();
  document.getElementById('fcnt').textContent=n.toLocaleString();
}}

function reset() {{
  document.getElementById('search').value='';
  document.getElementById('fg').value='';
  document.getElementById('fe').value='';
  document.getElementById('gg').value='';
  scol=null; sdir=1;
  document.querySelectorAll('th').forEach(t=>t.classList.remove('asc','desc'));
  cur=[...DATA]; render();
}}

function toggleF() {{
  const b=document.getElementById('fbody'),btn=document.getElementById('ftoggle');
  if(b.style.display==='none'||b.style.display===''){{b.style.display='flex';btn.textContent='▼ Formula';}}
  else{{b.style.display='none';btn.textContent='▶ Formula';}}
}}

render();
</script>
</body>
</html>'''

with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
    f.write(HTML)

import os
kb = os.path.getsize(OUTPUT_FILE)/1024
print(f"\nWritten: {OUTPUT_FILE} ({kb:.0f} KB / {kb/1024:.1f} MB)")
