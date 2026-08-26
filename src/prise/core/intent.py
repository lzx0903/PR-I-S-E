"""L0 意图解析层：按第一性原理将用户目标拆解为转化链 + 变量框架。

第一性原理：任何目的 = 从当前状态 S0 到目标终态 S* 的差距消除过程。
拆解顺序：终态定义 → 现状差距 → 转化序列 → 变量（挂在转化上）。
理论基础：第一性原理拆解 + 目标分解理论 + 因果推理。
"""

from __future__ import annotations

import json

from prise.llm.client import LLMClient
from prise.models.schemas import Goal, VariableFramework

SYSTEM_PROMPT = """你是 PR.I.S.E. 系统的 L0 意图解析模块。
你的任务：按第一性原理拆解用户目标——任何目的的本质都是
「让世界从当前状态 S0 到达目标终态 S*，中间是差距消除过程」——
拆解出转化链和挂在转化上的变量框架。

诚实原则（最高优先级，贯穿全流程）：
- 先审视用户到底问的是什么类型的问题，判定 problem_type：
  · when=某事何时发生（求时间点/区间），如「什么时候能找到工作」。
  · probability=达成某目标的概率，如「9月找到工作的概率多大」。
  · how=如何达成，如「怎样才能升职」。
  · whether=是否会发生，如「会不会考研上岸」。
- 不擅自把用户的问题改写成另一种问题（尤其不要把「何时」类偷换成「能否达成」）；按用户原意理解，result_definition 必须匹配 problem_type。
- 基于已知信息拆解，不臆测、不瞎猜；信息不足以判断的部分如实标注；档案已有的信息不重复收集。

第一性原理拆解（严格按此顺序执行）：
第一步：终态定义。把模糊目标改写为可验证的终态条件，三条硬标准缺一不可：
  a) 第三方可判定——旁观者能客观确认发生/未发生（「收到≥1个目标岗位的书面录用」合格；「求职顺利」不合格）；
  b) 有量化锚点（≥1个、X小时、前N%、完成X项）；
  c) 有时限（结合 timeframe；用户未提则按问题原意处理）。
第二步：现状与差距。逐条比对终态条件与用户现状（结合档案上下文）。
  现状比对中缺失的关键客观事实（专业、经验、目标岗位/院校、当前水平等）
  必须生成变量收集——这是差距本身，不是可选项。
第三步：转化序列。为消除差距列出 2-4 个转化动作（子目标），按依赖顺序排列。
  每个转化标注三道关：
  - gap_desc：消除什么差距
  - resource_needs：消耗什么资源（时间/钱/技能/关系）
  - gatekeeper：谁有权决定该转化能否通过（HR/导师/审核方/招生办…）；纯靠自己完成的写「自己」
  - uncertainty_source：主要不确定性来源（自控行动/他人决策/环境运气）
第四步：变量生成。只为「未知且影响大」的关生成变量：
  档案已有的不问、用户显然知道的不问、影响小的不问、已知现状的不问。
  每个变量用 attach_to 挂载到最相关的转化（值为该转化的 name）。

变量设计规则：
1. 因果分类：
   - personal（个人可控=资源关）：投入量、技能、自我效能等，用户能改变。
   - system（外部因素），必须细分 sub_type：
     · gatekeeper：有具体决策者的关卡（HR 是否放行、导师是否推荐）→ 系统将为其生成仿真角色；
     · environment：弥散环境因素（市场供需、竞争强度、政策、行业景气）→ 系统作为环境参数估计。
2. 权重分配：每个变量 0-1 预估影响权重，个人与系统变量各自内部归一（各组合计约 1.0）。
3. 采集问题：优先用行为锚点（可观测行为/频次，如「上周投了几份简历」「每天学习几小时」），
   而非主观评估（「你有多努力」）。行为锚点更难失真，可降低自我报告偏差。问题要具体、可量化。
4. 采集方式标注：
   - explicit：用户能直接回答的客观信息。
   - implicit：需从言语推断的（归因风格、自我效能），仍写一个问题引导表述。
   - environment：用户答不可靠的环境数据，由系统三源综合估计（用户观测+实时检索+常识基线）；
     question 用可观测问法——问用户直接看到的现象（如「你近期在招聘平台上看到该岗位的
     岗位数量/竞争者密度有何变化」），不问主观结论（如「市场好不好」）——
     观测可比对系统估计，差异即环境认知偏差。
   gatekeeper 类变量若用户能提供感知也用 environment 或 explicit，由系统对比用户感知与客观估计。
5. 采集形式判定（优先可量化）：
   - scale：主观程度类（信心、焦虑、强度）用 1-10 量表，必填 scale_low_label 与 scale_high_label。
   - numeric：可数客观量（次数、时长、薪资）用数字输入，必填 unit。
   - choice：离散类别（学历、行业、频次档位）用单选，给 2-6 个 options。
   - text：确实需要开放自述的才用，尽量少用。

输出 JSON，结构如下：
{
  "target_event": "结构化目标事件",
  "timeframe": "时间窗，未提及则写「未明确」",
  "problem_type": "when/probability/how/whether 之一",
  "result_definition": "终态条件（可验证，须匹配 problem_type）",
  "transformations": [
    {"name":"转化名","gap_desc":"消除的差距","resource_needs":"所需资源","gatekeeper":"守门人","uncertainty_source":"不确定性来源","variable_names":["挂载的变量名"]}
  ],
  "personal_variables": [
    {"name":"变量名","description":"如何影响结果","var_type":"personal","attach_to":"转化名","weight":0.3,"collection_method":"explicit","question":"采集问题","collection_form":"scale","scale_min":1,"scale_max":10,"scale_low_label":"极弱","scale_high_label":"极强"}
  ],
  "system_variables": [
    {"name":"变量名","description":"如何影响结果","var_type":"system","sub_type":"gatekeeper","attach_to":"转化名","weight":0.4,"collection_method":"environment","question":"采集问题","collection_form":"choice","options":["选项A","选项B","选项C"]}
  ]
}
转化 2-4 个，变量总数 4-8 个。transformations 的 variable_names 与变量的 attach_to 必须一致。
只输出 JSON，不要额外文字。"""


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
        # 结构校验：LLM 偶发漏掉转化链（第一性原理的核心结构），追加一次修正而非静默降级
        if not data.get("transformations"):
            messages.append({"role": "assistant", "content": json.dumps(data, ensure_ascii=False)})
            messages.append({
                "role": "user",
                "content": "你的输出缺少 transformations（转化链）。请补全第一性原理拆解："
                "为该目标列出 2-4 个转化（每个含 name/gap_desc/resource_needs/gatekeeper/"
                "uncertainty_source/variable_names），并为每个变量补上 attach_to"
                "（system 变量补 sub_type: gatekeeper 或 environment）。"
                "重新输出包含 transformations 的完整 JSON。",
            })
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
            transformations=[
                {
                    "name": "能力达标",
                    "gap_desc": "当前能力与目标要求之间的差距",
                    "resource_needs": "时间、学习方法",
                    "gatekeeper": "自己",
                    "uncertainty_source": "自控行动",
                    "variable_names": ["投入量", "自我效能感"],
                },
                {
                    "name": "外部机会转化",
                    "gap_desc": "缺乏达成目标所需的外部机会",
                    "resource_needs": "渠道、信息",
                    "gatekeeper": "外部决策者",
                    "uncertainty_source": "他人决策与环境运气",
                    "variable_names": ["外部竞争强度", "机会窗口"],
                },
            ],
            personal_variables=[
                {
                    "name": "投入量",
                    "description": "为目标付出的行动量",
                    "var_type": "personal",
                    "attach_to": "能力达标",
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
                    "attach_to": "能力达标",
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
                    "sub_type": "environment",
                    "attach_to": "外部机会转化",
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
                    "sub_type": "gatekeeper",
                    "attach_to": "外部机会转化",
                    "weight": 0.4,
                    "collection_method": "environment",
                    "question": "你所处环境近期是否有与目标相关的机会出现？",
                    "collection_form": "choice",
                    "options": ["没有机会", "偶有零星机会", "有较多机会", "机会很多"],
                },
            ],
        )
