"""Generate a synthetic gateway stream in a fresh, isolated demo directory."""
import argparse
import math
from datetime import datetime, timezone, timedelta
from pathlib import Path
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=120)
    args = parser.parse_args()
    parent = ROOT / "work"
    parent.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=parent, prefix="gateway-demo-"))
    (folder/"register.json").write_bytes((ROOT/"data/demo/gateway-register.json").read_bytes())
    print(f"$env:WATER_GATEWAY_DIR='{folder}'", flush=True)
    for i in range(args.frames):
        now = datetime.now(timezone.utc)
        stamp = now.isoformat()
        methane = 2600 if i % 12 == 7 else round(1800+80*math.sin(i))
        values = [
            ("AQ-01", stamp, round(.35+.05*math.cos(i), 3), "mg/L", "GOOD"),
            ("GAS-01", stamp, methane, "ppm", "GOOD"),
            ("DO-01", stamp, 1.8, "mg/L", "BAD" if i % 5 == 0 else "GOOD"),
            ("LV-01", (now-timedelta(seconds=50)).isoformat(), 55, "%", "GOOD"),
            ("Q-01", stamp, 500+i%5, "m3/h", "GOOD"),
        ]
        tmp = folder/"latest.tmp"
        tmp.write_text("tag,timestamp,value,unit,quality\n" +
                       "".join(",".join(map(str, row))+"\n" for row in values), "utf8")
        tmp.replace(folder/"latest.csv")
        if i+1 < args.frames:
            time.sleep(6)


if __name__ == "__main__":
    main()
