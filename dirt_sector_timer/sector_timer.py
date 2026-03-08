"""
DiRT Rally 2.0 - Sector Timer & Telemetry Logger v2.0

Reads UDP telemetry (extradata=3), splits stage into equal sectors,
shows split/sector times with deltas vs class PB, logs CSV per class+stage.

UDP packet: 66 x float32 little-endian = 264 bytes
  [0]  total_time       [1]  lap_time         [2]  lap_distance
  [3]  total_distance   [4-6] pos_xyz          [7]  speed_ms
  [8-10] vel_xyz        [11-13] roll_xyz       [14-16] pitch_xyz
  [17-20] susp_bl/br/fl/fr                     [21-24] susp_vel_bl/br/fl/fr
  [25-28] wheel_speed_bl/br/fl/fr
  [29] throttle  [30] steer  [31] brake  [32] clutch  [33] gear
  [34] gforce_lat  [35] gforce_lon  [36] lap
  [37] engine_rate(RPM/10)  [45] fuel_in_tank  [46] fuel_capacity
  [47] in_pits  [51-54] brake_temp_bl/br/fl/fr  [55-58] tyre_press_bl/br/fl/fr
  [61] track_length_m  [63] max_rpm(RPM/10)  [64] idle_rpm(RPM/10)  [65] max_gears
"""

import json
import math
import os
import shutil
import socket
import struct
import sys
import time
from datetime import datetime
from pathlib import Path

# ── Constants ─────────────────────────────────────────────────────────────────
UDP_IP        = "127.0.0.1"
UDP_PORT      = 20777
CONFIG_FILE   = "stage_config.json"
CARS_FILE     = "dirt_rally_2_cars_enriched.jsonl"
STAGES_FILE   = "dirt_rally_2_stages.jsonl"
TIMES_FILE    = "sector_times.json"
LOG_CURRENT   = "session_log_current.csv"
LOG_DIR       = Path("logs")
SECTOR_COUNT  = 4
CONFIRM_SEC   = 4.0
PACKET_SIZE   = 264
PACKET_FMT    = "<66f"

# ── File helpers ──────────────────────────────────────────────────────────────
def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None

def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")

def load_jsonl(path):
    db = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("{"):
                    rec = json.loads(line)
                    if rec.get("name"):
                        db[rec["name"]] = rec
    except FileNotFoundError:
        pass
    return db

# ── Config / DB loading ───────────────────────────────────────────────────────
def load_config():
    raw = read_json(CONFIG_FILE)
    if not raw:
        print(f"ERROR: {CONFIG_FILE} not found. Export a stage from the Setup DB first.")
        sys.exit(1)
    assert raw.get("stage") and raw["stage"].get("name"),  "Config missing stage.name"
    assert raw.get("car")   and raw["car"].get("name"),    "Config missing car.name"
    assert raw["car"].get("rally_class"),                  "Config missing car.rally_class"
    assert raw["stage"].get("distance_mi"),                "Config missing stage.distance_mi"
    return raw

def load_times():
    return read_json(TIMES_FILE) or {}

def save_times(times):
    write_json(TIMES_FILE, times)

# ── Packet unpacking ──────────────────────────────────────────────────────────
def unpack_packet(data):
    if len(data) < PACKET_SIZE:
        return None
    f = struct.unpack_from(PACKET_FMT, data)
    return {
        "total_time":     f[0],   "lap_time":       f[1],
        "lap_distance":   f[2],   "total_distance": f[3],
        "pos_x": f[4],   "pos_y": f[5],   "pos_z": f[6],
        "speed_ms":       f[7],
        "vel_x": f[8],   "vel_y": f[9],   "vel_z": f[10],
        "roll_x": f[11], "roll_y": f[12], "roll_z": f[13],
        "pitch_x": f[14],"pitch_y": f[15],"pitch_z": f[16],
        "susp_bl": f[17],"susp_br": f[18],"susp_fl": f[19],"susp_fr": f[20],
        "susp_vel_bl": f[21],"susp_vel_br": f[22],
        "susp_vel_fl": f[23],"susp_vel_fr": f[24],
        "wheel_speed_bl": f[25],"wheel_speed_br": f[26],
        "wheel_speed_fl": f[27],"wheel_speed_fr": f[28],
        "throttle": f[29],"steer": f[30],"brake": f[31],"clutch": f[32],
        "gear":     f[33],
        "gforce_lat": f[34],"gforce_lon": f[35],
        "lap":      f[36],
        "engine_rpm":     f[37] * 10,
        "fuel_in_tank":   f[45],"fuel_capacity": f[46],
        "in_pits":        f[47],
        "brake_temp_bl": f[51],"brake_temp_br": f[52],
        "brake_temp_fl": f[53],"brake_temp_fr": f[54],
        "tyre_press_bl": f[55],"tyre_press_br": f[56],
        "tyre_press_fl": f[57],"tyre_press_fr": f[58],
        "track_length_m": f[61],
        "max_rpm":        f[63] * 10,
        "idle_rpm":       f[64] * 10,
        "max_gears":      f[65],
    }

# ── Sector checkpoints ────────────────────────────────────────────────────────
def build_checkpoints(distance_mi, count):
    interval = distance_mi / count
    return [
        {"distance_mi": interval * i, "label": "FINISH" if i == count else f"Sector {i}"}
        for i in range(1, count + 1)
    ], interval

# ── Confirmation ──────────────────────────────────────────────────────────────
def confirm_car(cfg, car_db, p):
    fp = car_db.get(cfg["car"]["name"])
    if not fp:
        print(f"  [?] '{cfg['car']['name']}' not in car DB -- skipping")
        return
    obs_rpm   = round(p["max_rpm"] / 100) * 100
    obs_gears = round(p["max_gears"])
    if obs_rpm == fp["max_rpm"] and obs_gears == fp["max_gears"]:
        print(f"  [OK] Car confirmed: {cfg['car']['name']}  RPM:{obs_rpm}  Gears:{obs_gears}")
    else:
        print(f"  [!!] CAR MISMATCH '{cfg['car']['name']}'  "
              f"expected RPM:{fp['max_rpm']} Gears:{fp['max_gears']}  "
              f"got RPM:{obs_rpm} Gears:{obs_gears}")
        print("       Wrong car in Setup DB?")

def confirm_stage(cfg, stage_db, p):
    sp = stage_db.get(cfg["stage"]["name"])
    if not sp:
        print(f"  [?] '{cfg['stage']['name']}' not in stage DB -- skipping")
        return
    if sp.get("confidence") == "single_source":
        print(f"  [~] Distance for '{cfg['stage']['name']}' is unverified "
              f"(single source: {sp['distance_mi']:.3f} mi)")
    db_m = sp["distance_km"] * 1000
    diff_pct = abs(p["track_length_m"] - db_m) / db_m * 100
    if diff_pct <= 2.0:
        print(f"  [OK] Stage confirmed: {cfg['stage']['name']}  "
              f"DB:{db_m:.0f}m  Live:{p['track_length_m']:.0f}m")
    else:
        print(f"  [!!] STAGE MISMATCH '{cfg['stage']['name']}'  "
              f"DB:{db_m:.0f}m  Live:{p['track_length_m']:.0f}m  ({diff_pct:.1f}% diff)")
        print("       Wrong stage in Setup DB?")

# ── Formatters ────────────────────────────────────────────────────────────────
GREEN = "\033[32m"
RED   = "\033[31m"
RESET = "\033[0m"

def fmt_time(t):
    if not t or t <= 0:
        return "--:--.---"
    m = int(t // 60)
    return f"{m}:{t - m*60:06.3f}"

def fmt_diff(cur, best):
    if not best or best <= 0:
        return ""
    d = cur - best
    if d < 0:
        return f"  {GREEN}{d:.3f}s{RESET}"
    return f"  {RED}+{d:.3f}s{RESET}"

def fmt_prev(val):
    if not val or val <= 0:
        return ""
    return f"   prev:{fmt_time(val)}"

def mph(ms):
    return ms * 2.23694

# ── CSV log ───────────────────────────────────────────────────────────────────
CSV_HEADER = ",".join([
    "timestamp","stage","location","country","surface","car","class",
    "total_time","lap_time","lap_distance_m","total_distance_m",
    "speed_mph","gear","engine_rpm",
    "throttle","brake","clutch","steer",
    "gforce_lat","gforce_lon",
    "pos_x","pos_y","pos_z","vel_x","vel_y","vel_z",
    "roll_x","roll_y","roll_z","pitch_x","pitch_y","pitch_z",
    "wheel_speed_bl","wheel_speed_br","wheel_speed_fl","wheel_speed_fr",
    "susp_bl","susp_br","susp_fl","susp_fr",
    "susp_vel_bl","susp_vel_br","susp_vel_fl","susp_vel_fr",
    "brake_temp_bl","brake_temp_br","brake_temp_fl","brake_temp_fr",
    "tyre_press_bl","tyre_press_br","tyre_press_fl","tyre_press_fr",
    "fuel_in_tank","fuel_capacity","track_length_m","in_pits",
])

def init_log():
    with open(LOG_CURRENT, "w", encoding="utf-8") as f:
        f.write(CSV_HEADER + "\n")
    print(f"  CSV log    : {LOG_CURRENT}")

def log_packet(cfg, p, log_file):
    row = ",".join([
        str(int(time.time())),
        cfg["stage"]["name"], cfg["stage"].get("location",""), cfg["stage"].get("country",""),
        cfg["stage"].get("surface",""), cfg["car"]["name"], cfg["car"]["rally_class"],
        f"{p['total_time']:.3f}",    f"{p['lap_time']:.3f}",
        f"{p['lap_distance']:.2f}",  f"{p['total_distance']:.2f}",
        f"{mph(p['speed_ms']):.2f}", f"{round(p['gear'])}",
        f"{p['engine_rpm']:.0f}",
        f"{p['throttle']:.3f}",  f"{p['brake']:.3f}",
        f"{p['clutch']:.3f}",    f"{p['steer']:.3f}",
        f"{p['gforce_lat']:.3f}",f"{p['gforce_lon']:.3f}",
        f"{p['pos_x']:.2f}",     f"{p['pos_y']:.2f}",     f"{p['pos_z']:.2f}",
        f"{p['vel_x']:.3f}",     f"{p['vel_y']:.3f}",     f"{p['vel_z']:.3f}",
        f"{p['roll_x']:.4f}",    f"{p['roll_y']:.4f}",    f"{p['roll_z']:.4f}",
        f"{p['pitch_x']:.4f}",   f"{p['pitch_y']:.4f}",   f"{p['pitch_z']:.4f}",
        f"{p['wheel_speed_bl']:.3f}", f"{p['wheel_speed_br']:.3f}",
        f"{p['wheel_speed_fl']:.3f}", f"{p['wheel_speed_fr']:.3f}",
        f"{p['susp_bl']:.4f}",   f"{p['susp_br']:.4f}",
        f"{p['susp_fl']:.4f}",   f"{p['susp_fr']:.4f}",
        f"{p['susp_vel_bl']:.4f}",f"{p['susp_vel_br']:.4f}",
        f"{p['susp_vel_fl']:.4f}",f"{p['susp_vel_fr']:.4f}",
        f"{p['brake_temp_bl']:.1f}",f"{p['brake_temp_br']:.1f}",
        f"{p['brake_temp_fl']:.1f}",f"{p['brake_temp_fr']:.1f}",
        f"{p['tyre_press_bl']:.2f}",f"{p['tyre_press_br']:.2f}",
        f"{p['tyre_press_fl']:.2f}",f"{p['tyre_press_fr']:.2f}",
        f"{p['fuel_in_tank']:.2f}", f"{p['fuel_capacity']:.2f}",
        f"{p['track_length_m']:.1f}", f"{round(p['in_pits'])}",
    ])
    log_file.write(row + "\n")
    log_file.flush()

def safe_name(s):
    for ch in r'\/:*?"<>|':
        s = s.replace(ch, "_")
    return s

def log_paths(rally_class, stage_name):
    d    = LOG_DIR / safe_name(rally_class)
    base = d / safe_name(stage_name)
    return d, Path(str(base) + "_best.csv"), Path(str(base) + "_previous.csv")

def rotate_logs(rally_class, stage_name, is_new_best):
    d, log_best, log_prev = log_paths(rally_class, stage_name)
    LOG_DIR.mkdir(exist_ok=True)
    d.mkdir(exist_ok=True)
    if is_new_best:
        shutil.copy2(LOG_CURRENT, log_best)
        print(f"  Log best   : {log_best}")
    if log_prev.exists():
        log_prev.unlink()
    Path(LOG_CURRENT).rename(log_prev)
    print(f"  Log prev   : {log_prev}")

def discard_log():
    try:
        Path(LOG_CURRENT).unlink()
    except FileNotFoundError:
        pass

# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    print("╔══════════════════════════════════════════════╗")
    print("║   DiRT Rally 2.0  Sector Timer  v2.0         ║")
    print("╚══════════════════════════════════════════════╝")
    print()

    cfg       = load_config()
    car_db    = load_jsonl(CARS_FILE)
    stage_db  = load_jsonl(STAGES_FILE)
    all_times = load_times()

    print(f"  Cars DB    : {len(car_db)} cars")
    print(f"  Stages DB  : {len(stage_db)} stages")
    print()

    stage     = cfg["stage"]
    car       = cfg["car"]
    cls       = car["rally_class"]
    sname     = stage["name"]

    print(f"  Stage      : {sname} -- {stage.get('location','')}, {stage.get('country','')}")
    print(f"  Distance   : {stage['distance_mi']:.3f} mi")
    print(f"  Surface    : {stage.get('surface','?')}")
    print(f"  Car        : {car['name']} ({car.get('year','?')})")
    print(f"  Class      : {cls} | Drive: {car.get('drive','?')} | Trans: {car.get('trans_type','?')}")

    checkpoints, interval = build_checkpoints(stage["distance_mi"], SECTOR_COUNT)
    print(f"  Sectors    : {SECTOR_COUNT} x {interval:.4f} mi")
    print()

    all_times.setdefault(cls, {}).setdefault(sname, {"best": None, "previous": None})
    pb = all_times[cls][sname]

    if pb["best"]:
        print(f"  Class best : {fmt_time(pb['best']['total'])}  "
              f"({pb['best']['car']}  {pb['best']['date']})")
    else:
        print("  Class best : none yet")
    print()

    # Runtime state
    stage_active        = False
    confirmed           = False
    confirm_timer       = 0.0
    next_cp             = 0
    split_times         = {}
    sector_times        = {}
    log_file            = None
    last_valid_lap_time = 0.0
    zero_count          = 0

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((UDP_IP, UDP_PORT))
    sock.settimeout(0.5)

    print(f"Listening on {UDP_IP}:{UDP_PORT}  (waiting for stage start...)")
    print()

    try:
        while True:
            try:
                data, _ = sock.recvfrom(1024)
            except socket.timeout:
                continue

            p = unpack_packet(data)
            if not p:
                continue

            on_stage = p["lap_time"] > 0.01 and p["speed_ms"] >= 0.0

            # Stage start
            if not stage_active and on_stage:
                stage_active        = True
                confirmed           = False
                confirm_timer       = 0.0
                next_cp             = 0
                split_times         = {}
                sector_times        = {}
                last_valid_lap_time = 0.0
                zero_count          = 0
                init_log()
                log_file = open(LOG_CURRENT, "a", encoding="utf-8")
                print(f">> STAGE STARTED  {sname}")
                print()

            # Stage reset / end — require 3 consecutive near-zero lap_time packets
            if stage_active and p["lap_time"] < 0.5 and p["total_distance"] > 10:
                zero_count += 1
                if zero_count < 3:
                    continue
                zero_count   = 0
                stage_active = False
                next_cp      = 0
                if log_file:
                    log_file.close()
                    log_file = None
                discard_log()
                print()
                print("-- Stage ended / reset  (log discarded)")
                print()
                continue
            else:
                zero_count = 0

            if not stage_active:
                continue

            # Log every packet
            if log_file:
                log_packet(cfg, p, log_file)

            # Cache last valid lap_time (game zeroes it at finish line)
            if p["lap_time"] > 0.5:
                last_valid_lap_time = p["lap_time"]

            # Confirmation window
            if not confirmed:
                if confirm_timer == 0.0:
                    confirm_timer = time.time()
                if time.time() - confirm_timer >= CONFIRM_SEC:
                    confirmed = True
                    confirm_car(cfg, car_db, p)
                    confirm_stage(cfg, stage_db, p)
                    print()
                continue

            # Sector checkpoint detection
            if next_cp < SECTOR_COUNT:
                cp      = checkpoints[next_cp]
                dist_mi = p["lap_distance"] * 0.000621371

                if dist_mi >= cp["distance_mi"]:
                    split  = last_valid_lap_time if cp["label"] == "FINISH" else p["lap_time"]
                    prev_s = split_times.get(next_cp - 1, 0)
                    sector = split - prev_s

                    split_times[next_cp]  = split
                    sector_times[next_cp] = sector

                    best_split  = pb["best"]     and pb["best"].get("splits",     {}).get(str(next_cp))
                    best_sector = pb["best"]     and pb["best"].get("sectors",    {}).get(str(next_cp))
                    prev_split  = pb["previous"] and pb["previous"].get("splits", {}).get(str(next_cp))
                    prev_sect   = pb["previous"] and pb["previous"].get("sectors",{}).get(str(next_cp))

                    print(f"-- {cp['label']}  @  {dist_mi:.3f} mi --")
                    print(f"   Split  : {fmt_time(split)}{fmt_diff(split, best_split)}{fmt_prev(prev_split)}")
                    print(f"   Sector : {fmt_time(sector)}{fmt_diff(sector, best_sector)}{fmt_prev(prev_sect)}")
                    print(f"   Speed  : {mph(p['speed_ms']):.1f} mph   RPM: {p['engine_rpm']:.0f}   Gear: {round(p['gear'])}")
                    print(f"   Pedals : Throttle {p['throttle']*100:.0f}%  Brake {p['brake']*100:.0f}%  Clutch {p['clutch']*100:.0f}%")
                    print()

                    # Finish line
                    if cp["label"] == "FINISH":
                        total = split
                        print("================================================")
                        print(f"  STAGE COMPLETE :  {fmt_time(total)}")
                        print(f"  {sname} / {stage.get('location','')}  |  {car['name']}  [{cls}]")
                        print("================================================")

                        run = {
                            "total":   total,
                            "splits":  {str(k): v for k, v in split_times.items()},
                            "sectors": {str(k): v for k, v in sector_times.items()},
                            "car":     car["name"],
                            "date":    datetime.now().strftime("%Y-%m-%d %H:%M"),
                        }

                        pb["previous"] = run
                        is_new_best = not pb["best"] or total < pb["best"]["total"]
                        if is_new_best:
                            pb["best"] = run
                            print(f"  ** NEW CLASS BEST for [{cls}]!")
                        else:
                            d = total - pb["best"]["total"]
                            print(f"  Best   : {fmt_time(pb['best']['total'])}  "
                                  f"({pb['best']['car']}  {pb['best']['date']})")
                            col = GREEN if d < 0 else RED
                            sign = "" if d < 0 else "+"
                            print(f"  Delta  : {col}{sign}{d:.3f}s{RESET}")

                        print()
                        all_times[cls][sname] = pb
                        save_times(all_times)
                        print(f"  Saved  -> {TIMES_FILE}")

                        if log_file:
                            log_file.close()
                            log_file = None
                        rotate_logs(cls, sname, is_new_best)
                        print()

                        stage_active = False
                        next_cp      = 0

                    else:
                        next_cp += 1

    except KeyboardInterrupt:
        print("\nStopped.")
        if log_file:
            log_file.close()
        discard_log()

if __name__ == "__main__":
    main()
