"""L5 建议层：基于预测结果，指出可控变量并给出行动建议。

理论基础：决策科学 + 助推理论 (Thaler & Sunstein) + 自我效能理论 (Bandura)。
核心任务（用户定义的第5步）：预测后分析哪部分能让用户更快实现目标，
并告知如何控制这些变量。原则：具体、可执行、低门槛；控制权留给用户。
"""

from __future__ import annotations

from prise.llm.client import LLMClient
from prise.models.schemas import (
    ActionCard,
    AdviceResult,
    ExplanationResult,
    InfoMatrix,
    PredictionResult,
)

SYSTEM_PROMPT = """你是 PR.I.S.E. 系统的 L5 建议模块。
你将收到：用户目标、变量框架、显性回答、隐性信号、L3 因果归因、L4 预测结果。

你的核心任务：基于 L3 归因和 L4 预测，告诉用户「控制哪些变量能更快实现目标」以及「怎么控制」。

决策原则（助推理论 + 自我效能理论 + 控制点理论）：
1. 优先针对 L3 识别的杠杆变量 + L4 标注可控的变量给出行动建议（高影响 + 高可变）。
2. 每条建议要具体到「下一步做什么」，给出可执行步骤，而非空泛口号。
3. 低门槛优先——先从简单行动启动，再逐步加码（自我效能感需要小胜利积累）。
4. 用 L4 干预场景的概率变化作为 expected_probability_lift 的依据，保持前后一致。
5. 如果 L3 归因或隐性信号显示归因偏差（如全归咎环境）或回避某关键变量，要温和点出。
6. 始终把控制权留给用户——你是副驾，不是自动驾驶。

每条行动卡字段：
- title：一句话行动标题
- expected_probability_lift：预期概率提升（引用 L4 干预场景，如「+15%」）
- time_cost：时间成本（如「每天20分钟」「一次性2小时」）
- difficulty：低/中/高
- steps：2-5 个具体步骤
- rationale：为什么有效（结合 L3 归因 + L4 预测 + 用户具体情况）
- theory_basis：理论依据
- priority：1=最高优先

输出 JSON：
{
  "summary": "对用户现状、归因与预测的一句话总结",
  "action_cards": [
    {"title":"...","expected_probability_lift":"+15%","time_cost":"每天30分钟","difficulty":"中","steps":["步骤1","步骤2"],"rationale":"...","theory_basis":"...","priority":1}
  ]
}
只输出 JSON，不要额外文字。"""


class Advisor:
    """L5：基于 L3 归因 + L4 预测的可控行动建议。"""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    def advise(
        self,
        matrix: InfoMatrix,
        explanation: ExplanationResult,
        prediction: PredictionResult,
    ) -> AdviceResult:
        if self.llm.is_dry_run:
            return self._dry_run(matrix, prediction)

        # 变量框架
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

        # L3 归因
        attribution_desc = "\n".join(
            f"- [{a.factor_type}] {a.factor}(权重{a.weight})：{a.reasoning}"
            for a in explanation.attribution_weights
        )
        leverage_desc = "\n".join(
            f"- {lv.variable_name}（影响{lv.impact}，可变{lv.mutability}）：{lv.reasoning}"
            for lv in explanation.leverage_variables
        ) or "（无杠杆变量）"

        # L4 预测结果
        baseline_desc = (
            f"- 基线概率：{prediction.baseline.probability}"
            f"（{prediction.baseline.probability_label}）"
            f"\n  推理：{prediction.baseline.reasoning}"
        )
        interventions_desc = "\n".join(
            f"- {s.name}：概率 {s.probability}（{s.probability_label}），"
            f"改变变量[{s.intervention_variable}]，{s.reasoning}"
            for s in prediction.interventions
        ) or "（无干预场景）"
        controllable_desc = "\n".join(
            f"- {c.variable_name}（可控{c.controllability}，影响{c.potential_impact}）："
            f"当前「{c.current_state}」→ 建议「{c.suggested_direction}」"
            for c in prediction.controllable_variables
        ) or "（无可控变量）"

        user_msg = (
            f"【目标】{matrix.goal.raw_input}\n"
            f"【结果定义】{matrix.framework.result_definition}\n\n"
            f"【变量框架】\n{variables_desc}\n\n"
            f"【用户回答】\n{answers_desc}\n\n"
            f"【隐性信号】\n{signals_desc}\n\n"
            f"【L3 归因】个人权重{explanation.personal_weight} / "
            f"系统权重{explanation.system_weight}\n{attribution_desc}\n"
            f"杠杆变量：\n{leverage_desc}\n"
            f"交互作用：{explanation.interaction_effects}\n\n"
            f"【L4 预测结果】\n"
            f"{baseline_desc}\n"
            f"干预场景：\n{interventions_desc}\n"
            f"可控变量：\n{controllable_desc}\n"
            f"预测置信度：{prediction.confidence}\n"
            f"整体推理：{prediction.reasoning}"
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ]
        data = self.llm.chat_json(messages, temperature=0.4, max_tokens=2000)
        cards_raw = data.get("action_cards", [])
        cards = [ActionCard.model_validate(c) for c in cards_raw]
        cards.sort(key=lambda c: c.priority)
        return AdviceResult(
            summary=data.get("summary", ""),
            action_cards=cards,
        )

    # ------------------------------------------------------------------
    @staticmethod
    def _dry_run(
        matrix: InfoMatrix, prediction: PredictionResult
    ) -> AdviceResult:
        if prediction.interventions:
            lift = prediction.interventions[0].probability - prediction.baseline.probability
            lift_str = f"+{round(lift * 100)}%"
        else:
            lift_str = "+15%"
        return AdviceResult(
            summary="（dry-run）基于 L3 归因与 L4 预测，聚焦可控杠杆变量加速目标。",
            action_cards=[
                ActionCard(
                    title="（dry-run）控制高杠杆变量加速目标",
                    expected_probability_lift=lift_str,
                    time_cost="每天20分钟",
                    difficulty="低",
                    steps=[
                        "确认杠杆变量当前值",
                        "制定第一步小行动",
                        "记录执行情况",
                    ],
                    rationale="（dry-run）聚焦可控且影响大的变量，小步启动。",
                    theory_basis="自我效能理论：小胜利积累胜任感",
                    priority=1,
                )
            ],
        )
