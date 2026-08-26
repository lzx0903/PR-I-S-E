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


def decide_self(
    persona: AgentPersona,
    state: AgentState,
    rng: random.Random,
    env_level: float = 0.0,
):
    """用户自己 Persona 决策：基于大五计算推进力 vs 阻力。

    返回 (action, progress_delta, fatigue_delta, log)

    参数标定：中值人格（全 50）每步净推进≈5.0，30 步可累积≈150，
    足以越过 100 达成线，保证「正常人格+无外部阻力」基线达成率合理。
    偏离中值的人格差异通过 C/E/O/N 系数叠加。

    env_level（当前环境水平，-1~+1，由 EnvironmentStateMachine 演化给出）
    平移运气分布：顺风（+）好运概率增大、逆风（-）反之——
    用户的好运厄运跟随环境演化，而非固定参数。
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
    # 运气扰动：随当前环境水平平移（顺风步 +1.5，逆风步 -1.5）
    luck = rng.uniform(-2.5, 2.5) + env_level * 1.5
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


class EnvironmentStateMachine:
    """环境演化状态机：仿真世界内生的环境子系统（马尔可夫三态）。

    环境不是静态参数，而是有初始条件、有演化规律、有路径依赖的动态系统：
      - 初始条件：通道 C 的 env_bias（三源综合判定）抽样初始状态
        ——「把初始环境交给仿真器」；
      - 惯性：状态保持率 ~0.75，景气/低迷倾向持续（真实环境的持续期特征，
        几何分布），而不是每步独立抽签大起大落；
      - 演化：状态按转移概率游走，一次 run 内环境可由顺转逆（路径依赖），
        bias 决定转移倾向——顺风环境 bias 正则顺风更持久、逆风更易缓解；
      - 事件：每步按当前状态抽样利好/利空（顺风期利好 35% vs 利空 5%），
        事件幅度随状态强弱变化。

    完全规则驱动，不调 LLM：蒙特卡洛 N 次跑得起，转移参数可标定可解释，
    事件日志可追溯环境轨迹（如「平稳→顺风→顺风→逆风」）。
    """

    TAILWIND = "顺风"
    NEUTRAL = "平稳"
    HEADWIND = "逆风"
    _LEVEL = {TAILWIND: 1.0, NEUTRAL: 0.0, HEADWIND: -1.0}

    def __init__(self, env_bias: float, rng: random.Random):
        """初始状态由 env_bias 抽样：bias=+1 → 60% 起手顺风，bias=-1 镜像。"""
        b = max(-1.0, min(1.0, env_bias))
        self.env_bias = b
        p_tail = max(0.0, min(0.9, 0.25 + 0.35 * b))
        p_head = max(0.0, min(0.9, 0.25 - 0.35 * b))
        r = rng.random()
        if r < p_tail:
            self.state = self.TAILWIND
        elif r < p_tail + p_head:
            self.state = self.HEADWIND
        else:
            self.state = self.NEUTRAL

    @property
    def level(self) -> float:
        """当前环境数值水平（+1/0/-1），供 self 运气平移。"""
        return self._LEVEL[self.state]

    def step(self, rng: random.Random) -> tuple[float, str]:
        """演化一步并抽样环境事件。返回 (delta, description)。"""
        self._transition(rng)
        return self._sample_event(rng)

    def _transition(self, rng: random.Random) -> None:
        """状态转移：惯性为主，env_bias 调节保持强度与转向倾向。"""
        b = self.env_bias
        if self.state == self.TAILWIND:
            stay = max(0.5, min(0.9, 0.75 + 0.10 * b))   # 顺风环境 bias 正更持久
            to_head = max(0.02, 0.06 - 0.04 * b)          # 直接转逆风=急剧恶化，小概率
            r = rng.random()
            if r < stay:
                pass
            elif r < stay + to_head:
                self.state = self.HEADWIND
            else:
                self.state = self.NEUTRAL
        elif self.state == self.HEADWIND:
            stay = max(0.5, min(0.9, 0.75 - 0.10 * b))   # bias 正则逆风更易缓解
            to_tail = max(0.02, 0.06 + 0.04 * b)          # 直接转顺风=急剧好转，小概率
            r = rng.random()
            if r < stay:
                pass
            elif r < stay + to_tail:
                self.state = self.TAILWIND
            else:
                self.state = self.NEUTRAL
        else:  # NEUTRAL
            stay = 0.70
            to_tail = max(0.02, 0.15 + 0.08 * b)
            to_head = max(0.02, 0.15 - 0.08 * b)
            r = rng.random()
            if r < stay:
                pass
            elif r < stay + to_tail:
                self.state = self.TAILWIND
            else:
                self.state = self.HEADWIND

    def _sample_event(self, rng: random.Random) -> tuple[float, str]:
        """按当前状态抽样事件：顺风利好多且强，逆风利空多且强。"""
        if self.state == self.TAILWIND:
            if rng.random() < 0.35:
                return rng.uniform(1.5, 3.5), "环境利好（顺风期：机会增多）"
            if rng.random() < 0.05:
                return -rng.uniform(1.0, 2.0), "环境利空（顺风期的小波折）"
        elif self.state == self.HEADWIND:
            if rng.random() < 0.05:
                return rng.uniform(1.0, 2.0), "环境利好（逆风期的喘息）"
            if rng.random() < 0.35:
                return -rng.uniform(1.5, 3.5), "环境利空（逆风期：竞争加剧/政策收紧）"
        else:
            if rng.random() < 0.15:
                return rng.uniform(1.0, 3.0), "环境利好（偶发机会）"
            if rng.random() < 0.15:
                return -rng.uniform(1.0, 3.0), "环境利空（偶发阻力）"
        return 0.0, "环境平稳"


def _default_bf():
    """无 big_five 时的中值回退。"""
    from prise.simulator.models import BigFive

    return BigFive()
