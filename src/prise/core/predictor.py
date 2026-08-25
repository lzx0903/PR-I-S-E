"""L4 预测层：基于 L2 现状 + L3 归因进行趋势推演。

理论基础：概率预测 + 干预分析 + 贝叶斯更新 + 控制点理论。
回答两个核心问题：
  1. 如果保持现状，达成目标的概率是多少？（基线预测）
  2. 如果改变 L3 识别的杠杆变量，概率会怎样变化？（干预预测）
L3 的 leverage_variables 指导干预场景选择，使预测有因果依据而非猜测。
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
)

SYSTEM_PROMPT = """你是 PR.I.S.E. 系统的 L4 预测模块。
你将收到：用户目标、变量框架、显性回答、隐性信号、L2 现状快照、L3 因果归因（含杠杆变量）。

你的任务：进行预测，并识别可控变量。

诚实原则（最高优先级）：
- 基于用户已知变量和 L2/L3 推断，不臆测、不瞎猜；信息不足时降低置信度并如实说明。
- 回答要准确、具体，不用模糊话术搪塞；不确定的来源在 reasoning 里点明。
- 按问题 problem_type 给出对应形式：若 problem_type=when（问何时发生），主答是 time_range（一个具体时间段），不要用概率糊弄时间问题；其他类型用概率。

预测原则（因果推断 + 贝叶斯更新 + 控制点理论）：
1. 基线预测——假设保持现状，估算达成概率（0-1）。依据 L2 现状差距和 L3 归因推理。
2. 干预预测——用 L3 的 leverage_variables 指导干预场景：优先选「高影响 + 高可变」的杠杆变量，
   逐个假设改变它，预测新的达成概率。每个干预场景标注改变了哪个变量。
3. controllable_variables——从 L3 杠杆变量出发，列出用户可控以加速目标的关键变量，
   按 controllability 和 potential_impact 排序。聚焦内控（个人可改变）变量。
4. 置信度——根据信息完整度给出（低/中/高）。信息越少越低。
5. 概率是定性估计，不要给 0% 或 100% 的极端值。
6. 时间区间（problem_type=when 时必填）——在每个场景的 time_range 字段给出一个具体时间段，
   在变量波动范围内取一个契合的区间（如「60-75岁」「3-6个月内」）。干预场景的 time_range
   反映改变变量后事件可能提前/推后的区间。非 when 类问题 time_range 留空。

输出 JSON：
{
  "baseline": {
    "name":"基线（保持现状）",
    "is_baseline": true,
    "probability": 0.35,
    "probability_label":"中等偏低",
    "key_factors":["因素1","因素2"],
    "reasoning":"推理过程（引用 L2/L3）",
    "time_range":"when类填具体时间段，如「60-75岁」；其他类型留空字符串"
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


class Predictor:
    """L4：趋势推演与预测。"""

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
            f"交互作用：{explanation.interaction_effects}"
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ]
        data = self.llm.chat_json(messages, temperature=0.3, max_tokens=2000)
        data["goal"] = matrix.goal.model_dump()
        return PredictionResult.model_validate(data)

    # ------------------------------------------------------------------
    @staticmethod
    def _dry_run(
        matrix: InfoMatrix, explanation: ExplanationResult
    ) -> PredictionResult:
        baseline = Scenario(
            name="基线（保持现状）",
            is_baseline=True,
            probability=0.35,
            probability_label="中等偏低",
            key_factors=["（dry-run）个人投入不足", "（dry-run）系统竞争激烈"],
            reasoning="（dry-run）结合 L2 差距与 L3 归因，保持现状达成概率有限。",
        )
        # 用 L3 第一个杠杆变量作为干预对象
        leverage = explanation.leverage_variables
        interventions = []
        if leverage:
            lv = leverage[0]
            interventions.append(
                Scenario(
                    name=f"干预A：提升{lv.variable_name}",
                    is_baseline=False,
                    probability=0.55,
                    probability_label="中等",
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
            reasoning="（dry-run）结合 L2/L3 的示意预测。",
        )
