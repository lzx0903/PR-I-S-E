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
from fastapi.staticfiles import StaticFiles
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
# 挂载静态目录：/profile.js 等资源可直接访问
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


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


class ProfileParseRequest(BaseModel):
    text: str  # 用户自我描述（语音转写或手打）


class ProfileInsightsRequest(BaseModel):
    observations: list[dict[str, Any]]  # L2 观测层沉淀的隐性信号历史
    predictions: list[dict[str, Any]]   # L3 历史层预测记录（含回填结果）
    basic_profile: str = ""             # 静态档案摘要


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


PROFILE_PARSE_PROMPT = """你是 PR.I.S.E. 用户档案解析器。
任务：从用户的自我描述文本中提取结构化档案信息。

提取规则：
- 只提取文本中明确提到或可合理直接推断的字段；没提到的返回 null，绝不编造。
- age 提取为数字字符串。
- mbti 仅当用户明确说出类型（如"我是 ENFP"）时提取，否则 null。
- big_five：仅当文本有明确人格线索（如"我很容易焦虑"→N 偏高）时给出 0-100 估计值，
  五个维度都给或都为 null，不做无依据猜测。

输出 JSON（未提取的字段值为 null）：
{
  "basic": {"name":null,"age":null,"gender":null,"location":null,"industry":null,"status":null},
  "background": {"education":null,"experience":null,"skills":null,"resources":null},
  "personality": {"mbti":null,"big_five":{"O":null,"C":null,"E":null,"A":null,"N":null}}
}
只输出 JSON。"""


@app.post("/api/profile/parse")
async def profile_parse(req: ProfileParseRequest):
    """自由文本（语音转写/手打）→ 结构化档案字段（LLM 解析）。"""
    llm = LLMClient()
    if llm.is_dry_run:
        return {"parsed": {}, "dry_run": True}
    messages = [
        {"role": "system", "content": PROFILE_PARSE_PROMPT},
        {"role": "user", "content": req.text},
    ]
    data = llm.chat_json(messages, temperature=0.1, max_tokens=800)
    # 规整：数组值（如 skills）合并为顿号分隔字符串
    def norm(v):
        if isinstance(v, list):
            return "、".join(str(x) for x in v if x) or None
        return v
    for section in ("basic", "background"):
        if isinstance(data.get(section), dict):
            data[section] = {k: norm(v) for k, v in data[section].items()}
    return {"parsed": data, "dry_run": False}


PROFILE_INSIGHTS_PROMPT = """你是 PR.I.S.E. 系统的用户模式提炼模块（深层档案 L4 模式层）。
输入：用户的静态档案摘要、多次预测中沉淀的隐性信号观测历史（L2 观测层）、预测历史与实际结果（L3 历史层）。
任务：跨记录提炼该用户的稳定行为/认知模式，生成综合画像。这些模式将注入后续预测的上下文，用于校正预测。

提炼原则：
- 只提炼有跨记录证据支撑的模式；单次出现的信号不算模式，不硬凑。
- pattern 用一句具体的行为/认知描述（如「习惯性高估自己的执行力」「对环境难度系统性乐观」），不用抽象标签。
- evidence 引用具体观测/历史记录（时间+内容）。
- suggestion 说明该模式对预测的校正方向（如「用户自报投入度应打折 20-30%」「该用户的自我效能自评权重应降低」）。
- calibration：若有回填结果，对比系统预测 vs 实际达成率，判断系统对该用户偏乐观/偏悲观/校准良好。
- patterns 数量 2-4 条；证据不足时少给。

输出 JSON：
{
  "calibration": "校准结论（无回填数据则说'暂无回填数据'）",
  "patterns": [
    {"pattern":"模式描述","evidence":"证据（引用具体记录）","suggestion":"预测校正建议"}
  ],
  "summary": "综合画像一段话（将注入后续预测上下文，注明可信度高于用户自报）"
}
只输出 JSON。"""


@app.post("/api/profile/insights")
async def profile_insights(req: ProfileInsightsRequest):
    """深层档案 L4 模式层：从观测历史+预测历史中提炼用户稳定模式画像。"""
    llm = LLMClient()
    if llm.is_dry_run:
        return {"insights": {}, "dry_run": True}

    # 观测历史格式化（只保留必要字段，控制 token）
    obs_lines = []
    for o in req.observations[-20:]:
        ts = str(o.get("ts", ""))[:16].replace("T", " ")
        sigs = "; ".join(
            f"[{s.get('signal_type','')}] {s.get('description','')}"
            for s in (o.get("signals") or [])[:5]
        )
        obs_lines.append(f"- {ts} 目标「{o.get('goal','')[:40]}」信号：{sigs or '无'}")

    # 预测历史格式化
    pred_lines = []
    for pr in req.predictions[-15:]:
        ts = str(pr.get("ts", ""))[:16].replace("T", " ")
        outcome = {True: "已达成", False: "未达成", None: "未回填"}.get(pr.get("achieved"), "未回填")
        pred_lines.append(
            f"- {ts} 目标「{pr.get('goal','')[:40]}」预测概率 {round((pr.get('probability') or 0)*100)}%"
            f"（仿真 {round((pr.get('sim_probability') or 0)*100)}%）实际：{outcome}"
        )

    # 校准统计：服务端直接算（LLM 算数不可靠）
    done_preds = [pr for pr in req.predictions if pr.get("achieved") is not None]
    if done_preds:
        n = len(done_preds)
        pred_avg = sum((pr.get("probability") or 0) for pr in done_preds) / n
        actual_rate = sum(1 for pr in done_preds if pr.get("achieved")) / n
        gap = pred_avg - actual_rate
        verdict = "偏乐观" if gap > 0.15 else "偏悲观" if gap < -0.15 else "校准良好"
        calib_fact = (
            f"已回填 {n} 次：系统平均预测 {pred_avg*100:.0f}%，实际达成率 {actual_rate*100:.0f}%，"
            f"系统对该用户{verdict}（偏差 {gap*100:+.0f}%）。请在 calibration 中如实使用此结论。"
        )
    else:
        calib_fact = "暂无回填数据，calibration 直接说明这一点。"

    context = (
        f"【静态档案摘要】\n{req.basic_profile or '（无）'}\n\n"
        f"【观测历史（隐性信号沉淀）】\n" + "\n".join(obs_lines) + "\n\n"
        f"【预测历史与实际结果】\n" + "\n".join(pred_lines) + "\n\n"
        f"【校准统计（服务端计算的事实，直接采用）】\n{calib_fact}"
    )
    messages = [
        {"role": "system", "content": PROFILE_INSIGHTS_PROMPT},
        {"role": "user", "content": context},
    ]
    data = llm.chat_json(messages, temperature=0.2, max_tokens=1200)
    return {"insights": data, "dry_run": False}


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

        # environment 变量：三源综合判定（用户观测 + 实时检索 + 常识基线）
        # 用户在前端填的感知文本同时作为「观测源」喂给判定（打折扣采信）
        env_assessments = collector.estimate_environment_raw(
            fw, user_explicit, env_observations=env_perceptions
        )
        est_map = {e.variable_name: e for e in env_assessments}
        # environment 双值：有用户感知则合并标注，否则仅系统判定
        env_dual: list[ExplicitAnswer] = []
        for v in fw.all_variables:
            if v.collection_method != "environment":
                continue
            est = est_map.get(v.name)
            perc = env_perceptions.get(v.name)
            if not est:
                continue
            est_text = (
                f"系统判定（{est.confidence}置信·env_bias{est.env_bias:+.1f}）：{est.estimate}"
            )
            if perc:
                answer = f"用户感知：{perc} | {est_text}"
            else:
                answer = f"（{est_text}）"
            env_dual.append(
                ExplicitAnswer(variable_name=v.name, question=v.question, answer=answer)
            )
        all_explicit = user_explicit + env_dual

        # L1 隐性信号（通道B，含自报矛盾检测）+ 环境认知偏差信号（通道D）
        implicit = collector.analyze_implicit(fw, all_explicit)
        env_bias_signals = collector.detect_env_bias(fw, env_perceptions, env_assessments)
        implicit = implicit + env_bias_signals

        matrix = InfoMatrix(
            goal=fw.goal,
            framework=fw,
            explicit_answers=all_explicit,
            implicit_signals=implicit,
            env_assessments=env_assessments,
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
