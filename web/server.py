"""PR.I.S.E. Web 服务：FastAPI 后端。

两个端点：
  POST /api/framework  —— 接收目标，跑 L0，返回变量框架（含问题列表）
  POST /api/analyze   —— 接收框架+答案，SSE 流式推送 L1→L2→L3→L4→L5

启动：uvicorn web.server:app --reload --port 8000
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

# 让 src/ 可被导入
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from prise.core.advisor import Advisor  # noqa: E402
from prise.core.collector import InfoCollector  # noqa: E402
from prise.core.describer import Describer  # noqa: E402
from prise.core.explainer import Explainer  # noqa: E402
from prise.core.intent import IntentParser  # noqa: E402
from prise.core.predictor import Predictor  # noqa: E402
from prise.llm.client import LLMClient  # noqa: E402
from prise.models.schemas import (  # noqa: E402
    ExplicitAnswer,
    Goal,
    InfoMatrix,
    VariableFramework,
)

app = FastAPI(title="PR.I.S.E.")

STATIC_DIR = Path(__file__).resolve().parent / "static"


# ===== 请求模型 =====

class GoalRequest(BaseModel):
    goal: str
    profile: str = ""


class AnswerItem(BaseModel):
    variable_name: str
    question: str
    answer: str


class AnalyzeRequest(BaseModel):
    goal: str
    framework: dict[str, Any]  # VariableFramework 序列化
    answers: list[AnswerItem]
    profile: str = ""


# ===== SSE 辅助 =====

def _sse(event: str, layer: str, data: dict) -> str:
    """格式化一条 SSE 事件。"""
    payload = json.dumps({"layer": layer, **data}, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n"


# ===== 端点 =====

@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.post("/api/framework")
async def framework(req: GoalRequest):
    """L0：目标 → 变量框架（含问题）。"""
    llm = LLMClient()
    parser = IntentParser(llm)
    fw = parser.parse(Goal(raw_input=req.goal, profile_context=req.profile))
    return fw.model_dump()


@app.post("/api/analyze")
async def analyze(req: AnalyzeRequest):
    """L1→L5：流式返回各层结果。"""
    llm = LLMClient()
    collector = InfoCollector(llm)
    describer = Describer(llm)
    explainer = Explainer(llm)
    predictor = Predictor(llm)
    advisor = Advisor(llm)

    def event_stream():
        # 重建框架与信息矩阵
        fw = VariableFramework.model_validate(req.framework)
        if req.profile:
            fw.goal.profile_context = req.profile

        # 分离用户感知（environment 变量的主观感知）与非 environment 答案
        env_var_names = {
            v.name for v in fw.all_variables if v.collection_method == "environment"
        }
        env_perceptions: dict[str, str] = {}
        user_explicit: list[ExplicitAnswer] = []
        for a in req.answers:
            if a.variable_name in env_var_names:
                if a.answer and a.answer.strip():
                    env_perceptions[a.variable_name] = a.answer.strip()
            else:
                user_explicit.append(
                    ExplicitAnswer(
                        variable_name=a.variable_name,
                        question=a.question,
                        answer=a.answer,
                    )
                )

        # environment 变量：系统估计（原始结构，供偏差检测）
        env_estimates_raw = collector.estimate_environment_raw(fw, user_explicit)
        est_map = {e.get("variable_name", ""): e for e in env_estimates_raw}
        # environment 双值：有用户感知则合并标注，否则仅系统估计
        env_dual: list[ExplicitAnswer] = []
        for v in fw.all_variables:
            if v.collection_method != "environment":
                continue
            est = est_map.get(v.name)
            perc = env_perceptions.get(v.name)
            if perc and est:
                answer = f"用户感知：{perc} | 系统估计（非实时）：{est.get('estimate', '')}"
            elif est:
                answer = f"（系统估计·非实时）{est.get('estimate', '')}"
            else:
                continue
            env_dual.append(
                ExplicitAnswer(variable_name=v.name, question=v.question, answer=answer)
            )
        all_explicit = user_explicit + env_dual

        # L1 隐性信号（通道B，含自报矛盾检测）+ 环境认知偏差信号（通道D）
        implicit = collector.analyze_implicit(fw, all_explicit)
        env_bias_signals = collector.detect_env_bias(fw, env_perceptions, env_estimates_raw)
        implicit = implicit + env_bias_signals

        matrix = InfoMatrix(
            goal=fw.goal,
            framework=fw,
            explicit_answers=all_explicit,
            implicit_signals=implicit,
        )
        yield _sse("layer", "L1", {
            "title": "L1 信息采集 —— 隐性信号（通道B）",
            "matrix": matrix.model_dump(),
        })

        # L2 现状描述
        description = describer.describe(matrix)
        yield _sse("layer", "L2", {
            "title": "L2 现状描述 —— 变量快照",
            "description": description.model_dump(),
        })

        # L3 因果归因
        explanation = explainer.explain(matrix, description)
        yield _sse("layer", "L3", {
            "title": "L3 因果归因 —— 为什么是现在这个状态",
            "explanation": explanation.model_dump(),
        })

        # L4 趋势预测
        prediction = predictor.predict(matrix, description, explanation)
        yield _sse("layer", "L4", {
            "title": "L4 预测 —— 趋势推演",
            "prediction": prediction.model_dump(),
        })

        # L5 行动建议
        advice = advisor.advise(matrix, explanation, prediction)
        yield _sse("layer", "L5", {
            "title": "L5 建议 —— 如何控制变量加速目标",
            "advice": advice.model_dump(),
        })
        yield _sse("done", "done", {})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
