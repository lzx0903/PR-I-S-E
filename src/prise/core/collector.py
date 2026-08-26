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
    EnvironmentAssessment,
    ExplicitAnswer,
    Goal,
    InfoMatrix,
    ImplicitSignal,
    VariableFramework,
)
from prise.search import SearchClient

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


ENV_ESTIMATE_PROMPT = """你是 PR.I.S.E. 系统的环境判定模块（通道 C）。
任务：对环境/系统变量（市场供需、竞争强度、政策、行业景气等）做综合判定。
你最多会拿到三类信息源，按可信度排序：
1. 实时检索（若有）：联网搜索到的当前公共信息——最接近「现在」，优先采信；
2. 用户观测（若有）：用户身处环境的直接观察（看到的岗位数、身边人去向等）——
   新鲜但经主观过滤（样本小、可能带情绪），采信时打折扣；
3. 你的训练知识（常识基线）：可能过时，仅作兜底与交叉验证，并如实标注时效局限。

综合原则：
- 源之间冲突时，明确说明冲突、给出你更信任谁及理由，不硬凑一致。
- 某源缺席就标注缺席，不虚构该源的内容（如没有检索结果就写「检索未覆盖」）。
- 不编造精确数字；不确定给区间或档位（如「中等偏紧」）。
- 分源留痕：llm_commonsense 只写你仅凭训练知识（不借助前两源）会下的判断，
  estimate 写三源综合后的最终判定——两者可能不同，不同恰说明时效信息起了作用。
- env_bias 量化：该环境变量对目标达成的综合偏向度，-1（非常不利，如市场急剧收缩）
  到 +1（非常有利，如政策强风口），0 为中性。必须与 estimate 文字结论方向一致。
- confidence：源多且相互印证→高；仅单一源或源间冲突→低/中。

输出 JSON：
{
  "estimates": [
    {"variable_name":"变量名","question":"估计方向","llm_commonsense":"仅凭训练知识的判断","estimate":"三源综合判定（档位或区间）","env_bias":0.0,"confidence":"低/中/高","basis":"综合依据（注明各源分别说了什么、冲突如何处理、env_bias 为何是这个值）"}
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

    # 通道C：环境综合判定（用户观测 + 实时检索 + 常识基线）---------------
    def estimate_environment(
        self,
        framework: VariableFramework,
        explicit_answers: list[ExplicitAnswer],
        env_observations: dict[str, str] | None = None,
    ) -> list[ExplicitAnswer]:
        """对 environment 变量做三源综合判定（结构化回答形式）。

        理论基础：环境数据不应单独依赖用户自报（样本小、有偏差），
        也不应单独依赖 LLM 常识（时效性盲区）——三源交叉综合，
        输出带 env_bias 的量化判定，供仿真器环境接地。
        """
        raw = self.estimate_environment_raw(framework, explicit_answers, env_observations)
        return [
            ExplicitAnswer(
                variable_name=e.variable_name,
                question=e.question,
                answer=(
                    f"（系统判定·{e.confidence}置信·环境偏向"
                    f"{e.env_bias:+.1f}）{e.estimate}"
                ),
            )
            for e in raw
        ]

    def estimate_environment_raw(
        self,
        framework: VariableFramework,
        explicit_answers: list[ExplicitAnswer],
        env_observations: dict[str, str] | None = None,
    ) -> list[EnvironmentAssessment]:
        """环境变量三源综合判定，返回 EnvironmentAssessment 列表。

        信息源：
          1. 实时检索：SearchClient（Tavily/博查），每个环境变量一次独立检索；
          2. 用户观测：env_observations（结构化控件采集，可空）；
          3. LLM 常识：由判定 prompt 综合时兜底（llm_commonsense 分源留痕）。
        无搜索 Key / 检索失败时自动退化为二源，不阻塞。
        """
        env_observations = env_observations or {}
        env_vars = [
            v for v in framework.all_variables
            if v.collection_method == "environment"
        ]
        if not env_vars:
            return []
        if self.llm.is_dry_run:
            return [
                EnvironmentAssessment(
                    variable_name=v.name,
                    question=v.question,
                    user_observation=env_observations.get(v.name, ""),
                    estimate="中等",
                    env_bias=0.0,
                    confidence="低",
                    basis="（dry-run）示例判定（无检索、无观测）",
                )
                for v in env_vars
            ]

        # 源1：实时检索（每变量一次，上限 5 个控制时延）
        searcher = SearchClient()
        search_results: dict[str, list[dict]] = {}
        if searcher.enabled:
            for v in env_vars[:5]:
                query = f"{framework.goal.raw_input} {v.name}".strip()
                results = searcher.search(query)
                if results:
                    search_results[v.name] = results

        # 源2：用户观测
        obs_lines = []
        for v in env_vars:
            obs = env_observations.get(v.name, "").strip()
            if obs:
                obs_lines.append(f"- {v.name}：{obs}")
        obs_text = "\n".join(obs_lines) if obs_lines else "（用户未提供观测）"

        # 源1 检索结果文本化
        if search_results:
            search_text = "\n".join(
                f"### {name} 的实时检索结果：\n"
                + "\n".join(
                    f"- [{r.get('title', '')}] {r.get('snippet', '')}"
                    for r in results
                )
                for name, results in search_results.items()
            )
        else:
            search_text = "（实时检索未配置或无结果——判定退化为用户观测+常识基线）"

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
            {
                "role": "user",
                "content": (
                    f"【已知上下文】\n{context}\n\n"
                    f"【需要判定的环境变量】\n{var_list}\n\n"
                    f"【源2：用户观测】\n{obs_text}\n\n"
                    f"【源1：实时检索】\n{search_text}"
                ),
            },
        ]
        data = self.llm.chat_json(messages, temperature=0.3, max_tokens=2000)
        estimates = data.get("estimates", [])

        # 组装 EnvironmentAssessment：代码填 user_observation/web_search_summary（已知事实），
        # LLM 填 llm_commonsense/estimate/env_bias/basis（判定结果）
        assessments: list[EnvironmentAssessment] = []
        for e in estimates:
            name = str(e.get("variable_name", "")).strip()
            try:
                bias = max(-1.0, min(1.0, float(e.get("env_bias", 0.0) or 0.0)))
            except (TypeError, ValueError):
                bias = 0.0
            results = search_results.get(name, [])
            search_summary = "；".join(
                f"{r.get('title', '')}：{r.get('snippet', '')}" for r in results[:3]
            )
            assessments.append(
                EnvironmentAssessment(
                    variable_name=name,
                    question=e.get("question", ""),
                    user_observation=env_observations.get(name, ""),
                    web_search_summary=search_summary,
                    llm_commonsense=e.get("llm_commonsense", ""),
                    estimate=e.get("estimate", ""),
                    env_bias=bias,
                    confidence=e.get("confidence", "中"),
                    basis=e.get("basis", ""),
                )
            )
        return assessments

    # 通道D：环境认知偏差检测（用户感知 vs 系统估计）----------------------
    def detect_env_bias(
        self,
        framework: VariableFramework,
        env_perceptions: dict[str, str],
        env_estimates_raw: list[EnvironmentAssessment],
    ) -> list[ImplicitSignal]:
        """对比用户对环境的主观感知与系统客观估计，生成环境认知偏差信号。

        理论基础：可得性偏差 + 乐观/悲观偏差——用户对环境的感知常系统性偏离
        客观情况；差异本身是隐性信号，提示 L3/L4 对该用户的环境认知打折扣。
        仅对用户实际填写了感知（非空）的变量进行对比。
        """
        if not env_perceptions or not env_estimates_raw:
            return []
        est_map = {e.variable_name: e.estimate for e in env_estimates_raw}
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
        """执行双通道采集，返回完整信息矩阵（含环境判定）。"""
        goal: Goal = framework.goal
        explicit = self.collect_explicit(framework, answer_fn)
        env_assessments = self.estimate_environment_raw(framework, explicit)
        env_estimates = [
            ExplicitAnswer(
                variable_name=e.variable_name,
                question=e.question,
                answer=f"（系统判定·{e.confidence}置信）{e.estimate}",
            )
            for e in env_assessments
        ]
        all_explicit = explicit + env_estimates
        implicit = self.analyze_implicit(framework, all_explicit)
        return InfoMatrix(
            goal=goal,
            framework=framework,
            explicit_answers=all_explicit,
            implicit_signals=implicit,
            env_assessments=env_assessments,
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
