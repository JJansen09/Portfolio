"""
DiRT Rally 2.0 Sector Timer — Bridge Server
============================================
Receives stage config from the Setup DB (HTML) and writes
stage_config.json for the Lua sector timer to read.

Also looks up the stage distance from dirt_rally_2_stages.jsonl
and injects it into the config so the Lua timer has accurate
sector length data.

Usage:
    python bridge.py

Runs on http://127.0.0.1:58471
Keep this running while you use the Setup DB tool.
"""

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

PORT        = 58471
HOST        = "127.0.0.1"
SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
CONFIG_OUT  = os.path.join(SCRIPT_DIR, "stage_config.json")
STAGES_FILE = os.path.join(SCRIPT_DIR, "dirt_rally_2_stages.jsonl")
CARS_FILE   = os.path.join(SCRIPT_DIR, "dirt_rally_2_cars_enriched.jsonl")

# ── Load stage distance DB ────────────────────────────────────────────────────
def load_stage_db():
    db = {}
    if not os.path.exists(STAGES_FILE):
        print(f"  WARN: {STAGES_FILE} not found — distances will not be injected")
        return db
    with open(STAGES_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("{"):
                try:
                    rec = json.loads(line)
                    if rec.get("name"):
                        db[rec["name"]] = rec
                except json.JSONDecodeError:
                    pass
    print(f"  Stage DB: {len(db)} stages loaded")
    return db

# ── Load car name DB (for canonical name normalization) ───────────────────────
def load_car_db():
    """Returns a dict of lowercase_name -> canonical_name"""
    db = {}
    if not os.path.exists(CARS_FILE):
        print(f"  WARN: {CARS_FILE} not found — car name normalization disabled")
        return db
    with open(CARS_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("{"):
                try:
                    rec = json.loads(line)
                    if rec.get("name"):
                        db[rec["name"].lower()] = rec["name"]
                except json.JSONDecodeError:
                    pass
    print(f"  Car DB  : {len(db)} cars loaded")
    return db

STAGE_DB = load_stage_db()
CAR_DB   = load_car_db()

# ── Request handler ───────────────────────────────────────────────────────────
class BridgeHandler(BaseHTTPRequestHandler):

    def log_message(self, fmt, *args):
        # Suppress default HTTP log spam; we print our own
        pass

    def send_json(self, code, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        # Allow requests from the local HTML file (file:// origin)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        # CORS preflight
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        path = urlparse(self.path).path

        if path != "/export":
            self.send_json(404, {"error": "Not found"})
            return

        # Read body
        length = int(self.headers.get("Content-Length", 0))
        try:
            payload = json.loads(self.rfile.read(length))
        except json.JSONDecodeError as e:
            self.send_json(400, {"error": f"Bad JSON: {e}"})
            return

        # Validate required fields
        stage = payload.get("stage", {})
        car   = payload.get("car", {})
        stage_name = stage.get("name")
        car_name   = car.get("name")

        if not stage_name or not car_name:
            self.send_json(400, {"error": "Missing stage.name or car.name"})
            return

        # Normalize car name to match JSONL canonical casing
        canonical = CAR_DB.get(car_name.lower())
        if canonical and canonical != car_name:
            print(f"  ~ Car name normalized: {car_name!r} -> {canonical!r}")
            car["name"] = canonical
            car_name = canonical

        # Look up distance from stage DB
        rec = STAGE_DB.get(stage_name)
        if rec:
            stage["distance_km"] = rec["distance_km"]
            stage["distance_mi"] = rec["distance_mi"]
            confidence = rec.get("confidence", "unknown")
            dist_note  = f"{rec['distance_mi']} mi ({rec['distance_km']} km) [{confidence}]"
        else:
            stage["distance_km"] = None
            stage["distance_mi"] = None
            dist_note = "NOT IN DB"

        # Build final config
        config = {"stage": stage, "car": car}

        # Write file
        try:
            with open(CONFIG_OUT, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2)
                f.write("\n")
        except OSError as e:
            self.send_json(500, {"error": f"Write failed: {e}"})
            return

        print(f"\n  ✓ Exported: {car_name}  →  {stage_name}")
        print(f"    Class   : {car.get('rally_class', '?')}")
        print(f"    Distance: {dist_note}")
        print(f"    Written : {CONFIG_OUT}")

        self.send_json(200, {
            "ok":          True,
            "path":        CONFIG_OUT,
            "stage":       stage_name,
            "car":         car_name,
            "distance_mi": stage.get("distance_mi"),
            "distance_km": stage.get("distance_km"),
        })

    def do_GET(self):
        # Health check
        if urlparse(self.path).path == "/health":
            self.send_json(200, {"status": "ok", "stages_loaded": len(STAGE_DB)})
        else:
            self.send_json(404, {"error": "Not found"})


# ── Main ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    server = HTTPServer((HOST, PORT), BridgeHandler)
    print("╔══════════════════════════════════════════════╗")
    print("║   DiRT Rally 2.0  Bridge Server              ║")
    print("╚══════════════════════════════════════════════╝")
    print(f"  Listening : http://{HOST}:{PORT}")
    print(f"  Output    : {CONFIG_OUT}")
    print("")
    print("  Open dirt-rally-2-setup-db.html in your browser,")
    print("  select a car + stage, then click 'Export to Sector Timer'.")
    print("")
    print("  Press Ctrl+C to stop.")
    print("")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Bridge stopped.")
        sys.exit(0)
