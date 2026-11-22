from __future__ import annotations

import ast
import math
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from optimization_engine import OptimizationEngine


class AnalysisRequest(BaseModel):
    records: list[dict[str, Any]] = Field(default_factory=list)
    target_reduction: float = Field(default=0.1, ge=0, le=0.9)
    scenario: dict[str, float] = Field(default_factory=dict)
    sensitivity_parameter: str = "电耗(kWh)"


class FormulaRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    expression: str = Field(min_length=1, max_length=500)
    variables: dict[str, float]


def create_extended_router(
    calculator,
    factor_db,
    coze_api,
    chat_history: list[dict[str, str]],
    clean: Callable[[Any], Any],
    frame: Callable[[list[dict[str, Any]]], pd.DataFrame],
    records: Callable[[pd.DataFrame], list[dict[str, Any]]],
) -> APIRouter:
    router = APIRouter(prefix="/api")
    root = Path(__file__).resolve().parents[2]
    saved_formulas: dict[str, str] = {}
    formula_results: list[dict[str, Any]] = []

    @router.post("/optimization/analyze")
    def optimization_analyze(payload: AnalysisRequest):
        df = frame(payload.records)
        if df.empty:
            raise HTTPException(422, "请先上传运行数据或生成模拟数据")
        try:
            engine = OptimizationEngine(calculator)
            parameter_result = engine.optimize_parameters(df.copy())
            scenario_input = {
                "电耗(kWh)": payload.scenario.get("aeration_adjust", 0) / 100,
                "PAC投加量(kg)": payload.scenario.get("pac_adjust", 0) / 100,
                "PAM投加量(kg)": payload.scenario.get("pam_adjust", 0) / 100,
                "次氯酸钠投加量(kg)": payload.scenario.get("naclo_adjust", 0) / 100,
            }
            scenario_result = engine.simulate_scenario(df.copy(), scenario_input)
            sensitivity = engine.sensitivity_analysis(df.copy(), payload.sensitivity_parameter)
            return clean({
                "strategy_comparison": calculator.optimize_parameters(df.copy(), payload.target_reduction),
                "parameter_optimization": parameter_result,
                "scenario": scenario_result,
                "sensitivity": records(sensitivity),
                "sensitivity_parameter": payload.sensitivity_parameter,
                "adjustments": calculator.generate_process_adjustments(df.copy()),
                "engineering_measures": engine.map_to_engineering_measures(payload.scenario),
            })
        except Exception as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post("/factors/refresh-electricity")
    def refresh_electricity():
        if factor_db.is_fallback:
            raise HTTPException(503, "因子数据库处于回退模式，不能更新")
        value, year = factor_db.fetch_latest_electricity_factor("中国")
        if value is None or year is None:
            raise HTTPException(503, "原模块未能生成电力因子，请手动输入权威来源数据")
        factor_db.update_factor(
            factor_type="电力", factor_value=float(value), unit="kgCO2/kWh", region="中国",
            effective_date=f"{year}-01-01", expiry_date=f"{year}-12-31",
            data_source="原模块趋势估算（非实时官方抓取）", description=f"{year}年电力因子估算值",
            change_reason="通过全局设置更新",
        )
        calculator.update_electricity_factor(year)
        return {"updated": True, "factor_value": value, "year": year, "mode": "module_estimate", "message": "已按原模块趋势规则更新；该值不是实时官方抓取结果"}

    @router.post("/factors/reset")
    def reset_factors():
        if factor_db.is_fallback:
            raise HTTPException(503, "因子数据库处于回退模式，不能重置")
        factor_db.refresh_factors()
        calculator.update_electricity_factor()
        target = root / "work" / "factors.csv"
        target.parent.mkdir(parents=True, exist_ok=True)
        return {"reset": True, "records": records(factor_db.export_factors(str(target), format="csv"))}

    def evaluate_node(node: ast.AST, variables: dict[str, float]) -> float:
        functions = {
            "sqrt": math.sqrt, "log": math.log, "log10": math.log10, "exp": math.exp,
            "sin": math.sin, "cos": math.cos, "tan": math.tan, "abs": abs,
            "min": min, "max": max, "pow": pow,
        }
        operators = {
            ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b,
            ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b,
            ast.Pow: lambda a, b: a ** b, ast.Mod: lambda a, b: a % b,
        }
        unary = {ast.UAdd: lambda a: a, ast.USub: lambda a: -a}
        if isinstance(node, ast.Expression):
            return evaluate_node(node.body, variables)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in variables:
                return float(variables[node.id])
            if node.id in {"pi", "e"}:
                return float(getattr(math, node.id))
            raise ValueError(f"未知变量：{node.id}")
        if isinstance(node, ast.BinOp) and type(node.op) in operators:
            return float(operators[type(node.op)](evaluate_node(node.left, variables), evaluate_node(node.right, variables)))
        if isinstance(node, ast.UnaryOp) and type(node.op) in unary:
            return float(unary[type(node.op)](evaluate_node(node.operand, variables)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in functions:
            if node.keywords:
                raise ValueError("公式函数不支持关键字参数")
            return float(functions[node.func.id](*[evaluate_node(arg, variables) for arg in node.args]))
        raise ValueError("公式仅支持数值、白名单变量、数学运算符和数学函数")

    @router.post("/formulas/evaluate")
    def formula_evaluate(payload: FormulaRequest):
        try:
            tree = ast.parse(payload.expression, mode="eval")
            result = evaluate_node(tree, payload.variables)
            if not math.isfinite(result):
                raise ValueError("计算结果不是有限数值")
        except Exception as exc:
            raise HTTPException(422, f"公式计算错误：{exc}") from exc
        saved_formulas[payload.name] = payload.expression
        item = {
            "name": payload.name, "expression": payload.expression, "result": result,
            "variables": payload.variables, "calculated_at": datetime.now().isoformat(),
        }
        formula_results.append(item)
        return {"saved": True, "result": item, "formulas": saved_formulas, "history": formula_results}

    @router.get("/formulas/history")
    def formula_history():
        return {"formulas": saved_formulas, "history": formula_results}

    @router.post("/chat/test")
    def chat_test():
        if not (os.getenv("COZE_AGENT_TOKEN") and os.getenv("COZE_PROJECT_ID")):
            return {"connected": False, "message": "智能体服务尚未配置，请在本地环境变量中配置"}
        if coze_api is None:
            return {"connected": False, "message": "CozeAPI 模块不可用，请检查原模块文件"}
        try:
            result = coze_api().chat("你好，请简短回复连接正常。")
            return {"connected": bool(result.get("success")), "message": result.get("response") or result.get("error") or "连接测试完成"}
        except Exception as exc:
            return {"connected": False, "message": str(exc)}

    @router.get("/chat/export")
    def chat_export():
        return {"assistant": "烷仔", "exported_at": datetime.now().isoformat(), "messages": chat_history}

    return router
