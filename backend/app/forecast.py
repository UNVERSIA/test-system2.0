from pathlib import Path
import json
import os
import subprocess
import sys
from threading import Lock

import pandas as pd

_lock = Lock()


def baseline(history, days):
    """Persistence baseline for one daily total per date."""
    dates = pd.to_datetime(history["日期"], errors="coerce").dt.normalize()
    values = pd.to_numeric(history["total_CO2eq"], errors="coerce")
    if dates.isna().any() or dates.duplicated().any() or not values.between(-1e308, 1e308).all():
        raise ValueError("请提供日期唯一、排放值有效的每日汇总记录")
    series = pd.Series(values.to_numpy(), index=dates).sort_index()
    return pd.DataFrame({
        "日期": pd.date_range(series.index[-1], periods=days+1, freq="D")[1:],
        "predicted_CO2eq": series.iloc[-1],
    })


def enabled():
    return os.getenv("WATER_LSTM_ENABLED") == "1"


def worker(action, rows=None, months=None):
    if not enabled():
        return {"message": "LSTM 未启用，当前使用统计基线"}
    if not _lock.acquire(blocking=False):
        return {"message": "模型任务正在运行"}
    try:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve())],
            input=json.dumps([action, rows, months]).encode(), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=900 if action == "train" else 60,
            check=True, cwd=Path(__file__).resolve().parents[2])
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {"message": "模型进程异常或超时，请检查运行环境"}
    finally:
        _lock.release()


def execute():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "GitHub"))
    from lstm_predictor import CarbonLSTMPredictor, TENSORFLOW_AVAILABLE
    action, rows, months = json.load(sys.stdin.buffer)
    if not TENSORFLOW_AVAILABLE:
        return {"message": "TensorFlow 不可用"}
    model = CarbonLSTMPredictor()
    if action == "train":
        model.train(pd.DataFrame(rows), "total_CO2eq", epochs=30)
        return {"trained": True, "tensorflow_available": True, "message": "训练流程结束，请验证模型"}
    loaded = bool(model.load_model() and model.model is not None)
    if action == "load" or not loaded:
        return {"loaded": loaded, "tensorflow_available": True,
                "message": "模型加载成功" if loaded else "无可用模型"}
    output = model.predict(pd.DataFrame(rows), "total_CO2eq", steps=months)
    return {"records": json.loads(output.to_json(orient="records", date_format="iso"))}


if __name__ == "__main__":
    from contextlib import redirect_stdout
    with redirect_stdout(sys.stderr):
        payload = execute()
    print(json.dumps(payload))
