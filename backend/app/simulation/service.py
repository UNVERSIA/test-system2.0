from __future__ import annotations

from datetime import datetime
from pathlib import Path

from app.data_ingestion.schemas import ImportManifest, Bookmark, NormalizedRecord, QualityReport, ReplaySessionResponse

from .engine import SimulationEngine
from .replay import ReplayEngine
from .schemas import DataMode, EquipmentUpdateRequest, PlantConfig, PlantState, ProcessUnitUpdateRequest


class VirtualPlantService:
    """Single API-facing state source with strictly separated DEMO and UPLOADED engines."""

    def __init__(self, config_path: Path | None = None):
        self.demo = SimulationEngine(config_path)
        self.replay_engine: ReplayEngine | None = None

    @property
    def active(self):
        return self.replay_engine or self.demo

    @property
    def config(self) -> PlantConfig:
        if not self.replay_engine:
            return self.demo.config
        return self.demo.config.model_copy(deep=True, update={
            "data_mode": DataMode.UPLOADED,
            "disclaimer": "UPLOADED离线回放：缺失指标不补零、不混入DEMO值，不代表实时运行",
        })

    @property
    def scenarios(self):
        return self.demo.scenarios

    @property
    def formulas(self):
        return self.demo.formulas

    @property
    def active_replay_import(self) -> str | None:
        return self.replay_engine.import_id if self.replay_engine else None

    def current_state(self, advance_clock: bool = True) -> PlantState:
        return self.active.current_state(advance_clock)

    def start(self) -> PlantState:
        return self.active.start()

    def pause(self) -> PlantState:
        return self.active.pause()

    def step(self, steps: int = 1) -> PlantState:
        return self.active.step(steps)

    def reset(self) -> PlantState:
        return self.active.reset()

    def set_speed(self, speed: float) -> PlantState:
        return self.active.set_speed(speed)

    def history(self, unit_id: str, limit: int = 240):
        return self.active.history(unit_id, limit)

    def unit_detail(self, unit_id: str):
        return self.active.unit_detail(unit_id)

    def load_scenario(self, scenario_id: str) -> PlantState:
        if self.replay_engine:
            raise ValueError("UPLOADED模式不加载DEMO场景；请先切回DEMO")
        return self.demo.load_scenario(scenario_id)

    def update_process_unit(self, unit_id: str, update: ProcessUnitUpdateRequest) -> PlantState:
        if self.replay_engine:
            raise ValueError("UPLOADED为只读回放，不能写入工艺参数")
        return self.demo.update_process_unit(unit_id, update)

    def update_equipment(self, unit_id: str, equipment_id: str, update: EquipmentUpdateRequest) -> PlantState:
        if self.replay_engine:
            raise ValueError("UPLOADED为只读回放，不能写入设备设定")
        return self.demo.update_equipment(unit_id, equipment_id, update)

    def save_snapshot(self, name: str) -> str:
        if self.replay_engine:
            raise ValueError("UPLOADED回放使用固定源文件，不创建DEMO快照")
        return self.demo.save_snapshot(name)

    def restore_snapshot(self, snapshot_id: str) -> PlantState:
        if self.replay_engine:
            raise ValueError("请先切回DEMO再恢复快照")
        return self.demo.restore_snapshot(snapshot_id)

    def create_replay(self, import_id: str, records: list[NormalizedRecord], report: QualityReport, start: datetime | None = None, end: datetime | None = None, *,
                      batch: ImportManifest | None = None, bookmark: Bookmark | None = None) -> ReplaySessionResponse:
        if bookmark:
            start, end = bookmark.start, bookmark.end
        engine = ReplayEngine(self.demo.config, import_id, records, report, start, end)
        if bookmark:
            if bookmark.timestamp not in engine.timestamps:
                raise ValueError("保存的回放时刻不存在，请从头打开")
            engine.seek(timestamp=bookmark.timestamp)
        engine.batch = batch
        self.replay_engine = engine
        return engine.session_info()

    def seek(self, timestamp: datetime | None = None, index: int | None = None) -> PlantState:
        if not self.replay_engine:
            raise ValueError("当前没有UPLOADED回放会话")
        return self.replay_engine.seek(timestamp, index)

    def replay_info(self) -> ReplaySessionResponse:
        if not self.replay_engine:
            raise ValueError("当前没有UPLOADED回放会话")
        return self.replay_engine.session_info()

    def close_replay(self) -> PlantState:
        self.replay_engine = None
        self.demo.pause()
        return self.demo.current_state(False)
