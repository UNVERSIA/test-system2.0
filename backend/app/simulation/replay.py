from __future__ import annotations

import copy
import hashlib
import json
from bisect import bisect_right
from collections import defaultdict, deque
from itertools import islice
from app.data_ingestion.archive import save_bookmark
from app.data_ingestion.schemas import ImportManifest
import threading
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from app.data_ingestion.schemas import NormalizedRecord, QualityReport, ReplaySessionResponse

from .methane import risk_level
from .schemas import (
    AlarmState, DataMode, EquipmentState, EquipmentStatus, HistoryPoint,
    PlantConfig, PlantState, QualityStatus, SensorState, UnitDetailResponse, UnitState,
)


WATER_TAGS = {"DO", "ORP", "pH", "temperature", "COD", "NH3N", "TN", "TP", "SS"}
DISPLAY_TAGS = ["flow", "level", *WATER_TAGS, "methane", "ch4_concentration", "gas_flow", "ventilation_flow", "gas_temperature", "gas_pressure"]
TAG_NAMES = {
    "flow": "流量", "level": "液位", "DO": "溶解氧", "ORP": "ORP", "pH": "pH", "temperature": "温度",
    "COD": "COD", "NH3N": "氨氮", "TN": "TN", "TP": "TP", "SS": "SS", "methane": "甲烷",
    "ch4_concentration": "TDLAS甲烷浓度", "gas_flow": "气体流量", "ventilation_flow": "通风流量",
    "gas_temperature": "气体温度", "gas_pressure": "气体压力", "blower_status": "风机状态",
    "blower_frequency": "风机频率", "blower_power": "风机功率", "blower_airflow": "风机风量",
    "pump_status": "泵状态", "pump_frequency": "泵频率", "pump_power": "泵功率", "pump_flow": "泵流量",
    "reflux_flow": "回流量", "dosing": "加药量", "sludge_wasting": "污泥排放量",
}


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    return value


class ReplayEngine:
    """Offline uploaded-data player. No DEMO state is read or used as a fallback."""

    def __init__(self, config: PlantConfig, import_id: str, records: list[NormalizedRecord], report: QualityReport, start: datetime | None = None, end: datetime | None = None):
        self._lock = threading.RLock()
        self.batch: ImportManifest | None = None
        self._saved_index = None
        self._save_failed = False
        self.config = config
        self.import_id = import_id
        self.session_id = uuid.uuid4().hex[:16]
        self.report = report
        start, end = _aware(start), _aware(end)
        filtered = [item for item in records if (start is None or item.timestamp >= start) and (end is None or item.timestamp <= end)]
        if not filtered:
            raise ValueError("所选时间范围内没有标准化记录")
        self.records = sorted(filtered, key=lambda item: (item.timestamp, item.source_row, item.unit_id, item.standard_tag))
        self.timestamps = sorted({item.timestamp for item in self.records})
        self._by_timestamp: dict[datetime, list[NormalizedRecord]] = {}
        for item in self.records:
            self._by_timestamp.setdefault(item.timestamp, []).append(item)
        self.range_start, self.range_end = self.timestamps[0], self.timestamps[-1]
        self.anomaly_timestamps = [item for item in report.replay_anomaly_timestamps if self.range_start <= item <= self.range_end]
        self._points = defaultdict(set)
        self._sensor_ids = {}
        self._samples = defaultdict(list)
        self._tags_by_unit: dict[str, set[str]] = {unit.id: set() for unit in config.units}
        for item in self.records:
            if item.unit_id not in self._tags_by_unit:
                raise ValueError(f"标准化记录包含配置外工艺单元：{item.unit_id}")
            key = item.point_key
            if key not in self._sensor_ids:
                encoded = json.dumps(key, ensure_ascii=False).encode("utf-8")
                self._sensor_ids[key] = "upload:" + hashlib.sha256(encoded).hexdigest()[:24]
            self._samples[self._sensor_ids[key]].append(item)
            self._points[item.unit_id, item.standard_tag].add(key)
            self._tags_by_unit[item.unit_id].add(item.standard_tag)
        self.index = 0
        self.running = False
        self.speed = 1.0
        self.last_wall_time: float | None = None
        self.units: dict[str, UnitState] = {}
        self.alarms: list[AlarmState] = []
        self.events: list[AlarmState] = []
        self._latest: dict[tuple[str, ...], NormalizedRecord] = {}
        self.history_by_unit: dict[str, deque[HistoryPoint]] = {}
        self._rebuild(0)

    def _blank_units(self) -> dict[str, UnitState]:
        result: dict[str, UnitState] = {}
        for unit in self.config.units:
            equipment = [EquipmentState(id=item.id, name=item.name, type=item.type, status=EquipmentStatus.UNKNOWN, mode="manual", parameter_value=None, parameter_unit=item.parameter_unit, power_kw=None, energy_kwh=None) for item in unit.equipment]
            availability = {tag: "no_record" if tag in self._tags_by_unit[unit.id] else "no_sensor" for tag in DISPLAY_TAGS}
            result[unit.id] = UnitState(
                unit_id=unit.id, name=unit.name, status="unknown", level_pct=None, volume_m3=None,
                inflow_m3_d=None, outflow_m3_d=None, water_quality={}, methane_mg_l=None,
                methane_risk="unknown", sensors=[], equipment=equipment, alarms=[],
                data_quality_status=QualityStatus.PROVISIONAL, metric_availability=availability,
            )
        return result

    @property
    def simulation_minute(self) -> int:
        return int((self.timestamps[self.index] - self.range_start).total_seconds() // 60)

    def _apply(self, item: NormalizedRecord) -> None:
        unit = self.units[item.unit_id]
        self._latest[item.point_key] = item
        multiple = len(self._points[item.unit_id, item.standard_tag]) > 1
        if multiple and not item.standard_tag.startswith(("blower_", "pump_", "equipment_")):
            return
        value: float | str | None = item.status_value if item.status_value is not None else item.value
        if multiple and not item.equipment_id:
            return
        unit.process_values[item.standard_tag] = None if multiple else value
        unit.metric_availability[item.standard_tag] = "ok" if value is not None else "no_record"
        if item.standard_tag == "flow":
            unit.outflow_m3_d = item.value
            if item.unit_id == "coarse_screen":
                unit.inflow_m3_d = item.value
        elif item.standard_tag == "level":
            unit.level_pct = item.value
        elif item.standard_tag in WATER_TAGS:
            unit.water_quality[item.standard_tag] = item.value
        elif item.standard_tag == "methane":
            unit.methane_mg_l = item.value
        elif item.standard_tag == "ch4_concentration":
            unit.methane_concentration = item.value
            unit.methane_unit = item.unit
        parameter_tags = {"blower_frequency": "blower", "pump_frequency": "pump"}
        if item.standard_tag in parameter_tags:
            for equipment in unit.equipment:
                if equipment.type == parameter_tags[item.standard_tag] and (not item.equipment_id or equipment.id == item.equipment_id):
                    equipment.parameter_value = item.value
        if item.standard_tag in {"blower_power", "pump_power"}:
            target_type = "blower" if item.standard_tag == "blower_power" else "pump"
            for equipment in unit.equipment:
                if equipment.type == target_type and (not item.equipment_id or equipment.id == item.equipment_id):
                    equipment.power_kw = item.value

    def _equipment_changes(self, timestamp: datetime) -> list[AlarmState]:
        """Resolve a whole frame before emitting transitions. Keep unresolved faults open."""
        changes = []
        grouped = defaultdict(list)
        types = {"blower_status": "blower", "pump_status": "pump", "equipment_status": None}
        for row in self._by_timestamp[timestamp]:
            if row.standard_tag not in types:
                continue
            target = types[row.standard_tag]
            candidates = [e for e in self.units[row.unit_id].equipment
                          if (not target or e.type == target)
                          and (not row.equipment_id or e.id == row.equipment_id)]
            if len(candidates) != 1:
                changes.append(AlarmState(
                    id=f"unbound:{self._sensor_ids[row.point_key]}", severity="warning",
                    unit_id=row.unit_id, timestamp=timestamp, simulation_minute=self.simulation_minute,
                    message=f"第 {row.source_row} 行设备状态无法唯一定位",
                    recoverable_action="核对设备编号、工艺单元和仪表类型，原值保留在测点历史",
                ))
                continue
            grouped[row.unit_id, candidates[0].id].append(row)

        for key, rows in grouped.items():
            unit_id, equipment_id = key
            unit = self.units[unit_id]
            device = next(e for e in unit.equipment if e.id == equipment_id)
            device.status_sampled_at = timestamp
            values = {r.status_value for r in rows}
            usable = len(values) == 1 and all(r.quality_code.strip().upper() == "GOOD" for r in rows)
            try:
                status = EquipmentStatus(rows[0].status_value) if usable else EquipmentStatus.UNKNOWN
            except ValueError:
                status = EquipmentStatus.UNKNOWN
            device.status = status
            if len(unit.equipment) == 1:
                unit.status = {EquipmentStatus.ON: "running", EquipmentStatus.OFF: "stopped"}.get(status, "unknown")
            previous = self._open_equipment.get(key)
            if status == EquipmentStatus.UNKNOWN:
                if len(values) > 1:
                    changes.append(AlarmState(
                        id=f"conflict:{equipment_id}", severity="warning", unit_id=unit_id,
                        timestamp=timestamp, simulation_minute=self.simulation_minute,
                        message=f"{device.name}同一时刻状态冲突", recoverable_action="逐位号核对，不能据此解除异常",
                    ))
                continue
            if previous and previous[0] == status:
                continue
            if status in {EquipmentStatus.FAULT, EquipmentStatus.MAINTENANCE}:
                fault = status == EquipmentStatus.FAULT
                event = AlarmState(
                    id=f"equipment:{equipment_id}", severity="critical" if fault else "warning",
                    unit_id=unit_id, timestamp=timestamp, simulation_minute=self.simulation_minute,
                    message=device.name + (" · 故障" if fault else " · 维护"),
                    recoverable_action="核查原始 SCADA 与现场设备",
                )
                self._open_equipment[key] = (status, event)
                changes.append(event)
            elif previous:
                del self._open_equipment[key]
                changes.append(AlarmState(
                    id=f"equipment-end:{equipment_id}", severity="info", unit_id=unit_id,
                    timestamp=timestamp, simulation_minute=self.simulation_minute,
                    message=device.name + (" · 转为运行" if status == EquipmentStatus.ON else " · 转为停机"),
                    recoverable_action="仅记录上传状态变化，维修结果需现场确认",
                ))
        return changes

    def _refresh_sensors_and_alarms(self, timestamp: datetime) -> None:
        alarms: list[AlarmState] = []
        for unit in self.units.values():
            unit.methane_risk = "unknown"
            sensors: list[SensorState] = []
            for tag in sorted(self._tags_by_unit[unit.unit_id]):
                keys = sorted(self._points[unit.unit_id, tag])
                for key in keys:
                    _, _, equipment, location, source = key
                    item = self._latest.get(key)
                    value = None if item is None else (item.status_value if item.status_value is not None else item.value)
                    label = " · ".join(filter(None, [TAG_NAMES.get(tag, tag), equipment, location, source]))
                    sensor_id = self._sensor_ids[key]
                    sensors.append(SensorState(
                        id=sensor_id, name=label, metric=tag, value=value,
                        equipment_id=equipment or None, location=location or None, source_tag=source or None,
                        sampled_at=item.timestamp if item else None, source_row=item.source_row if item else None,
                        unit=(item.unit or "") if item else "", quality_status=QualityStatus.PROVISIONAL,
                        availability="ok" if value is not None else "no_record",
                        quality_code=item.quality_code if item else "UNKNOWN",
                    ))
                    if not item or item.timestamp != timestamp:
                        continue
                    if item.quality_code.strip().upper() in {"BAD", "INVALID", "FAULT"}:
                        alarms.append(AlarmState(id=f"quality:{sensor_id}", severity="warning", unit_id=unit.unit_id,
                            message=f"{unit.name}{label}质量码为{item.quality_code}", simulation_minute=self.simulation_minute,
                            timestamp=timestamp, recoverable_action="核查原始质量码与仪表记录，系统未删除该值"))
                    if tag != "methane" or item.value is None or item.quality_code.strip().upper() != "GOOD":
                        continue
                    if len(keys) == 1:
                        unit.methane_risk = risk_level(item.value)
                    elif risk_level(item.value) in {"high", "critical"}:
                        alarms.append(AlarmState(id=f"methane:{sensor_id}", severity=risk_level(item.value) if risk_level(item.value) == "critical" else "warning",
                            unit_id=unit.unit_id, message=f"{unit.name}{label}上传记录为{item.value:.2f} mg/L",
                            simulation_minute=self.simulation_minute, timestamp=timestamp,
                            recoverable_action="核查对应仪表，示范阈值不用于合规判断"))
            unit.sensors = sensors
            unit.alarms = []
            if unit.methane_risk in {"high", "critical"}:
                unit.alarms.append("甲烷浓度异常")
                alarms.append(AlarmState(id=f"methane:{unit.unit_id}", severity="critical" if unit.methane_risk == "critical" else "warning", unit_id=unit.unit_id, message=f"{unit.name}甲烷上传记录为{unit.methane_mg_l:.2f} mg/L", simulation_minute=self.simulation_minute, timestamp=timestamp, recoverable_action="现场核查；风险阈值仍为awaiting_source，不用于合规判断"))
        changes = self._equipment_changes(timestamp)
        self.events.extend(copy.deepcopy(alarms + changes))
        for (unit_id, _), (_, event) in self._open_equipment.items():
            self.units[unit_id].alarms.append(event.message)
            alarms.append(event)
        self.alarms = alarms
        self.events = self.events[-500:]

    def _record_history(self, timestamp: datetime) -> None:
        for unit_id, unit in self.units.items():
            # Snapshot fields may be held. Only unique, same-frame samples belong in history.
            current = {
                sensor.metric: sensor.quality_code for sensor in unit.sensors
                if sensor.sampled_at == timestamp and len(self._points[unit_id, sensor.metric]) == 1
            }
            point = HistoryPoint(
                simulation_minute=self.simulation_minute, unit_id=unit_id, timestamp=timestamp,
                level_pct=unit.level_pct if "level" in current else None,
                level_quality_code=current.get("level"),
                inflow_m3_d=unit.inflow_m3_d if "flow" in current else None,
                outflow_m3_d=unit.outflow_m3_d if "flow" in current else None,
                flow_quality_code=current.get("flow"),
                methane_mg_l=unit.methane_mg_l if "methane" in current else None,
                methane_quality_code=current.get("methane"),
                cod_mg_l=unit.water_quality.get("COD") if "COD" in current else None,
                cod_quality_code=current.get("COD"),
                do_mg_l=unit.water_quality.get("DO") if "DO" in current else None,
                do_quality_code=current.get("DO"),
            )
            self.history_by_unit[unit_id].append(point)

    def _rebuild(self, index: int) -> None:
        target = max(0, min(index, len(self.timestamps) - 1))
        if self.units and target >= self.index:
            self._advance_frames(self.index + 1, target)
            return
        self.units = self._blank_units()
        self.alarms = []
        self.events = []
        self._open_equipment: dict[tuple[str, str], tuple[EquipmentStatus, AlarmState]] = {}
        self._latest = {}
        self.history_by_unit = {unit.id: deque(maxlen=1000) for unit in self.config.units}
        self._advance_frames(0, target)

    def _advance_frames(self, start: int, target: int) -> None:
        for position in range(start, target + 1):
            timestamp = self.timestamps[position]
            self.index = position
            for item in self._by_timestamp[timestamp]:
                self._apply(item)
            self._refresh_sensors_and_alarms(timestamp)
            self._record_history(timestamp)

    def _advance_realtime(self) -> None:
        if not self.running:
            return
        now = time.monotonic()
        if self.last_wall_time is None:
            self.last_wall_time = now
            return
        steps = int((now - self.last_wall_time) * self.speed)
        if steps <= 0:
            return
        target = min(self.index + steps, len(self.timestamps) - 1)
        self._rebuild(target)
        self.last_wall_time += steps / self.speed
        if self.index >= len(self.timestamps) - 1:
            self.running = False
            self.last_wall_time = None

    def _current_flow(self, unit_id: str) -> float | None:
        point = self.history_by_unit[unit_id][-1]
        if (point.flow_quality_code or "").strip().upper() != "GOOD":
            return None
        return point.outflow_m3_d

    def current_state(self, advance_clock: bool = True) -> PlantState:
        with self._lock:
            if advance_clock:
                self._advance_realtime()
            timestamp = self.timestamps[self.index]
            if self.batch and self.batch.revision and self._saved_index != self.index:
                try:
                    save_bookmark(self.batch, self.range_start, self.range_end, timestamp)
                    self._saved_index = self.index
                    self._save_failed = False
                except (OSError, ValueError, KeyError):
                    self._save_failed = True
            counts = {name: 0 for name in ("normal", "attention", "high", "critical", "unknown")}
            for unit in self.units.values():
                counts[unit.methane_risk] += 1
            energies = [item.energy_kwh for unit in self.units.values() for item in unit.equipment if item.energy_kwh is not None]
            return PlantState(
                plant_id=self.config.plant_id, data_mode=DataMode.UPLOADED,
                simulation_minute=self.simulation_minute, running=self.running, speed=self.speed,
                scenario_id="uploaded_replay", units=copy.deepcopy(list(self.units.values())),
                alarms=copy.deepcopy(self.alarms), total_inflow_m3_d=self._current_flow("coarse_screen"),
                total_outflow_m3_d=self._current_flow("effluent_area"),
                total_energy_kwh=sum(energies) if energies else None,
                methane_risk_counts=counts,
                disclaimer="UPLOADED离线回放：仅显示上传记录；缺失指标不补零、不混入DEMO值，不代表实时运行",
                timestamp=timestamp,
                replay={"site": self.batch.site if self.batch else "未分配",
                        "progress_saved": self._saved_index == self.index and not self._save_failed,
                        "session_id": self.session_id, "import_id": self.import_id, "start": self.range_start, "end": self.range_end, "index": self.index, "total_timestamps": len(self.timestamps), "anomaly_timestamps": self.anomaly_timestamps, "quality_grade": self.report.grade},
                events=copy.deepcopy(self.events[-100:]),
            )

    def start(self) -> PlantState:
        with self._lock:
            if self.index >= len(self.timestamps) - 1:
                self._rebuild(0)
            self.running = True
            self.last_wall_time = time.monotonic()
            return self.current_state(False)

    def pause(self) -> PlantState:
        with self._lock:
            self._advance_realtime()
            self.running = False
            self.last_wall_time = None
            return self.current_state(False)

    def step(self, steps: int = 1) -> PlantState:
        with self._lock:
            self._rebuild(self.index + steps)
            self.last_wall_time = time.monotonic() if self.running else None
            return self.current_state(False)

    def reset(self) -> PlantState:
        with self._lock:
            self.running = False
            self.last_wall_time = None
            self._rebuild(0)
            return self.current_state(False)

    def set_speed(self, speed: float) -> PlantState:
        with self._lock:
            self._advance_realtime()
            self.speed = speed
            self.last_wall_time = time.monotonic() if self.running else None
            return self.current_state(False)

    def seek(self, timestamp: datetime | None = None, index: int | None = None) -> PlantState:
        with self._lock:
            if index is None:
                if timestamp is None:
                    raise ValueError("跳转必须提供时间戳或索引")
                timestamp = _aware(timestamp)
                index = min(range(len(self.timestamps)), key=lambda position: abs((self.timestamps[position] - timestamp).total_seconds()))
            self._rebuild(index)
            self.last_wall_time = time.monotonic() if self.running else None
            return self.current_state(False)

    def point_history(self, session_id: str, sensor_id: str, limit: int = 120):
        """Return original samples up to this replay frame, without forward fill."""
        with self._lock:
            if session_id != self.session_id:
                raise ValueError("回放批次已切换，请刷新测点档案")
            if sensor_id not in self._samples:
                raise KeyError("测点不在当前回放范围")
            samples = self._samples[sensor_id]
            now = self.timestamps[self.index]
            stop = bisect_right(samples, now, key=lambda item: item.timestamp)
            rows = samples[max(0, stop - limit):stop]
            return {
                "session_id": session_id, "sensor_id": sensor_id, "import_id": self.import_id,
                "unit_id": samples[0].unit_id, "metric": samples[0].standard_tag,
                "as_of": now, "sample_count": stop,
                "records": [row.model_dump(include={
                    "timestamp", "source_row", "source_tag", "quality_code", "value",
                    "unit", "source_unit", "status_value", "original_value",
                }) for row in rows],
            }

    def history(self, unit_id: str, limit: int = 240) -> list[HistoryPoint]:
        if unit_id not in self.history_by_unit:
            raise KeyError(unit_id)
        with self._lock:
            recent = list(islice(reversed(self.history_by_unit[unit_id]), limit))
            return copy.deepcopy(recent[::-1])

    def unit_detail(self, unit_id: str) -> UnitDetailResponse:
        config = next((item for item in self.config.units if item.id == unit_id), None)
        if not config:
            raise KeyError(unit_id)
        return UnitDetailResponse(config=config, state=copy.deepcopy(self.units[unit_id]), history=self.history(unit_id, 120), data_mode_notice="UPLOADED离线回放；空值表示无测点或无记录，不使用DEMO初值")

    def session_info(self) -> ReplaySessionResponse:
        return ReplaySessionResponse(session_id=self.session_id, import_id=self.import_id, start=self.range_start, end=self.range_end, record_timestamps=len(self.timestamps), anomaly_timestamps=self.anomaly_timestamps)
