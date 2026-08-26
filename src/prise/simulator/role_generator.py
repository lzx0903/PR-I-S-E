"""角色生成器：从用户目标+档案生成仿真 Agent 群体。

借鉴 MiroFish 阶段二「智能体演化」：从种子材料生成有人设的 Agent。
PR.I.S.E. 改造：
  - 用户自己（self）：big_five 直接从档案提取，接地，缓解 LLM 羊群效应
  - 利益相关方（stakeholder）：LLM 生成 1-2 个关键他者（HR/竞争者/导师…）
  - 环境（environment）：1 个事件注入器角色
MVP 规模：3-4 个角色（vs MiroFish 千级），成本降 2-3 个数量级。
"""

from __future__ import annotations

import json

from prise.llm.client import LLMClient
from prise.models.schemas import Goal, VariableFramework
from prise.simulator.models import AgentPersona, BigFive

SYSTEM_PROMPT = """你是 PR.I.S.E. 仿真角色生成器。
任务：基于用户目标的转化链和档案，为「目标达成模拟器」生成关键角色。

生成要求：
1. self_big_five：从用户档案摘要提取大五分数（O/C/E/A/N，0-100）。档案无明确数据时给中值 50，并在内心标注「估算」。
2. stakeholders：优先为转化链中带守门人的转化（gatekeeper 不是「自己」）生成对应 Agent——
   每个守门人转化对应一个角色，relation_to_goal 写明它把守哪个转化。每个含：
   - id：短标识，如 hr1、advisor1
   - name：角色名
   - archetype：一句话原型，如「挑剔的 HR 主管」
   - stance：对用户目标的态度 support/obstruct/neutral
   - obstruct_frequency：发动概率 0-1（挑剔 HR 0.8，流程慢 HR 0.4，supportive 导师 0.7）
   - obstruct_intensity：阻挠/支持强度 0-1（严厉 HR 0.9，软阻挠 0.5，强力支持 0.8）
   - relation_to_goal：与目标的关系（注明把守的转化名）
   stakeholder 的 big_five 留空（由 stance+frequency+intensity 驱动，规则引擎不依赖其人格）。
   无守门人转化时才退回「凭目标自由生成 1-2 个关键他者」。

诚实约束：只生成与转化链直接相关的角色，不凑数。frequency/intensity 要与 archetype 一致
（「挑剔」→高频高强度，「流程慢」→低频中强度），且要与该转化的守门人性质一致
（把关严格的守门人 frequency/intensity 偏高，流程性守门人偏低）。

输出 JSON：
{
  "self_big_five": {"O":..,"C":..,"E":..,"A":..,"N":..},
  "stakeholders": [
    {"id":"hr1","name":"...","archetype":"...","stance":"...","obstruct_frequency":0.7,"obstruct_intensity":0.8,"relation_to_goal":"把守转化「简历通过筛选」..."}
  ]
}
只输出 JSON，不要额外文字。"""


def generate_personas(
    goal: Goal,
    framework: VariableFramework,
    profile_context: str,
    llm: LLMClient,
) -> list[AgentPersona]:
    """生成仿真角色群体（self + stakeholders + environment）。"""
    if llm.is_dry_run:
        return _dry_run_personas(goal)

    # 转化链（第一性原理拆解）：守门人转化 → 对应仿真角色
    chain_desc = (
        "\n".join(
            f"- {t.name}：{t.gap_desc}；守门人：{t.gatekeeper or '自己'}；"
            f"不确定性：{t.uncertainty_source}"
            for t in framework.transformations
        )
        or "（L0 未提供转化链）"
    )
    sys_vars_desc = [
        f"{v.name}({v.sub_type})" if v.sub_type else v.name
        for v in framework.system_variables
    ]
    user_msg = (
        f"【用户目标】{goal.raw_input}\n"
        f"【结果定义】{framework.result_definition}\n"
        f"【目标类型】{goal.problem_type}\n"
        f"【用户档案摘要】{profile_context or '（无档案，大五用中值 50 估算）'}\n"
        f"【转化链（按依赖顺序）】\n{chain_desc}\n"
        f"【个人变量】{[v.name for v in framework.personal_variables]}\n"
        f"【系统变量（含 sub_type）】{sys_vars_desc}"
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]
    data = llm.chat_json(messages, temperature=0.4, max_tokens=800)

    # 用户自己：big_five 接地
    bf = BigFive(**{k: float(v) for k, v in data.get("self_big_five", {}).items()})
    self_persona = AgentPersona(
        id="self",
        name="用户自己",
        role="self",
        big_five=bf,
        stance="support",  # 自己当然支持自己目标
        archetype=f"档案接地（O={bf.O:.0f}/C={bf.C:.0f}/E={bf.E:.0f}/A={bf.A:.0f}/N={bf.N:.0f}）",
        relation_to_goal="目标达成者",
    )

    stakeholders = [
        AgentPersona(
            id=s.get("id", f"stk{i}"),
            name=s.get("name", ""),
            role="stakeholder",
            archetype=s.get("archetype", ""),
            stance=s.get("stance", "neutral"),
            obstruct_frequency=float(s.get("obstruct_frequency", 0.5)),
            obstruct_intensity=float(s.get("obstruct_intensity", 0.5)),
            relation_to_goal=s.get("relation_to_goal", ""),
        )
        for i, s in enumerate(data.get("stakeholders", []))
    ]

    # 环境角色（事件注入器）
    env_persona = AgentPersona(
        id="env",
        name="环境因子",
        role="environment",
        archetype="市场/政策/运气综合",
        stance="neutral",
        relation_to_goal="外部不可控扰动",
    )

    return [self_persona, *stakeholders, env_persona]


def _dry_run_personas(goal: Goal) -> list[AgentPersona]:
    """无 API Key 时的默认角色，便于本地跑通。"""
    return [
        AgentPersona(
            id="self",
            name="用户自己",
            role="self",
            big_five=BigFive(O=60, C=55, E=45, A=50, N=65),
            stance="support",
            archetype="（dry-run）中偏焦虑型",
            relation_to_goal="目标达成者",
        ),
        AgentPersona(
            id="hr1",
            name="HR 主管",
            role="stakeholder",
            archetype="（dry-run）挑剔的招聘方",
            stance="obstruct",
            obstruct_frequency=0.8,
            obstruct_intensity=0.9,
            relation_to_goal="把关录用决策",
        ),
        AgentPersona(
            id="env",
            name="环境因子",
            role="environment",
            archetype="（dry-run）市场供需",
            stance="neutral",
            relation_to_goal="外部扰动",
        ),
    ]
