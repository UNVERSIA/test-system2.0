"""Create one synthetic import for the gateway browser test; caller deletes by ID."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import random
import sys
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "backend"))
from app.data_ingestion import gateway_batch, monitor


def seed():
    if os.getenv("WATER_DATA_DIR") or Path(os.environ["WATER_GATEWAY_DIR"]) != root / "work/gateway-e2e":
        raise RuntimeError("Isolated synthetic development setup required")
    with TemporaryDirectory(dir=root/"work") as folder:
        path = Path(folder)
        (path/"register.json").write_bytes((root/"data/demo/gateway-outlet.json").read_bytes())
        gw = monitor.Collector(path, path/"test.db", {"odor_system":"除臭系统"})
        rng = random.Random(2026)
        for i in range(156):
            stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)+timedelta(minutes=i)
            t = stamp.isoformat()
            lines = ["tag,timestamp,value,unit,quality", f"GAS-01,{t},{2000+i%13*10+rng.randint(-25,25)},ppm,GOOD",
                     f"QG-01,{t},1000,m3/h,GOOD", f"TG-01,{t},20,°C,GOOD", f"PG-01,{t},101325,Pa,GOOD"]
            (path/"latest.csv").write_text("\n".join(lines), "utf8")
            now = stamp+timedelta(seconds=65 if i in (130,140,150) else 10)
            gw.poll(now)
            if gw.error:
                raise RuntimeError(gw.error)
        return gateway_batch.freeze(gw,gateway_batch.Freeze(tag="GAS-01",revision=gw.key),now)


if __name__ == "__main__":
    print(seed().import_id)
