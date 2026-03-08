"""
juwra_scraper.py
================
Scrapes juwra.com for every WRC rally 1973-2025 and outputs a flat JSONL file.
Each line = one car entry in one rally.

OUTPUT FIELDS (per line):
  season        - e.g. 1973
  rally         - e.g. "Monte Carlo"
  round         - e.g. 1
  car           - e.g. "Renault-Alpine A110 1800"
  group         - e.g. "G4" / "A8" / "N4" / "WRC" etc.
  status        - "finished" | "dnf"
                  (dnf covers retirements AND non-starters — neither finished)
  position      - 1 if overall winner, null otherwise
  overall_win   - true if position == 1
  group_win     - true if this car was first finisher in its class

NOTES:
  - Driver names are NOT stored (stats are per car model, not driver)
  - Non-starters parsed from explicit "Non-starters" table on results page
  - All finishers are stored (needed for Cars Finished count),
    but only winner gets position=1; others get position=null
  - Unaccounted entries (in entry list but missing from all results sections)
    are written as status="dnf" with a console warning

USAGE:
  pip install requests beautifulsoup4
  python juwra_scraper.py

  Output: wrc_raw.jsonl  (one JSON object per line)

TUNING:
  DELAY_SECONDS  - pause between HTTP requests (default 0.8s)
  START_YEAR     - first season to scrape (default 1973)
  END_YEAR       - last season to scrape (default 2025)
"""

import json
import time
import re
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

# ── CONFIG ─────────────────────────────────────────────────────────────────────
BASE_URL      = "https://www.juwra.com/"
START_YEAR    = 1973
END_YEAR      = 2025
DELAY_SECONDS = 0.05
OUTPUT_FILE   = "wrc_raw.jsonl"
# ──────────────────────────────────────────────────────────────────────────────

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (WRC research scraper; educational use)"
})


def fetch(url: str) -> BeautifulSoup | None:
    """Fetch a URL and return a BeautifulSoup object, or None on failure."""
    time.sleep(DELAY_SECONDS)
    try:
        r = SESSION.get(url, timeout=15)
        if r.status_code == 200:
            return BeautifulSoup(r.text, "html.parser")
        else:
            print(f"  [WARN] HTTP {r.status_code}: {url}")
            return None
    except Exception as e:
        print(f"  [ERROR] {e}: {url}")
        return None


def get_calendar(year: int) -> list[dict]:
    """
    Parse the season calendar page.
    Returns list of: { round, name, entries_url, results_url }
    """
    url = urljoin(BASE_URL, f"calendar_{year}.html")
    soup = fetch(url)
    if not soup:
        return []

    rallies = []
    for row in soup.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) < 2:
            continue

        rd_text = cells[0].get_text(strip=True)
        if not rd_text.isdigit():
            continue
        round_num = int(rd_text)

        link_tag = cells[1].find("a")
        if not link_tag or not link_tag.get("href"):
            continue

        event_href = link_tag["href"]
        event_name = link_tag.get_text(strip=True)
        base_name  = event_href.replace(".html", "")

        rallies.append({
            "round":       round_num,
            "name":        event_name,
            "entries_url": urljoin(BASE_URL, f"{base_name}_entries.html"),
            "results_url": urljoin(BASE_URL, f"{base_name}_results.html"),
        })

    return rallies


def parse_entries(url: str) -> dict[str, dict]:
    """
    Parse an entry list page.
    Returns dict keyed by car number: { nr, car, group }
    Driver is intentionally omitted.
    """
    soup = fetch(url)
    if not soup:
        return {}

    entries = {}
    for row in soup.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) < 5:
            continue

        nr_text = cells[0].get_text(strip=True)
        if not nr_text.isdigit():
            continue

        # Car/Entrant cell (col 3) — first non-empty line is the car model
        car_lines = [l.strip() for l in cells[3].get_text("\n").split("\n") if l.strip()]
        car = car_lines[0] if car_lines else ""

        group = cells[4].get_text(strip=True)

        entries[nr_text] = {"nr": nr_text, "car": car, "group": group}

    return entries


def parse_results(url: str) -> tuple[list[dict], list[dict], list[dict]]:
    """
    Parse a results page into three lists:
      finishers    - { nr, position, car, group, group_win }  — ALL finishers
      retirements  - { nr, car, group }
      non_starters - { nr, car, group }  — from explicit "Non-starters" section

    Section detection:
      - Finisher rows:     col0 matches "1st", "2nd", etc.
      - A heading row containing "Retirements" flips to retirements section.
      - A heading row containing "Non-starters" flips to non_starters section.
      - Retirement/NS data rows: col0 is a plain integer car number.

    group_win is set on the first finisher seen in each group class.
    Overall winner also gets group_win=True (they won their class too).
    """
    soup = fetch(url)
    if not soup:
        return [], [], []

    finishers    = []
    retirements  = []
    non_starters = []
    current_section = "finishers"

    for row in soup.find_all("tr"):
        cells    = row.find_all("td")
        row_text = row.get_text(" ", strip=True)

        # Section heading detection (heading rows have very few cells)
        if len(cells) <= 2:
            if "Non-starters" in row_text:
                current_section = "non_starters"
                continue
            if "Retirements" in row_text:
                current_section = "retirements"
                continue

        if len(cells) < 4:
            continue

        col0 = cells[0].get_text(strip=True)
        col1 = cells[1].get_text(strip=True)

        # ── Finisher row ──────────────────────────────────────────────────────
        if re.match(r"^\d+(st|nd|rd|th)$", col0):
            current_section = "finishers"
            pos_num = int(re.match(r"^(\d+)", col0).group(1))
            nr      = col1

            # col2 = Driver/Car — two lines, second line is car model
            dc_lines = [l.strip() for l in cells[2].get_text("\n").split("\n") if l.strip()]
            car   = dc_lines[1] if len(dc_lines) > 1 else ""
            # col4 = group (Pos | Nr | Driver/Car | Nat | Gr | Time | Pen.)
            group = cells[4].get_text(strip=True) if len(cells) > 4 else ""

            finishers.append({
                "nr":        nr,
                "position":  pos_num,
                "car":       car,
                "group":     group,
                "group_win": False,
            })

        # ── Retirement or Non-starter row ─────────────────────────────────────
        elif col0.isdigit():
            nr = col0
            # col1 = Driver/Car — two lines, second line is car model
            dc_lines = [l.strip() for l in cells[1].get_text("\n").split("\n") if l.strip()]
            car   = dc_lines[1] if len(dc_lines) > 1 else ""
            # col3 = group (Nr | Driver/Car | Nat | Gr | ...)
            group = cells[3].get_text(strip=True) if len(cells) > 3 else ""

            if current_section == "non_starters":
                non_starters.append({"nr": nr, "car": car, "group": group})
            else:
                retirements.append({"nr": nr, "car": car, "group": group})

    # ── Mark group winners ────────────────────────────────────────────────────
    # Finishers are already in order (1st, 2nd, 3rd...).
    # First appearance of each group = group winner.
    seen_groups: set[str] = set()
    for f in finishers:
        grp = f["group"]
        if grp and grp not in seen_groups:
            seen_groups.add(grp)
            f["group_win"] = True

    return finishers, retirements, non_starters


def build_records(year: int, rallies: list[dict]) -> list[dict]:
    """
    Build flat JSONL records for every rally in a season.

    For each rally:
      - Fetch entry list  → ground truth for car names and groups
      - Fetch results     → finishers, retirements, non-starters
      - Write one record per car per rally
      - Entry list car/group preferred; results data used as fallback
    """
    records = []

    for rally in rallies:
        print(f"  Rd {rally['round']:02d} {rally['name']}")

        entries                          = parse_entries(rally["entries_url"])
        finishers, retirements, non_starters = parse_results(rally["results_url"])

        finished_nrs    = {f["nr"] for f in finishers}
        retirement_nrs  = {r["nr"] for r in retirements}
        non_starter_nrs = {n["nr"] for n in non_starters}
        accounted       = finished_nrs | retirement_nrs | non_starter_nrs

        # ── Finishers ──────────────────────────────────────────────────────────
        for f in finishers:
            nr    = f["nr"]
            entry = entries.get(nr, {})
            car   = entry.get("car")   or f.get("car", "")
            group = entry.get("group") or f.get("group", "")

            records.append({
                "season":      year,
                "rally":       rally["name"],
                "round":       rally["round"],
                "car":         car,
                "group":       group,
                "status":      "finished",
                "position":    1 if f["position"] == 1 else None,
                "overall_win": f["position"] == 1,
                "group_win":   f.get("group_win", False),
            })

        # ── Retirements ───────────────────────────────────────────────────────
        for r in retirements:
            nr    = r["nr"]
            entry = entries.get(nr, {})
            car   = entry.get("car")   or r.get("car", "")
            group = entry.get("group") or r.get("group", "")

            records.append({
                "season":      year,
                "rally":       rally["name"],
                "round":       rally["round"],
                "car":         car,
                "group":       group,
                "status":      "dnf",
                "position":    None,
                "overall_win": False,
                "group_win":   False,
            })

        # ── Non-starters (DNF — did not finish) ───────────────────────────────
        for n in non_starters:
            nr    = n["nr"]
            entry = entries.get(nr, {})
            car   = entry.get("car")   or n.get("car", "")
            group = entry.get("group") or n.get("group", "")

            records.append({
                "season":      year,
                "rally":       rally["name"],
                "round":       rally["round"],
                "car":         car,
                "group":       group,
                "status":      "dnf",
                "position":    None,
                "overall_win": False,
                "group_win":   False,
            })

        # ── Unaccounted entries (safety net) ──────────────────────────────────
        # In entry list but absent from ALL results sections.
        # Flagged in console; written conservatively as dnf.
        for nr, entry in entries.items():
            if nr not in accounted:
                print(f"    [UNACCOUNTED] Nr {nr} ({entry.get('car','?')}) missing from results")
                records.append({
                    "season":      year,
                    "rally":       rally["name"],
                    "round":       rally["round"],
                    "car":         entry["car"],
                    "group":       entry["group"],
                    "status":      "dnf",
                    "position":    None,
                    "overall_win": False,
                    "group_win":   False,
                })

    return records


def main():
    print(f"WRC Juwra Scraper — {START_YEAR} to {END_YEAR}")
    print(f"Output: {OUTPUT_FILE}")
    print(f"Delay:  {DELAY_SECONDS}s between requests\n")

    total_records = 0

    with open(OUTPUT_FILE, "w", encoding="utf-8") as out:
        for year in range(START_YEAR, END_YEAR + 1):
            print(f"Season {year}...")

            rallies = get_calendar(year)
            if not rallies:
                print(f"  [SKIP] No calendar found for {year}")
                continue

            print(f"  Found {len(rallies)} rallies")
            records = build_records(year, rallies)

            for rec in records:
                out.write(json.dumps(rec) + "\n")

            total_records += len(records)
            print(f"  → {len(records)} records written\n")

    print(f"Done. {total_records} total records written to {OUTPUT_FILE}")
    print("\nNext step: upload wrc_raw.jsonl back to Claude for aggregation.")


if __name__ == "__main__":
    main()
