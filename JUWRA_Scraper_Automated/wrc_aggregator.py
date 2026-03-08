import json
import sys
from collections import defaultdict
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, PatternFill
from openpyxl.utils import get_column_letter

INPUT_FILE = "wrc_raw.jsonl"
OUTPUT_FILE = "wrc_stats.xlsx"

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

def write_excel(stats, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "WRC Car Stats"

    headers = [
        "Car", "Group", "Years Active", "# Years",
        "Entered", "Finished", "DNF",
        "Group Wins", "Overall Wins",
        "Driver's Championships", "Manufacturer Championships"
    ]

    header_fill = PatternFill("solid", start_color="1F4E79")
    header_font = Font(bold=True, color="FFFFFF", name="Arial", size=10)
    
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    ws.row_dimensions[1].height = 30

    GROUP_ORDER = [
        # 1973 pre-regulation groups
        "G1", "G2", "G3", "G4",
        "A*", "B*", "C*", "D*", "E*",
        # 1976 misc
        '"S"', "A", "Dsl",
        # 1982 Group B era
        "B", "B9", "B10", "B11", "B12", "B13",
        # 1982 Group A era
        "A4", "A5", "A6", "A7", "A8", "A9",
        # 1982 Group N
        "N", "N1", "N2", "N3", "N4",
        # 2008 R classes
        "R2", "R3",
        # 2011 new Group A sub-classes
        "A0", "A1", "A2", "A3", "A10",
        # 2014 RC era
        "RC1", "RC2", "RC3", "RC4", "RC5", "RGT",
        # 2015
        "ASN",
        # 2022 Rally era
        "Rally1", "Rally2", "Rally3", "Rally4", "Rally5",
    ]

    def group_sort_key(g):
        try:
            return GROUP_ORDER.index(g)
        except ValueError:
            return len(GROUP_ORDER)

    sorted_keys = sorted(stats.keys(), key=lambda k: (group_sort_key(k[1]), k[0].lower()))

    row_fill_light = PatternFill("solid", start_color="D6E4F0")
    row_fill_white = PatternFill("solid", start_color="FFFFFF")
    data_font = Font(name="Arial", size=10)

    for i, key in enumerate(sorted_keys):
        car, group = key
        s = stats[key]
        years_list = sorted(s["years"])
        years_str = format_years(years_list)
        num_years = len(years_list)

        row = i + 2
        fill = row_fill_light if i % 2 == 0 else row_fill_white

        values = [
            car, group, years_str, num_years,
            s["entered"], s["finished"], s["dnf"],
            s["group_wins"], s["overall_wins"],
            "", ""  # championships - manual fill
        ]

        for col, val in enumerate(values, 1):
            cell = ws.cell(row=row, column=col, value=val)
            cell.fill = fill
            cell.font = data_font
            cell.alignment = Alignment(horizontal="center" if col > 2 else "left", vertical="center")

    # Column widths
    col_widths = [40, 12, 28, 8, 10, 10, 8, 12, 13, 22, 26]
    for col, width in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(col)].width = width

    # Freeze header row
    ws.freeze_panes = "A2"

    # Auto-filter
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"

    wb.save(path)
    print(f"Saved: {path}")

def main():
    input_file = sys.argv[1] if len(sys.argv) > 1 else INPUT_FILE
    output_file = sys.argv[2] if len(sys.argv) > 2 else OUTPUT_FILE

    print(f"Loading {input_file}...")
    records = load_data(input_file)
    print(f"  {len(records):,} records loaded")

    print("Aggregating...")
    stats = aggregate(records)
    print(f"  {len(stats):,} unique car/group combinations")

    print(f"Writing {output_file}...")
    write_excel(stats, output_file)
    print("Done.")

if __name__ == "__main__":
    main()
