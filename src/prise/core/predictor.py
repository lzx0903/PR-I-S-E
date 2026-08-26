"""L4 预测层：基于 L2 现状 + L3 归因进行趋势推演。

理论基础：概率预测 + 干预分析 + 贝叶斯更新 + 控制点理论 + 蒙特卡洛仿真。
回答两个核心问题：
  1. 如果保持现状，达成目标的概率是多少？（基线预测）
  2. 如果改变 L3 识别的杠杆变量，概率会怎样变化？（干预预测）

本版集成「目标达成模拟器」（simulator 包），借鉴 MiroFish「仿真即推理」范式：
  - 蒙特卡洛 N 次多智能体仿真给接地概率（非 LLM 拍脑袋）
  - baseline.probability 优先采用仿真概率
  - LLM 负责推理、干预场景、可控变量识别
  - simulation 字段暴露完整仿真摘要（达成率/时间分布/瓶颈）
"""

from __future__ import annotations

from prise.llm.client import LLMClient
from prise.models.schemas import (
    ControllableVariable,
    DescriptionResult,
    ExplanationResult,
    InfoMatrix,
    PredictionResult,
    Scenario,
    SimulationSummary,
)
from prise.simulator import generate_personas, simulate
from prise.simulator.role_generator import _dry_run_personas

SYSTEM_PROMPT = """你是 PR.I.S.E. 系统的 L4 预测模块。
你将收到：用户目标、变量框架、显性回答、隐性信号、L2 现状快照、L3 因果归因（含杠杆变量）、环境综合判定（通道 C）。

你的任务：进行推理、识别可控变量、生成干预场景。
注意：基线达成概率已由蒙特卡洛仿真给出（在 user message 末尾标注），你负责解释为何是这个概率，不要自己拍一个概率覆盖它。

诚实原则（最高优先级）：
- 基于用户已知变量和 L2/L3 推断，不臆测、不瞎猜；信息不足时降低置信度并如实说明。
- 回答要准确、具体，不用模糊话术搪塞；不确定的来源在 reasoning 里点明。
- 按问题 problem_type 给出对应形式：若 problem_type=when（问何时发生），主答是 time_range（一个具体时间段），不要用概率糊弄时间问题；其他类型用概率。

预测原则（因果推断 + 贝叶斯更新 + 控制点理论）：
1. 基线解释——基线概率已给（仿真值），你的 baseline.reasoning 要解释为何是这个值（引用 L2 差距/L3 归因/仿真瓶颈/环境判定）。baseline.probability 字段保持仿真值不要改。
   环境判定已量化为 env_bias 并传入仿真器（顺风抬升、逆风压低达成概率）——解释概率时必须引用环境方向，说明环境在帮还是在拖。
2. 干预预测——用 L3 的 leverage_variables 指导干预场景：优先选「高影响 + 高可变」的杠杆变量，
   逐个假设改变它，预测新的达成概率（可在仿真值基础上合理增减）。每个干预场景标注改变了哪个变量。
3. controllable_variables——从 L3 杠杆变量出发，列出用户可控以加速目标的关键变量，
   按 controllability 和 potential_impact 排序。聚焦内控（个人可改变）变量。
4. 置信度——根据信息完整度给出（低/中/高）。信息越少越低；仿真次数少也降低置信；环境判定置信低也降低置信。
5. 时间区间（problem_type=when 时必填）——在每个场景的 time_range 字段给出一个具体时间段。

输出 JSON：
{
  "baseline": {
    "name":"基线（保持现状）",
    "is_baseline": true,
    "probability": 0.35,
    "probability_label":"中等偏低",
    "key_factors":["因素1","因素2"],
    "reasoning":"推理过程（引用 L2/L3 + 仿真瓶颈）",
    "time_range":"when类填具体时间段；其他类型留空"
  },
  "interventions": [
    {"name":"干预A：提升X","is_baseline":false,"probability":0.55,"probability_label":"中等","key_factors":["..."],"reasoning":"...","intervention_variable":"X","time_range":"改变X后的事件时间区间或留空"}
  ],
  "controllable_variables": [
    {"variable_name":"X","current_state":"当前值","controllability":"高","potential_impact":"+20%","suggested_direction":"从...提升到..."}
  ],
  "confidence":"中",
  "reasoning":"整体预测推理"
}
只输出 JSON，不要额外文字。"""


def _prob_label(p: float) -> str:
    """概率值→定性标签。"""
    if p >= 0.75:
        return "较高"
    if p >= 0.5:
        return "中等"
    if p >= 0.25:
        return "中等偏低"
    return "较低"


# 置信度→权重：高置信判定对聚合 env_bias 影响更大，低置信接近不计入
_CONF_WEIGHT = {"高": 1.0, "中": 0.6, "低": 0.3}


def _aggregate_env_bias(matrix: InfoMatrix) -> float:
    """聚合通道 C 环境判定 → 单一 env_bias（-1~+1），供仿真器接地。

    置信度加权平均：三源齐且一致的判定（高置信）主导方向，
    仅常识兜底的判定（低置信）只轻微拉动。无判定时 0（中性，等价旧行为）。
    """
    assessments = matrix.env_assessments
    if not assessments:
        return 0.0
    weighted = sum(
        a.env_bias * _CONF_WEIGHT.get(a.confidence, 0.6) for a in assessments
    )
    total_w = sum(_CONF_WEIGHT.get(a.confidence, 0.6) for a in assessments)
    if total_w <= 0:
        return 0.0
    return max(-1.0, min(1.0, weighted / total_w))


class Predictor:
    """L4：趋势推演与预测（LLM 推理 + 蒙特卡洛仿真接地）。"""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    def predict(
        self,
        matrix: InfoMatrix,
        description: DescriptionResult,
        explanation: ExplanationResult,
    ) -> PredictionResult:
        if self.llm.is_dry_run:
            return self._dry_run(matrix, explanation)

        # 跑蒙特卡洛仿真（规则引擎驱动，不调 LLM，概率接地）
        # env_bias：通道 C 三源综合的环境判定，置信度加权聚合后传入仿真器
        env_bias = _aggregate_env_bias(matrix)
        personas = generate_personas(
            matrix.goal,
            matrix.framework,
            matrix.goal.profile_context,
            self.llm,
        )
        mc = simulate(personas, env_bias=env_bias)
        summary = SimulationSummary(**mc.model_dump())
        summary.env_bias = env_bias

        # 拼 LLM 上下文
        variables_desc = "\n".join(
            f"- [{v.var_type}] {v.name}(权重{v.weight})：{v.description}"
            for v in matrix.framework.all_variables
        )
        answers_desc = "\n".join(
            f"- {a.variable_name}：{a.answer}" for a in matrix.explicit_answers
        )
        signals_desc = "\n".join(
            f"- [{s.signal_type}] {s.description}（依据：「{s.evidence}」）"
            for s in matrix.implicit_signals
        ) or "（无明显隐性信号）"
        snapshots_desc = "\n".join(
            f"- {s.variable_name}：当前「{s.current_value}」目标「{s.target_threshold}」"
            f"（{s.gap_status}）"
            for s in description.snapshots
        )
        attribution_desc = "\n".join(
            f"- [{a.factor_type}] {a.factor}(权重{a.weight})：{a.reasoning}"
            for a in explanation.attribution_weights
        )
        leverage_desc = "\n".join(
            f"- {lv.variable_name}（影响{lv.impact}，可变{lv.mutability}）：{lv.reasoning}"
            for lv in explanation.leverage_variables
        ) or "（无杠杆变量）"
        # 环境综合判定（通道 C）：分源留痕 + env_bias，供 LLM 解释环境方向
        if matrix.env_assessments:
            env_lines = []
            for e in matrix.env_assessments:
                parts = [f"- {e.variable_name}：判定「{e.estimate}」"]
                if e.user_observation:
                    parts.append(f"用户观测「{e.user_observation}」")
                if e.web_search_summary:
                    parts.append("有实时检索佐证")
                parts.append(f"常识基线「{e.llm_commonsense}」")
                env_lines.append(
                    "；".join(parts)
                    + f"→ env_bias {e.env_bias:+.2f}（{e.confidence}置信）"
                )
            env_desc = (
                "\n".join(env_lines)
                + f"\n聚合 env_bias（置信度加权，已传入仿真器）：{env_bias:+.2f}"
            )
        else:
            env_desc = "（无环境判定，仿真按中性环境运行）"

        user_msg = (
            f"【问题类型】{matrix.goal.problem_type}\n"
            f"【目标】{matrix.goal.raw_input}\n"
            f"【结果定义】{matrix.framework.result_definition}\n\n"
            f"【变量框架】\n{variables_desc}\n\n"
            f"【用户回答】\n{answers_desc}\n\n"
            f"【隐性信号】\n{signals_desc}\n\n"
            f"【L2 现状快照】\n{snapshots_desc}\n\n"
            f"【L3 归因】个人权重{explanation.personal_weight} / "
            f"系统权重{explanation.system_weight}\n{attribution_desc}\n"
            f"杠杆变量：\n{leverage_desc}\n"
            f"交互作用：{explanation.interaction_effects}\n\n"
            f"【环境综合判定（通道 C：用户观测+实时检索+常识基线）】\n{env_desc}\n\n"
            f"【蒙特卡洛仿真结果（已接地，baseline.probability 用此值）】\n"
            f"达成概率={mc.probability:.2%}（{mc.achieved_count}/{mc.total_runs} 次）\n"
            f"环境判定 env_bias={env_bias:+.2f}（仿真的初始环境条件；"
            f"环境在每次 run 内马尔可夫演化：顺风{mc.env_state_ratio.get('顺风', 0):.0%}"
            f"/平稳{mc.env_state_ratio.get('平稳', 0):.0%}"
            f"/逆风{mc.env_state_ratio.get('逆风', 0):.0%} 步数占比，"
            f"正=顺风抬升，负=逆风压低）\n"
            f"时间分布={mc.time_distribution}\n"
            f"主要瓶颈={mc.key_blockers}\n"
            f"未达者平均进度={mc.mean_final_progress:.1f}/100"
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ]
        data = self.llm.chat_json(messages, temperature=0.3, max_tokens=2000)
        # 仿真概率接地 baseline.probability（覆盖 LLM 拍的值）
        if isinstance(data.get("baseline"), dict):
            data["baseline"]["probability"] = mc.probability
            data["baseline"]["probability_label"] = _prob_label(mc.probability)
        data["simulation"] = summary.model_dump()
        data["goal"] = matrix.goal.model_dump()
        return PredictionResult.model_validate(data)

    # ------------------------------------------------------------------
    @staticmethod
    def _dry_run(
        matrix: InfoMatrix, explanation: ExplanationResult
    ) -> PredictionResult:
        # dry-run 也跑仿真，验证仿真概率产出
        env_bias = _aggregate_env_bias(matrix)
        personas = _dry_run_personas(matrix.goal)
        mc = simulate(personas, env_bias=env_bias)
        summary = SimulationSummary(**mc.model_dump())
        summary.env_bias = env_bias

        baseline = Scenario(
            name="基线（保持现状）",
            is_baseline=True,
            probability=mc.probability,
            probability_label=_prob_label(mc.probability),
            key_factors=["（dry-run）个人投入不足", "（dry-run）系统竞争激烈"],
            reasoning=(
                f"（dry-run）蒙特卡洛仿真 {mc.total_runs} 次达成 "
                f"{mc.achieved_count} 次，概率 {mc.probability:.2%}。"
                f"瓶颈：{mc.key_blockers}。"
            ),
        )
        # 用 L3 第一个杠杆变量作为干预对象
        leverage = explanation.leverage_variables
        interventions = []
        if leverage:
            lv = leverage[0]
            iv_prob = min(1.0, mc.probability + 0.2)
            interventions.append(
                Scenario(
                    name=f"干预A：提升{lv.variable_name}",
                    is_baseline=False,
                    probability=iv_prob,
                    probability_label=_prob_label(iv_prob),
                    key_factors=[f"{lv.variable_name}显著改善"],
                    reasoning=f"（dry-run）L3 识别 {lv.variable_name} 为杠杆变量，改变后概率上升。",
                    intervention_variable=lv.variable_name,
                )
            )
        controllable = [
            ControllableVariable(
                variable_name=lv.variable_name,
                current_state="（dry-run）当前偏低",
                controllability=lv.mutability,
                potential_impact="+20%",
                suggested_direction="（dry-run）按 L3 杠杆方向提升",
            )
            for lv in leverage
        ]
        return PredictionResult(
            goal=matrix.goal,
            baseline=baseline,
            interventions=interventions,
            controllable_variables=controllable,
            confidence="低",
            reasoning="（dry-run）结合 L2/L3 + 蒙特卡洛仿真的示意预测。",
            simulation=summary,
        )
