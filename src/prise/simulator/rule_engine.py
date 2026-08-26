"""规则引擎：人格→决策映射，不调 LLM。

这是 PR.I.S.E. 仿真器的成本核心：Agent 决策走查表+简单逻辑，
而非 MiroFish 那样每步调 LLM（成本线性涨、慢）。

心理学依据（大五→行为倾向，Costa & McCrae 五因素模型）：
  - 高 N（神经质）→ 焦虑、风险厌恶、易退缩、疲劳累积快
  - 高 C（尽责性）→ 坚持、计划、推进力强
  - 高 E（外向性）→ 主动社交争取机会
  - 高 A（宜人性）→ 合作、妥协
  - 高 O（开放性）→ 创新、试新方法（pivot）

输出每步对 user_progress 的 delta（推进为正、阻挠为负）。
"""

from __future__ import annotations

import random
from typing import Literal

from prise.simulator.models import AgentPersona, AgentState

Action = Literal["advance", "hold", "retreat", "support", "obstruct", "neutral"]


def decide_self(persona: AgentPersona, state: AgentState, rng: random.Random):
    """用户自己 Persona 决策：基于大五计算推进力 vs 阻力。

    返回 (action, progress_delta, fatigue_delta, log)

    参数标定：中值人格（全 50）每步净推进≈5.0，30 步可累积≈150，
    足以越过 100 达成线，保证「正常人格+无外部阻力」基线达成率合理。
    偏离中值的人格差异通过 C/E/O/N 系数叠加。
    """
    bf = persona.big_five or _default_bf()
    # base drive：保证中值人格也能稳定推进（否则永远卡在 0）
    base = 5.0
    # 驱动力：尽责性(主) + 外向(次) + 开放(辅)，偏离中值 50 起算
    drive = base + (bf.C - 50) * 0.10 + (bf.E - 50) * 0.05 + (bf.O - 50) * 0.03
    # 焦虑阻力：神经质
    anxiety = (bf.N - 50) * 0.05
    # 疲劳惩罚：累积越多越拖累，但加 cap 防止焦虑螺旋无限累积
    fatigue_penalty = min(state.fatigue, 8.0) * 0.1
    # 运气扰动
    luck = rng.uniform(-2.5, 2.5)
    net = drive - anxiety - fatigue_penalty + luck

    if net > 1.0:
        action, delta = "advance", min(net, 8.0)
        fatigue_delta = 0.5
    elif net > -1.0:
        action, delta = "hold", rng.uniform(0, 1.0)
        fatigue_delta = 0.2
    else:
        action, delta = "retreat", max(net, -3.0)
        # 高神经质者退缩更易进入焦虑螺旋，疲劳累积更快
        fatigue_delta = 1.0 + (bf.N - 50) * 0.02
    log = f"[{action}] net={net:.2f} drive={drive:.2f} anxiety={anxiety:.2f}"
    return action, delta, fatigue_delta, log


def decide_stakeholder(persona: AgentPersona, rng: random.Random):
    """利益相关方决策：stance + frequency + intensity 三参数驱动。

    三个参数都由 LLM 生成角色时定（基于角色原型），规则引擎只读不算：
      - stance: 方向 support/obstruct/neutral
      - obstruct_frequency: 发动概率 0-1（挑剔 HR 0.8 vs 流程慢 HR 0.4）
      - obstruct_intensity: 阻挠强度 0-1（严厉 HR 0.9 vs 软阻挠 0.5）

    留空档让 self 推进有机会累积，否则每步压制 = 必然卡死。
    """
    stance = persona.stance
    freq = persona.obstruct_frequency
    inten = persona.obstruct_intensity
    if stance == "support":
        if rng.random() < freq:
            # 支持：强度 0→轻微(0.3~0.5)，强度 1→强支持(0.5~1.5)
            action, delta = "support", rng.uniform(0.3 + 0.2 * inten, 0.5 + 1.0 * inten)
        else:
            action, delta = "neutral", rng.uniform(-0.3, 0.3)
    elif stance == "obstruct":
        if rng.random() < freq:
            # 阻挠：强度 0→轻微(-0.3~-0.5)，强度 1→强阻挠(-0.5~-2.0)
            action, delta = "obstruct", -rng.uniform(0.3 + 0.2 * inten, 0.5 + 1.5 * inten)
        else:
            action, delta = "neutral", rng.uniform(-0.3, 0.3)
    else:
        action, delta = "neutral", rng.uniform(-0.5, 0.5)
    log = f"[{action}] stance={stance} freq={freq:.2f} inten={inten:.2f}"
    return action, delta, 0.1, log


def random_event(rng: random.Random):
    """环境随机事件（市场/政策/运气）。

    返回 (delta, description)
    """
    r = rng.random()
    if r < 0.15:  # 15% 正面
        return rng.uniform(1.0, 3.0), "环境利好（市场回暖/机会增多）"
    if r < 0.30:  # 15% 负面
        return rng.uniform(-3.0, -1.0), "环境利空（竞争加剧/政策收紧）"
    return 0.0, "环境平稳"


def _default_bf():
    """无 big_five 时的中值回退。"""
    from prise.simulator.models import BigFive

    return BigFive()
