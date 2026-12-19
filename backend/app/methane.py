"""IPCC 2019 Refinement Vol. 5 Ch. 6, domestic wastewater, single pathway."""
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(prefix="/api/carbon")
B0 = 0.6
MCF = 0.03
GWP = 27.0
METHOD = {
    "id": "ipcc-2019-v5-ch6-domestic-central-aerobic-bod-v2",
    "scope": "生活污水 · 集中式好氧处理 · 单一处理途径年度估算",
    "formula": "CH₄ = (TOW − S) × B₀ × MCF − R",
    "b0_kg_ch4_per_kg_bod": B0, "mcf": MCF, "ef_kg_ch4_per_kg_bod": B0 * MCF,
    "mcf_range": [0.003, 0.09], "gwp100_non_fossil": GWP,
    "sludge_formula": "S = 原污泥干质量（t/年） × 1000 × Krem",
    "sludge_profiles": {
        "mixed": {"name": "有初沉 · 混合污泥未处理或好氧处理", "k": 0.8, "range": [0.65, 0.95]},
        "digested": {"name": "有初沉 · 混合污泥厌氧消化", "k": 1.0, "range": [0.8, 1.2]},
        "no_primary": {"name": "无独立初级处理 · 好氧厂", "k": 1.16, "range": [1.0, 1.5]},
    },
    "k_unit": "kg BOD/kg 原污泥干质量",
    "sources": [
        {"title": "IPCC 2019 修订版 · 卷 5 第 6 章 · 式 6.1、6.2 和表 6.2、6.3",
         "url": "https://www.ipcc-nggip.iges.or.jp/public/2019rf/pdf/5_Volume5/19R_V5_6_Ch06_Wastewater.pdf"},
        {"title": "IPCC 2019 · 式 6.3b、表 6.6a · 原污泥干基换算",
         "url": "https://www.ipcc-nggip.iges.or.jp/public/2019rf/pdf/5_Volume5/19R_V5_6_Ch06_Wastewater.pdf#page=27"},
        {"title": "IPCC AR6 第一工作组 · 表 7.15 · 非化石 CH₄，100 年",
         "url": "https://www.ipcc.ch/report/ar6/wg1/downloads/report/IPCC_AR6_WGI_Chapter07.pdf#page=95"},
    ],
    "limits": "不含受纳水体、独立污泥处理与其他路径。不能直接作为中国企业合规报告或现场监测值。",
}
Mass = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]


class Annual(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    year: int = Field(ge=1900, le=9999)
    evidence: str = Field(min_length=1, max_length=300)
    pathway: Literal["domestic-central-aerobic"]
    tow_kg_bod: Mass = Field(gt=0)
    recovered_kg_ch4: Mass
    non_fossil: bool


class Inventory(Annual):
    sludge_kg_bod: Mass


class DryInventory(Annual):
    sludge_profile: Literal["mixed", "digested", "no_primary"]
    raw_dry_t: Mass
    sludge_source: str = Field(min_length=1, max_length=300)
    raw_basis_confirmed: bool = Field()


@router.get("/methane-method")
def method():
    return METHOD


@router.post("/methane-inventory")
def inventory(data: Inventory | DryInventory):
    conversion = None
    if isinstance(data, DryInventory):
        if not data.raw_basis_confirmed:
            raise HTTPException(422, "请核实原污泥的干质量和计量边界")
        profile = METHOD["sludge_profiles"][data.sludge_profile]
        dry_kg = data.raw_dry_t * 1000
        removed = dry_kg * profile["k"]
        conversion = {"profile": profile, "dry_kg": dry_kg, "sensitivity": []}
        for k in profile["range"]:
            sludge = dry_kg * k
            estimate = (data.tow_kg_bod - sludge) * METHOD["ef_kg_ch4_per_kg_bod"] - data.recovered_kg_ch4
            reason = ("S 超过输入负荷" if sludge > data.tow_kg_bod else
                      "回收量超过估算产生量" if estimate < 0 else None)
            conversion["sensitivity"].append({"k": k, "net_kg_ch4": None if reason else estimate, "reason": reason})
    else:
        removed = data.sludge_kg_bod
    available = data.tow_kg_bod - removed
    if available < 0:
        raise HTTPException(422, "污泥带走的 BOD 超过该途径年输入量，请复核单位与边界")
    gross = available * METHOD["ef_kg_ch4_per_kg_bod"]
    net = gross - data.recovered_kg_ch4
    if net < 0:
        raise HTTPException(422, "回收或火炬量超过估算产生量，请复核工艺路径和计量边界")
    return {"method": METHOD, "sludge_kg_bod": removed, "conversion": conversion, "inputs": data.model_dump(), "available_kg_bod": available,
            "gross_kg_ch4": gross, "net_kg_ch4": net,
            "kg_co2e": net * GWP if data.non_fossil else None}
