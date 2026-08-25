"""L1 信息采集层：双通道捕捉。

通道A（显性）：基于 L0 变量框架，逐一向用户提问并采集回答。
通道B（隐性）：用 LLM 分析用户的全部回答文本，提取未直接表达的信号。

理论基础：
- 生态瞬时评估 (EMA)：在自然语境采集，而非一次性问卷。
- Kelley 归因理论（协变模型）：从言语推断一致性/区别性/共识性，
  从而判断用户归因风格（内控 vs 外控）。
- 高语境沟通分析：捕捉回避点、情绪信号、逻辑断裂。
"""

from __future__ import annotations

from typing import Callable

from prise.llm.client import LLMClient
from prise.models.schemas import (
    ExplicitAnswer,
    Goal,
    InfoMatrix,
    ImplicitSignal,
    VariableFramework,
)

IMPLICIT_SYSTEM_PROMPT = """你是 PR.I.S.E. 系统的 L1 隐性信号分析模块。
你将看到用户对一系列问题的回答。你的任务：从这些回答中提取用户没有直接表达、但隐含在言语中的信号。

依据 Kelley 归因理论（协变模型）与高语境沟通分析，识别以下六类信号：

1. attribution_style（归因风格）：用户倾向于把原因归结于自己（内控）还是环境/他人（外控）。注意「都是因为…」句式。
2. emotion（情绪信号）：焦虑、回避、积极、低落等情绪基调。
3. avoidance_point（回避点）：用户刻意绕开、含糊带过、或不愿展开的话题——这往往指向关键变量。
4. logic_gap（逻辑断裂点）：前后矛盾、因果跳跃、或回避面对的现实。
5. self_efficacy（自我效能感线索）：Bandura 自我效能理论——用户对「自己能做到」的信心水平。
6. self_report_conflict（自报矛盾，重要）：用户自报的值与其言语中的隐性信号不一致，疑似印象管理或社会赞许性偏差。
   例如自报「很有信心」但言语全是回避/借口；自报「很努力」但描述的行为量很低。
   这是检测自我报告偏差的关键信号——识别后，L3/L4 应对该变量的自报值降低权重。

规则：
- 每条信号必须给出 evidence（原话片段）作为依据，不可臆测。
- 如果某类信号在文本中不明显，就不要硬凑，少给几条没关系。
- related_variable 尽量对应到给定变量名之一，无法对应则留空。

输出 JSON：
{
  "signals": [
    {"signal_type":"attribution_style","description":"解读","evidence":"原话","related_variable":"变量名"}
  ]
}
只输出 JSON，不要额外文字。"""


ENV_ESTIMATE_PROMPT = """你是 PR.I.S.E. 系统的环境信息估计模块。
任务：对用户无法可靠回答的环境/系统变量，基于你的知识给出估计。这些变量（市场供需、竞争强度、政策、行业景气等）用户通常不清楚或会失真，由你估计更可靠。

诚实原则：
- 基于你的训练知识估计，这是「系统估计」而非实时数据，须如实标注。
- 不确定时给出区间或档位（如「中等偏紧」），不要编造精确数字。
- 给出估计依据（基于什么常识/趋势）。

输出 JSON：
{
  "estimates": [
    {"variable_name":"变量名","question":"估计方向","estimate":"估计值（如「中等偏紧」「竞争激烈」）","basis":"估计依据"}
  ]
}
只输出 JSON，不要额外文字。"""


ENV_BIAS_PROMPT = """你是 PR.I.S.E. 系统的环境认知偏差检测模块。
任务：对比用户对环境变量的「主观感知」与系统的「客观估计」，判断二者是否一致。
用户自报环境信息常不可靠（受可得性偏差、乐观/悲观偏差、信息不全影响），差异本身就是有价值的隐性信号——
它反映用户对所处环境的认知是否准确，偏差越大，用户基于该认知做的决策越可能失真。

判定规则：
- direction: 用户感知相对系统估计的方向，取 over（高估/比实际更乐观或更宽松）、under（低估/比实际更严峻）、consistent（基本一致）、unclear（两者不可直接比较）。
- gap_magnitude: 差异幅度 low / moderate / high。无明显差异或不可比时为 low。
- 只有 direction 非 consistent 且 gap_magnitude 非 low 时才视为有偏差；否则不要硬凑。
- 给出简短解读（说明用户认知偏差的具体表现与潜在影响）。

输出 JSON：
{
  "biases": [
    {"variable_name":"变量名","perception":"用户感知","estimate":"系统估计","direction":"over/under/consistent/unclear","gap_magnitude":"low/moderate/high","interpretation":"偏差解读与潜在影响"}
  ]
}
对没有用户感知（留空）的变量不要输出。只输出 JSON，不要额外文字。"""


class InfoCollector:
    """L1：信息采集（双通道）。"""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    # 通道A ----------------------------------------------------------------
    def collect_explicit(
        self,
        framework: VariableFramework,
        answer_fn: Callable[[str], str],
    ) -> list[ExplicitAnswer]:
        """逐一向用户提问并采集回答。answer_fn(question)->answer 回调解耦 UI。"""
        answers: list[ExplicitAnswer] = []
        for var in framework.all_variables:
            if var.collection_method == "environment":
                continue  # 环境变量系统自填，不问用户
            prompt = f"[{var.var_type}变量：{var.name}]\n{var.question}"
            user_answer = answer_fn(prompt)
            answers.append(
                ExplicitAnswer(
                    variable_name=var.name,
                    question=var.question,
                    answer=user_answer,
                )
            )
        return answers

    # 通道B ----------------------------------------------------------------
    def analyze_implicit(
        self,
        framework: VariableFramework,
        explicit_answers: list[ExplicitAnswer],
    ) -> list[ImplicitSignal]:
        """用 LLM 从用户回答文本中提取隐性信号。"""
        if self.llm.is_dry_run:
            return self._dry_run(explicit_answers)

        # 拼接用户全部回答文本
        transcript = "\n".join(
            f"问：{a.question}\n答：{a.answer}" for a in explicit_answers
        )
        var_names = [v.name for v in framework.all_variables]

        messages = [
            {"role": "system", "content": IMPLICIT_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"可用变量名：{var_names}\n\n用户回答记录：\n{transcript}",
            },
        ]
        data = self.llm.chat_json(messages, temperature=0.2, max_tokens=1500)
        signals_raw = data.get("signals", [])
        return [ImplicitSignal.model_validate(s) for s in signals_raw]

    # 通道C：环境系统自填 ------------------------------------------------
    def estimate_environment(
        self,
        framework: VariableFramework,
        explicit_answers: list[ExplicitAnswer],
    ) -> list[ExplicitAnswer]:
        """对 environment 变量由系统估计（不问用户）。

        理论基础：环境数据不应依赖用户自报（用户通常不了解且不可靠），
        由 LLM 基于常识 + 已知信息估计，标注系统来源、非实时。
        """
        raw = self.estimate_environment_raw(framework, explicit_answers)
        return [
            ExplicitAnswer(
                variable_name=e["variable_name"],
                question=e.get("question", ""),
                answer=f"（系统估计·非实时）{e['estimate']}",
            )
            for e in raw
        ]

    def estimate_environment_raw(
        self,
        framework: VariableFramework,
        explicit_answers: list[ExplicitAnswer],
    ) -> list[dict]:
        """环境变量系统估计，返回原始结构（含 estimate/basis），供双值对比使用。"""
        env_vars = [
            v for v in framework.all_variables
            if v.collection_method == "environment"
        ]
        if not env_vars:
            return []
        if self.llm.is_dry_run:
            return [
                {"variable_name": v.name, "question": v.question,
                 "estimate": "中等", "basis": "（dry-run）示例估计"}
                for v in env_vars
            ]

        context = (
            f"目标：{framework.goal.raw_input}\n"
            f"结果定义：{framework.result_definition}\n"
            + (f"用户档案：{framework.goal.profile_context}\n" if framework.goal.profile_context else "")
            + f"用户透露的信息：\n"
            + "\n".join(f"- {a.variable_name}：{a.answer}" for a in explicit_answers)
        )
        var_list = "\n".join(
            f"- {v.name}：{v.description}（估计方向：{v.question}）"
            for v in env_vars
        )
        messages = [
            {"role": "system", "content": ENV_ESTIMATE_PROMPT},
            {"role": "user", "content": f"【已知上下文】\n{context}\n\n【需要估计的环境变量】\n{var_list}"},
        ]
        data = self.llm.chat_json(messages, temperature=0.3, max_tokens=1500)
        return data.get("estimates", [])

    # 通道D：环境认知偏差检测（用户感知 vs 系统估计）----------------------
    def detect_env_bias(
        self,
        framework: VariableFramework,
        env_perceptions: dict[str, str],
        env_estimates_raw: list[dict],
    ) -> list[ImplicitSignal]:
        """对比用户对环境的主观感知与系统客观估计，生成环境认知偏差信号。

        理论基础：可得性偏差 + 乐观/悲观偏差——用户对环境的感知常系统性偏离
        客观情况；差异本身是隐性信号，提示 L3/L4 对该用户的环境认知打折扣。
        仅对用户实际填写了感知（非空）的变量进行对比。
        """
        if not env_perceptions or not env_estimates_raw:
            return []
        est_map = {e.get("variable_name", ""): e.get("estimate", "") for e in env_estimates_raw}
        pairs = []
        for var_name, perception in env_perceptions.items():
            est = est_map.get(var_name, "")
            if not perception or not est or not var_name:
                continue
            pairs.append({"variable_name": var_name, "perception": perception, "estimate": est})
        if not pairs:
            return []

        if self.llm.is_dry_run:
            # dry-run：简单文本对比，差异非空即报偏差
            return [
                ImplicitSignal(
                    signal_type="env_perception_bias",
                    description=f"（dry-run）用户感知与系统估计可能存在差异，需进一步核对",
                    evidence=f"感知：{p['perception']} | 估计：{p['estimate']}",
                    related_variable=p["variable_name"],
                )
                for p in pairs
            ]

        pair_text = "\n".join(
            f"- {p['variable_name']}：用户感知=「{p['perception']}」 vs 系统估计=「{p['estimate']}」"
            for p in pairs
        )
        messages = [
            {"role": "system", "content": ENV_BIAS_PROMPT},
            {"role": "user", "content": f"【环境双值对比】\n{pair_text}"},
        ]
        data = self.llm.chat_json(messages, temperature=0.2, max_tokens=1200)
        biases = data.get("biases", [])
        signals = []
        for b in biases:
            direction = b.get("direction", "unclear")
            magnitude = b.get("gap_magnitude", "low")
            if direction == "consistent" or magnitude == "low":
                continue  # 无显著偏差，不产出信号
            interp = b.get("interpretation", "") or f"用户对该环境变量的感知与系统估计存在 {direction} 偏差"
            signals.append(ImplicitSignal(
                signal_type="env_perception_bias",
                description=f"环境认知偏差（{direction}/{magnitude}）：{interp}",
                evidence=f"感知：{b.get('perception','')} | 估计：{b.get('estimate','')}",
                related_variable=b.get("variable_name", ""),
            ))
        return signals

    # 编排 ----------------------------------------------------------------
    def collect(
        self,
        framework: VariableFramework,
        answer_fn: Callable[[str], str],
    ) -> InfoMatrix:
        """执行双通道采集，返回完整信息矩阵。"""
        goal: Goal = framework.goal
        explicit = self.collect_explicit(framework, answer_fn)
        env_estimates = self.estimate_environment(framework, explicit)
        all_explicit = explicit + env_estimates
        implicit = self.analyze_implicit(framework, all_explicit)
        return InfoMatrix(
            goal=goal,
            framework=framework,
            explicit_answers=all_explicit,
            implicit_signals=implicit,
        )

    # ------------------------------------------------------------------
    @staticmethod
    def _dry_run(answers: list[ExplicitAnswer]) -> list[ImplicitSignal]:
        if not answers:
            return []
        return [
            ImplicitSignal(
                signal_type="attribution_style",
                description="（dry-run）从回答推断的归因倾向示例",
                evidence=answers[0].answer[:40],
                related_variable=answers[0].variable_name,
            )
        ]
