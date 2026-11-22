from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .schemas import AlarmState, EquipmentState, PlantConfig, UnitState


LEGACY_DEFAULTS = {
    "粗格栅": (1500.0, 450.0), "提升泵房": (3500.0, 1050.0),
    "细格栅": (800.0, 240.0), "曝气沉砂池": (1200.0, 360.0),
    "膜格栅": (1000.0, 300.0), "厌氧池": (3000.0, 1200.0),
    "缺氧池": (3500.0, 1500.0), "好氧池": (5000.0, 1800.0),
    "MBR膜池": (4000.0, 1200.0), "污泥处理车间": (2000.0, 800.0),
    "DF系统": (2500.0, 1000.0), "催化氧化": (1800.0, 700.0),
    "鼓风机房": (2500.0, 900.0), "消毒接触池": (1000.0, 400.0),
    "除臭系统": (1800.0, 600.0), "出水区域": (0.0, 0.0),
}


@dataclass
class MutableSimulationState:
    config: PlantConfig
    simulation_minute: int = 0
    running: bool = False
    speed: float = 1.0
    scenario_id: str = "normal"
    units: dict[str, UnitState] = field(default_factory=dict)
    alarms: list[AlarmState] = field(default_factory=list)
    history: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    snapshots: dict[str, dict[str, Any]] = field(default_factory=dict)
    total_energy_kwh: float = 0.0
    last_wall_time: float | None = None


def initial_units(config: PlantConfig) -> dict[str, UnitState]:
    result: dict[str, UnitState] = {}
    for unit in config.units:
        equipment = [
            EquipmentState(
                id=item.id,
                name=item.name,
                type=item.type,
                status="on" if unit.initial_status == "running" else "off",
                mode="auto",
                parameter_value=item.parameter_default,
                parameter_unit=item.parameter_unit,
                power_kw=0,
                energy_kwh=0,
            )
            for item in unit.equipment
        ]
        energy, emission = LEGACY_DEFAULTS.get(unit.name, (0.0, 0.0))
        result[unit.id] = UnitState(
            unit_id=unit.id,
            name=unit.name,
            status=unit.initial_status,
            level_pct=unit.initial_level_pct,
            volume_m3=unit.effective_volume_m3 * unit.initial_level_pct / 100,
            inflow_m3_d=0,
            outflow_m3_d=0,
            water_quality=dict(unit.initial_quality),
            methane_mg_l=unit.initial_methane_mg_l,
            methane_risk="normal",
            sensors=[],
            equipment=equipment,
            alarms=[],
            data_quality_status=unit.data_quality_status,
            process_values={
                "energy_kwh": energy,
                "emission_kg_co2eq": emission,
                "description": "",
                "notes": "",
                "source": "原系统示范参数，非真实水厂测值",
            },
        )
    return result
