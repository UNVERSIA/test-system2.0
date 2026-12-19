from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


class UnitConversionError(ValueError):
    pass


@dataclass(frozen=True)
class UnitRule:
    dimension: str
    standard_unit: str
    factors: dict[str, float]
    offsets: dict[str, float] | None = None


def _factors(**items: float) -> dict[str, float]:
    return items


RULES: dict[str, UnitRule] = {
    "flow": UnitRule("water_flow", "m³/d", _factors(**{"m³/d": 1, "m3/d": 1, "m³/h": 24, "m3/h": 24, "L/s": 86.4, "l/s": 86.4})),
    "reflux_flow": UnitRule("water_flow", "m³/d", _factors(**{"m³/d": 1, "m3/d": 1, "m³/h": 24, "m3/h": 24, "L/s": 86.4})),
    "pump_flow": UnitRule("water_flow", "m³/d", _factors(**{"m³/d": 1, "m3/d": 1, "m³/h": 24, "m3/h": 24, "L/s": 86.4})),
    "level": UnitRule("level", "%", _factors(**{"%": 1, "percent": 1})),
    "DO": UnitRule("concentration", "mg/L", _factors(**{"mg/L": 1, "g/L": 1000, "µg/L": 0.001, "ug/L": 0.001})),
    "COD": UnitRule("concentration", "mg/L", _factors(**{"mg/L": 1, "g/L": 1000, "µg/L": 0.001, "ug/L": 0.001})),
    "NH3N": UnitRule("concentration", "mg/L", _factors(**{"mg/L": 1, "g/L": 1000, "µg/L": 0.001, "ug/L": 0.001})),
    "TN": UnitRule("concentration", "mg/L", _factors(**{"mg/L": 1, "g/L": 1000, "µg/L": 0.001, "ug/L": 0.001})),
    "TP": UnitRule("concentration", "mg/L", _factors(**{"mg/L": 1, "g/L": 1000, "µg/L": 0.001, "ug/L": 0.001})),
    "SS": UnitRule("concentration", "mg/L", _factors(**{"mg/L": 1, "g/L": 1000, "µg/L": 0.001, "ug/L": 0.001})),
    "methane": UnitRule("dissolved_methane", "mg/L", _factors(**{"mg/L": 1, "g/L": 1000, "µg/L": 0.001, "ug/L": 0.001})),
    "ch4_concentration": UnitRule("gas_concentration", "%vol", _factors(**{"%vol": 1, "%": 1, "ppm": 0.0001})),
    "pH": UnitRule("dimensionless", "pH", _factors(**{"pH": 1, "-": 1, "": 1})),
    "ORP": UnitRule("electrical_potential", "mV", _factors(**{"mV": 1, "V": 1000})),
    "temperature": UnitRule("temperature", "°C", _factors(**{"°C": 1, "C": 1, "℃": 1, "K": 1, "°F": 5 / 9})),
    "gas_temperature": UnitRule("temperature", "°C", _factors(**{"°C": 1, "C": 1, "℃": 1, "K": 1, "°F": 5 / 9})),
    "gas_flow": UnitRule("gas_flow", "m³/h", _factors(**{"m³/h": 1, "m3/h": 1, "m³/d": 1 / 24, "m3/d": 1 / 24, "L/s": 3.6})),
    "ventilation_flow": UnitRule("gas_flow", "m³/h", _factors(**{"m³/h": 1, "m3/h": 1, "m³/d": 1 / 24, "m3/d": 1 / 24, "L/s": 3.6})),
    "blower_airflow": UnitRule("gas_flow", "m³/h", _factors(**{"m³/h": 1, "m3/h": 1, "m³/d": 1 / 24, "m3/d": 1 / 24, "L/s": 3.6})),
    "gas_pressure": UnitRule("pressure", "kPa", _factors(**{"kPa": 1, "Pa": 0.001, "MPa": 1000, "bar": 100})),
    "blower_frequency": UnitRule("frequency", "Hz", _factors(Hz=1)),
    "pump_frequency": UnitRule("frequency", "Hz", _factors(Hz=1)),
    "blower_power": UnitRule("power", "kW", _factors(kW=1, W=0.001, MW=1000)),
    "pump_power": UnitRule("power", "kW", _factors(kW=1, W=0.001, MW=1000)),
    "dosing": UnitRule("mass_flow", "kg/d", _factors(**{"kg/d": 1, "kg/h": 24, "g/h": 0.024})),
    "sludge_wasting": UnitRule("water_flow", "m³/d", _factors(**{"m³/d": 1, "m3/d": 1, "m³/h": 24, "m3/h": 24})),
}

STATUS_TAGS = {"blower_status", "pump_status", "equipment_status", "quality_code"}
NUMERIC_TAGS = set(RULES)


def normalize_unit(unit: Any) -> str:
    if unit is None:
        return ""
    return str(unit).strip().replace(" ", "").replace("³", "³")


def convert_value(tag: str, value: Any, source_unit: Any = None) -> tuple[float | None, str | None, str]:
    """Convert one numeric value through the single controlled unit registry.

    Empty values stay empty. Incompatible or dimensionless-but-required units
    raise UnitConversionError; callers quarantine rather than silently guess.
    """
    if value is None or (isinstance(value, float) and math.isnan(value)) or (isinstance(value, str) and not value.strip()):
        rule = RULES.get(tag)
        return None, rule.standard_unit if rule else None, "missing_preserved"
    if tag in STATUS_TAGS:
        return None, None, "status_preserved"
    rule = RULES.get(tag)
    if rule is None:
        raise UnitConversionError(f"未登记标准单位：{tag}")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise UnitConversionError(f"非数值：{value!r}") from exc
    if not math.isfinite(numeric):
        raise UnitConversionError("数值必须为有限数")
    unit = normalize_unit(source_unit) or rule.standard_unit
    if rule.dimension == "gas_flow" and unit in {"Nm³/h", "Nm3/h"}:
        return numeric, "Nm³/h", "standard_volume_preserved"
    if unit not in rule.factors:
        raise UnitConversionError(f"{tag} 的单位 {unit!r} 不能转换为 {rule.standard_unit}")
    converted = numeric * rule.factors[unit]
    if tag in {"temperature", "gas_temperature"}:
        if unit == "K":
            converted = numeric - 273.15
        elif unit == "°F":
            converted = (numeric - 32) * 5 / 9
    method = "identity" if converted == numeric else f"{unit}->{rule.standard_unit}"
    return converted, rule.standard_unit, method


def expected_unit(tag: str) -> str | None:
    rule = RULES.get(tag)
    return rule.standard_unit if rule else None
