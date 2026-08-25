"""L2 描述层：将信息矩阵转化为结构化现状快照。

理论基础：描述性统计——把用户模糊回答结构化为可对比的
「当前值 vs 目标阈值 + 差距」。单次评估无历史趋势，留接口待迭代。
"""

from __future__ import annotations

from prise.llm.client import LLMClient
from prise.models.schemas import DescriptionResult, InfoMatrix, VariableSnapshot

SYSTEM_PROMPT = """你是 PR.I.S.E. 系统的 L2 描述模块。
你将收到用户目标、变量框架和用户回答。你的任务：把模糊回答结构化为现状快照。

处理规则（描述性统计）：
1. 对每个变量，从用户回答中提取 current_value（结构化表述，尽量量化或定性标签）。
2. 估算 target_threshold：要达成目标，该变量需要达到什么水平。基于结果定义和常识。
3. 计算 gap：当前值与阈值的差距描述。
4. 给 gap_status：不足（远低于阈值）/ 接近（接近但未达）/ 达标（已达阈值）/ 超出（超过阈值）/ 未知（信息不足）。
5. trend：单次评估无历史数据，统一写「首次评估，无历史趋势」。

输出 JSON：
{
  "overall_status": "整体现状一句话总结",
  "snapshots": [
    {"variable_name":"变量名","current_value":"当前值","target_threshold":"阈值","gap":"差距描述","gap_status":"不足","trend":"首次评估，无历史趋势"}
  ]
}
对框架中每个变量都生成一条 snapshot。只输出 JSON，不要额外文字。"""


class Describer:
    """L2：现状描述。"""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    def describe(self, matrix: InfoMatrix) -> DescriptionResult:
        if self.llm.is_dry_run:
            return self._dry_run(matrix)

        variables_desc = "\n".join(
            f"- [{v.var_type}] {v.name}：{v.description}" for v in matrix.framework.all_variables
        )
        answers_desc = "\n".join(
            f"- {a.variable_name}：{a.answer}" for a in matrix.explicit_answers
        )
        user_msg = (
            f"【目标】{matrix.goal.raw_input}\n"
            f"【结果定义】{matrix.framework.result_definition}\n\n"
            f"【变量框架】\n{variables_desc}\n\n"
            f"【用户回答】\n{answers_desc}"
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ]
        data = self.llm.chat_json(messages, temperature=0.2, max_tokens=1500)
        data["goal"] = matrix.goal.model_dump()
        return DescriptionResult.model_validate(data)

    # ------------------------------------------------------------------
    @staticmethod
    def _dry_run(matrix: InfoMatrix) -> DescriptionResult:
        snapshots = []
        for v in matrix.framework.all_variables:
            answer = next(
                (a.answer for a in matrix.explicit_answers if a.variable_name == v.name),
                "（未提供）",
            )
            snapshots.append(
                VariableSnapshot(
                    variable_name=v.name,
                    current_value=f"（dry-run）{answer[:20]}",
                    target_threshold="（dry-run）达成目标所需水平",
                    gap="（dry-run）当前距离阈值有差距",
                    gap_status="不足",
                    trend="首次评估，无历史趋势",
                )
            )
        return DescriptionResult(
            goal=matrix.goal,
            snapshots=snapshots,
            overall_status="（dry-run）整体现状：多个变量未达阈值，存在提升空间。",
        )
