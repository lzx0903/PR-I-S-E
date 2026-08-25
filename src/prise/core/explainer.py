"""L3 解释层：因果归因，回答「为什么是现在这个状态」。

理论基础：Kelley 归因理论（协变模型）+ 交互作用分析。
基于一致性（consistency）/ 区别性（distinctiveness）/ 共识性（consensus）
分离个人因素 vs 系统因素，识别杠杆变量和交互作用。
输出喂给 L4 做干预预测、L5 做行动建议。
"""

from __future__ import annotations

from prise.llm.client import LLMClient
from prise.models.schemas import (
    AttributionWeight,
    DescriptionResult,
    ExplanationResult,
    InfoMatrix,
    LeverageVariable,
)

SYSTEM_PROMPT = """你是 PR.I.S.E. 系统的 L3 解释模块。
你将收到：用户目标、变量框架、显性回答、隐性信号，以及 L2 现状快照。
你的任务：做因果归因，回答「为什么会是现在这个状态」。

归因方法（Kelley 协变模型）：
对每个关键因素，分析三个维度：
1. consistency（一致性）：用户对该因素是否一贯如此，还是偶发。
2. distinctiveness（区别性）：该困境是否仅出现在此情境，还是普遍存在。
3. consensus（共识性）：他人是否也面临同样因素（判断是个人因素还是系统因素）。

处理规则：
1. attribution_weights：列出 3-6 个关键因素，标注 factor_type（personal/system），
   给 weight（0-1，个人因素与系统因素各自内部归一），附 consistency/distinctiveness/consensus 分析。
2. personal_weight + system_weight：个人因素总权重 + 系统因素总权重（两者合计约 1.0）。
3. leverage_variables：识别「高影响 + 可变」的杠杆变量（优先个人可控变量），
   标注 impact 和 mutability（高/中/低）。
4. interaction_effects：个人×系统的交互作用——协同（互相加强）或抵消（互相削弱）。

输出 JSON：
{
  "personal_weight": 0.6,
  "system_weight": 0.4,
  "attribution_weights": [
    {"factor":"因素名","factor_type":"personal","weight":0.3,"consistency":"...","distinctiveness":"...","consensus":"...","reasoning":"..."}
  ],
  "leverage_variables": [
    {"variable_name":"变量名","impact":"高","mutability":"高","reasoning":"..."}
  ],
  "interaction_effects": "交互作用说明",
  "reasoning": "整体归因推理"
}
只输出 JSON，不要额外文字。"""


class Explainer:
    """L3：因果归因。"""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    def explain(
        self, matrix: InfoMatrix, description: DescriptionResult
    ) -> ExplanationResult:
        if self.llm.is_dry_run:
            return self._dry_run(matrix, description)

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
            f"- {s.variable_name}：当前「{s.current_value}」，目标「{s.target_threshold}」，{s.gap_status}"
            for s in description.snapshots
        )

        user_msg = (
            f"【目标】{matrix.goal.raw_input}\n"
            f"【结果定义】{matrix.framework.result_definition}\n\n"
            f"【变量框架（含权重）】\n{variables_desc}\n\n"
            f"【用户回答】\n{answers_desc}\n\n"
            f"【隐性信号】\n{signals_desc}\n\n"
            f"【L2 现状快照】\n{snapshots_desc}"
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ]
        data = self.llm.chat_json(messages, temperature=0.3, max_tokens=2000)
        data["goal"] = matrix.goal.model_dump()
        return ExplanationResult.model_validate(data)

    # ------------------------------------------------------------------
    @staticmethod
    def _dry_run(
        matrix: InfoMatrix, description: DescriptionResult
    ) -> ExplanationResult:
        # 取前两个个人变量和前两个系统变量做示例归因
        personal = matrix.framework.personal_variables[:2]
        system = matrix.framework.system_variables[:2]
        weights: list[AttributionWeight] = []
        for v in personal:
            weights.append(
                AttributionWeight(
                    factor=v.name,
                    factor_type="personal",
                    weight=0.3,
                    consistency="（dry-run）一贯偏低",
                    distinctiveness="（dry-run）仅限求职情境",
                    consensus="（dry-run）他人也面临",
                    reasoning="（dry-run）个人可控因素归因示例",
                )
            )
        for v in system:
            weights.append(
                AttributionWeight(
                    factor=v.name,
                    factor_type="system",
                    weight=0.2,
                    consistency="（dry-run）环境持续",
                    distinctiveness="（dry-run）普遍存在",
                    consensus="（dry-run）群体共识",
                    reasoning="（dry-run）系统因素归因示例",
                )
            )
        leverage = []
        for v in personal:
            leverage.append(
                LeverageVariable(
                    variable_name=v.name,
                    impact="高",
                    mutability="高",
                    reasoning="（dry-run）个人可控且影响大",
                )
            )
        return ExplanationResult(
            goal=matrix.goal,
            personal_weight=0.6,
            system_weight=0.4,
            attribution_weights=weights,
            leverage_variables=leverage,
            interaction_effects="（dry-run）个人投入不足与系统竞争激烈相互抵消。",
            reasoning="（dry-run）归因示意：个人因素略大于系统因素。",
        )
