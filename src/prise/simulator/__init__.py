"""PR.I.S.E. 目标达成模拟器。

借鉴 MiroFish「仿真即推理」范式，改造为个人微观场景：
  - 角色生成器：用户档案接地 + 利益相关方 LLM 生成
  - 规则引擎：大五→决策映射，不每步调 LLM（成本核心）
  - 蒙特卡洛引擎：跑 N 次统计达成概率/时间分布/瓶颈

回答用户核心三问：能否实现 / 何时实现 / 怎么更容易。
"""

from __future__ import annotations

from prise.simulator.engine import run_monte_carlo, simulate
from prise.simulator.models import AgentPersona, BigFive, MonteCarloResult
from prise.simulator.role_generator import generate_personas

__all__ = [
    "AgentPersona",
    "BigFive",
    "MonteCarloResult",
    "generate_personas",
    "run_monte_carlo",
    "simulate",
]
