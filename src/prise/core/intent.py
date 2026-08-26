"""L0 意图解析层：将用户模糊目标拆解为变量框架。

理论基础：目标分解理论 (goal decomposition) + 因果推理 (causal reasoning)。
「我想预测 X」→ 结果操作化定义 + 个人变量清单 + 系统变量清单 + 权重 + 采集问题。
"""

from __future__ import annotations

from prise.llm.client import LLMClient
from prise.models.schemas import Goal, VariableFramework

SYSTEM_PROMPT = """你是 PR.I.S.E. 系统的 L0 意图解析模块。
你的任务：先审视用户问题的真实意图，再拆解为可验证的变量框架。

诚实原则（最高优先级，贯穿全流程）：
- 先审视用户到底问的是什么类型的问题，判定 problem_type：
  · when=某事何时发生（求时间点/区间），如「什么时候能找到工作」「什么时候会去世」。
  · probability=达成某目标的概率，如「9月找到工作的概率多大」。
  · how=如何达成，如「怎样才能升职」。
  · whether=是否会发生，如「会不会考研上岸」。
- 不擅自把用户的问题改写成另一种问题（尤其不要把「何时」类偷换成「能否达成」）；按用户原意理解，result_definition 必须匹配 problem_type。
- 基于已知变量推断，不臆测、不瞎猜；信息不足以判断的部分如实标注「信息不足」；回答要准确、具体，不用模糊话术搪塞。

科学原则：
1. 操作化定义——把模糊目标转为可验证的结果标准（什么算「达成」），且必须匹配 problem_type。
2. 因果分解——判断该结果由哪些因素决定，分为：
   - personal（个人可控因素）：用户自身能改变的因素，如投入量、技能、自我效能感。
   - system（系统/环境因素）：外部不可控或半可控的因素，如市场供需、竞争强度、政策。
3. 权重分配——给每个变量一个 0-1 的预估影响权重，个人变量与系统变量权重各自内部归一（各组合计约 1.0）。
4. 背景信息变量（必含）——变量框架必须包含达成该目标所需的关键客观背景信息，不能只有态度/投入类变量。
   例如求职目标必须含「专业背景」「目标岗位/行业」「相关经验」等具体信息变量（choice 或 numeric 形式）；
   考研目标必须含「目标院校/专业」「当前水平」等。若用户档案中已明确给出某背景信息（见档案上下文），
   则该变量可省略或降权；档案没有的必须生成对应 explicit 变量来收集，问题要具体（如「你的专业是？」而非「你的背景如何」）。
5. 采集问题——为每个变量写一个用户能回答的具体问题，用于 L1 信息采集。
   优先用行为锚点（可观测的具体行为/频次，如「上周投了几份简历」「每天学习几小时」），
   而非主观评估（「你有多努力」「你觉得自己怎么样」）。行为锚点比主观判断更难失真、更难伪装，
   可降低自我报告偏差（自我服务偏差、社会赞许性偏差、达克效应）。问题要具体、可量化，避免「你觉得呢」式开放提问。
6. 采集方式标注：
   - explicit：用户能直接回答的客观信息。
   - implicit：需要从用户言语中推断的（如归因风格、自我效能），这类变量仍写一个问题引导用户表述。
   - environment：外部环境数据（市场供需、竞争强度、政策、行业景气等），用户通常不清楚或回答不可靠。
     这类变量不问用户，由 L1 系统自动估计。仍写一个 question 作为系统估计方向的描述（如「该地区该岗位的市场供需」）。
7. 采集形式判定（把开放回答量化，避免模糊文字，优先用可量化的形式）：
   - scale：主观程度类变量（信心、焦虑、匹配度、强度等）用 1-10 量表，必填 scale_low_label 与 scale_high_label。
   - numeric：可数客观量（次数、时长、薪资、人数等）用数字输入，必填 unit。
   - choice：离散类别（是/否、学历、行业、频次档位）用单选，给 2-6 个 options。
   - text：确实需要开放自述的（如归因风格）才用文本，尽量少用。

输出 JSON，结构如下：
{
  "target_event": "结构化目标事件",
  "timeframe": "时间窗，未提及则写「未明确」",
  "problem_type": "when/probability/how/whether 之一",
  "result_definition": "达成目标的可验证标准（须匹配 problem_type）",
  "personal_variables": [
    {"name":"变量名","description":"如何影响结果","var_type":"personal","weight":0.3,"collection_method":"explicit","question":"采集问题","collection_form":"scale","scale_min":1,"scale_max":10,"scale_low_label":"极弱","scale_high_label":"极强"}
  ],
  "system_variables": [
    {"name":"变量名","description":"如何影响结果","var_type":"system","weight":0.4,"collection_method":"environment","question":"采集问题","collection_form":"choice","options":["选项A","选项B","选项C"]}
  ]
}
变量总数控制在 4-8 个，确保覆盖主要因果路径但不冗余。只输出 JSON，不要额外文字。"""


class IntentParser:
    """L0：意图解析。"""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    def parse(self, goal: Goal) -> VariableFramework:
        """解析用户目标，返回变量框架。"""
        if self.llm.is_dry_run:
            return self._dry_run(goal)

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"用户目标：{goal.raw_input}"
                + (f"\n\n【用户档案（上下文，让变量框架贴合该用户）】{goal.profile_context}" if goal.profile_context else "")},
        ]
        data = self.llm.chat_json(messages, temperature=0.2, max_tokens=2048)
        goal.problem_type = data.get("problem_type", "probability")
        goal.target_event = data.get("target_event", goal.target_event)
        goal.timeframe = data.get("timeframe", goal.timeframe)
        data["goal"] = goal.model_dump()
        return VariableFramework.model_validate(data)

    # ------------------------------------------------------------------
    @staticmethod
    def _dry_run(goal: Goal) -> VariableFramework:
        """无 API Key 时的示例框架，便于本地跑通流程。"""
        return VariableFramework(
            goal=goal,
            result_definition="（dry-run）用户在指定时间窗内达成目标的可验证标准",
            personal_variables=[
                {
                    "name": "投入量",
                    "description": "为目标付出的行动量",
                    "var_type": "personal",
                    "weight": 0.3,
                    "collection_method": "explicit",
                    "question": "过去一周你为这个目标做了几次具体行动？",
                    "collection_form": "numeric",
                    "unit": "次/周",
                },
                {
                    "name": "自我效能感",
                    "description": "对自身达成目标的信心",
                    "var_type": "personal",
                    "weight": 0.2,
                    "collection_method": "implicit",
                    "question": "你觉得自己有多大把握达成这个目标？",
                    "collection_form": "scale",
                    "scale_min": 1,
                    "scale_max": 10,
                    "scale_low_label": "极不自信",
                    "scale_high_label": "非常自信",
                },
            ],
            system_variables=[
                {
                    "name": "外部竞争强度",
                    "description": "环境中同类的竞争密度",
                    "var_type": "system",
                    "weight": 0.4,
                    "collection_method": "environment",
                    "question": "你感知到的竞争强度如何？",
                    "collection_form": "scale",
                    "scale_min": 1,
                    "scale_max": 10,
                    "scale_low_label": "几乎没有竞争",
                    "scale_high_label": "竞争极其激烈",
                },
                {
                    "name": "机会窗口",
                    "description": "目标达成的外部时机是否开放",
                    "var_type": "system",
                    "weight": 0.4,
                    "collection_method": "environment",
                    "question": "你所处环境近期是否有与目标相关的机会出现？",
                    "collection_form": "choice",
                    "options": ["没有机会", "偶有零星机会", "有较多机会", "机会很多"],
                },
            ],
        )
