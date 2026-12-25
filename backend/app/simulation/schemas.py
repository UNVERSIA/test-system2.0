from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class DataMode(str, Enum):
    DEMO = "DEMO"
    UPLOADED = "UPLOADED"
    LIVE = "LIVE"


class QualityStatus(str, Enum):
    ILLUSTRATIVE = "illustrative"
    PROVISIONAL = "provisional"
    VERIFIED = "verified"
    AWAITING_SOURCE = "awaiting_source"
    AWAITING_CALIBRATION = "awaiting_calibration"


class EquipmentStatus(str, Enum):
    ON = "on"
    OFF = "off"
    FAULT = "fault"
    MAINTENANCE = "maintenance"
    UNKNOWN = "unknown"


class EquipmentMode(str, Enum):
    AUTO = "auto"
    MANUAL = "manual"


class SensorConfig(BaseModel):
    id: str
    name: str
    metric: str
    unit: str
    quality_status: QualityStatus = QualityStatus.ILLUSTRATIVE


class EquipmentConfig(BaseModel):
    id: str
    name: str
    type: Literal["pump", "blower", "mixer", "reflux", "dosing", "mbr_suction", "mbr_backwash"]
    rated_power_kw: float = Field(ge=0)
    capacity: float = Field(ge=0)
    capacity_unit: str
    adjustable_parameter: str
    parameter_min: float
    parameter_max: float
    parameter_default: float
    parameter_unit: str
    relationship_status: QualityStatus = QualityStatus.AWAITING_CALIBRATION

    @model_validator(mode="after")
    def validate_range(self):
        if not self.parameter_min <= self.parameter_default <= self.parameter_max:
            raise ValueError("equipment default parameter outside configured range")
        return self


class VisualLayout(BaseModel):
    position: list[float] = Field(min_length=3, max_length=3)
    size: list[float] = Field(min_length=3, max_length=3)
    structure: Literal["channel", "building", "circular_tank", "rectangular_tank", "equipment_hall", "outlet"]
    color: str


class PortConfig(BaseModel):
    id: str
    kind: Literal["water", "sludge", "air"]


class UnitConfig(BaseModel):
    id: str
    name: str
    process_type: str
    area: str
    effective_volume_m3: float = Field(gt=0)
    design_flow_m3_d: float = Field(gt=0)
    initial_level_pct: float = Field(ge=0, le=100)
    initial_status: Literal["running", "stopped"] = "running"
    visual_layout: VisualLayout
    inlets: list[PortConfig]
    outlets: list[PortConfig]
    sensors: list[SensorConfig]
    equipment: list[EquipmentConfig]
    parameter_source: str
    data_quality_status: QualityStatus
    initial_quality: dict[str, float]
    initial_methane_mg_l: float | None = Field(ge=0)

    @model_validator(mode="after")
    def check_water_methane(self):
        if self.initial_methane_mg_l is None:
            if any(s.metric=="methane" for s in self.sensors):
                raise ValueError("Water methane sensor requires a configured demo value")
        elif not any(p.kind=="water" for p in self.inlets):
            raise ValueError("Demo water methane requires a water inlet")
        return self


class ConnectionConfig(BaseModel):
    id: str
    source_unit_id: str
    target_unit_id: str
    medium: Literal["water", "sludge", "air"]
    source_port: str
    target_port: str


class PlantConfig(BaseModel):
    plant_id: str
    plant_name: str
    data_mode: DataMode
    units: list[UnitConfig]
    connections: list[ConnectionConfig]
    sensors: list[SensorConfig] = Field(default_factory=list)
    equipment: list[EquipmentConfig] = Field(default_factory=list)
    constraints: dict[str, Any]
    visual_layout: dict[str, Any]
    simulation_parameters: dict[str, Any]
    disclaimer: str


class EquipmentState(BaseModel):
    id: str
    name: str
    type: str
    status: EquipmentStatus
    status_sampled_at: datetime | None = None
    mode: EquipmentMode
    parameter_value: float | None
    parameter_unit: str
    power_kw: float | None
    energy_kwh: float | None


class SensorState(BaseModel):
    source_tag: str | None = None
    source_row: int | None = None
    equipment_id: str | None = None
    location: str | None = None
    sampled_at: datetime | None = None
    id: str
    name: str
    metric: str
    value: float | str | None
    unit: str
    quality_status: QualityStatus
    availability: Literal["ok", "no_record", "no_sensor"] = "ok"
    quality_code: str | None = None


class UnitState(BaseModel):
    unit_id: str
    name: str
    status: Literal["running", "stopped", "blocked", "unknown"]
    level_pct: float | None
    volume_m3: float | None
    inflow_m3_d: float | None
    outflow_m3_d: float | None
    water_quality: dict[str, float | None]
    methane_mg_l: float | None
    methane_risk: Literal["normal", "attention", "high", "critical", "unknown"]
    sensors: list[SensorState]
    equipment: list[EquipmentState]
    alarms: list[str]
    data_quality_status: QualityStatus
    methane_concentration: float | None = None
    methane_unit: str | None = None
    metric_availability: dict[str, Literal["ok", "no_record", "no_sensor"]] = Field(default_factory=dict)
    process_values: dict[str, Any] = Field(default_factory=dict)


class AlarmState(BaseModel):
    id: str
    severity: Literal["info", "warning", "critical"]
    unit_id: str | None = None
    message: str
    simulation_minute: int
    recoverable_action: str
    timestamp: datetime | None = None


class PlantState(BaseModel):
    plant_id: str
    data_mode: DataMode
    simulation_minute: int
    running: bool
    speed: float
    scenario_id: str
    units: list[UnitState]
    alarms: list[AlarmState]
    total_inflow_m3_d: float | None
    total_outflow_m3_d: float | None
    total_energy_kwh: float | None
    methane_risk_counts: dict[str, int]
    disclaimer: str
    timestamp: datetime | None = None
    replay: dict[str, Any] | None = None
    events: list[AlarmState] = Field(default_factory=list)


class HistoryPoint(BaseModel):
    simulation_minute: int
    unit_id: str
    level_pct: float | None = None
    inflow_m3_d: float | None = None
    outflow_m3_d: float | None = None
    methane_mg_l: float | None = None
    methane_quality_code: str | None = None
    level_quality_code: str | None = None
    flow_quality_code: str | None = None
    cod_quality_code: str | None = None
    do_quality_code: str | None = None
    cod_mg_l: float | None = None
    do_mg_l: float | None = None
    energy_kwh: float | None = None
    timestamp: datetime | None = None


class ScenarioDefinition(BaseModel):
    scenario_id: str
    name: str
    description: str
    trigger_minute: int
    affected_units: list[str]
    expected_changes: list[str]
    recoverable_action: str
    end_condition: str
    status: QualityStatus = QualityStatus.PROVISIONAL


class FormulaRecord(BaseModel):
    formula_id: str
    name: str
    expression: str
    variables: dict[str, str]
    units: str
    scope: str
    source_type: str
    data_source: str = "示范配置或上传记录；不代表真实水厂校准数据"
    full_source: str | None = None
    source_name: str | None = None
    source_version: str | None = None
    source_locator: str | None = None
    source_url: str | None = None
    source_section: str | None = None
    trust_status: QualityStatus
    requires_plant_calibration: bool
    implementation: str
    tests: str


class SpeedRequest(BaseModel):
    speed: float = Field(ge=0.25, le=60)


class ScenarioRequest(BaseModel):
    scenario_id: str


class StepRequest(BaseModel):
    steps: int = Field(default=1, ge=1, le=120)


class EquipmentUpdateRequest(BaseModel):
    status: EquipmentStatus | None = None
    mode: EquipmentMode | None = None
    parameter_value: float | None = None


class ProcessUnitUpdateRequest(BaseModel):
    status: Literal["running", "stopped"] | None = None
    flow_m3_d: float | None = Field(default=None, ge=0)
    level_pct: float | None = Field(default=None, ge=0, le=100)
    methane_mg_l: float | None = Field(default=None, ge=0)
    temperature: float | None = None
    pH: float | None = Field(default=None, ge=0, le=14)
    energy_kwh: float | None = Field(default=None, ge=0)
    emission_kg_co2eq: float | None = Field(default=None, ge=0)
    TN_in: float | None = Field(default=None, ge=0)
    TN_out: float | None = Field(default=None, ge=0)
    COD_in: float | None = Field(default=None, ge=0)
    COD_out: float | None = Field(default=None, ge=0)
    PAC: float | None = Field(default=None, ge=0)
    PAM: float | None = Field(default=None, ge=0)
    description: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=2000)


class SnapshotRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class SnapshotRestoreRequest(BaseModel):
    snapshot_id: str


class SnapshotResponse(BaseModel):
    success: bool = True
    snapshot_id: str


class ActionResponse(BaseModel):
    success: bool = True
    state: PlantState


class UnitDetailResponse(BaseModel):
    config: UnitConfig
    state: UnitState
    history: list[HistoryPoint]
    data_mode_notice: str
