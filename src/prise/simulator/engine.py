"""蒙特卡洛仿真引擎：跑 N 次，统计达成概率。

借鉴 MiroFish「simulation-as-reasoning 仿真即推理」范式：
不问一个 LLM「能不能达成」，而是造一个微型世界让它自己演化 N 次，统计达成率。

但与 MiroFish 不同：
  - 规模：3-4 角色 × 20 步 × 50 次（vs 千级 Agent × 千轮）
  - 成本：Agent 决策走规则引擎（rule_engine.py），不每步调 LLM
  - 接地：用户 Persona 用大五档案驱动，缓解 LLM 羊群效应
  - 概率：蒙特卡洛给真实分布，非 LLM 拍脑袋数字

输出 MonteCarloResult，供 L4 predictor 填充 baseline.probability。
"""

from __future__ import annotations

import random
from collections import Counter

from prise.simulator.models import (
    AgentPersona,
    AgentState,
    MonteCarloResult,
    SimulationRunResult,
    SimulationState,
)
from prise.simulator.rule_engine import decide_self, decide_stakeholder, random_event

DEFAULT_MAX_STEPS = 32
DEFAULT_RUNS = 50


def run_once(
    personas: list[AgentPersona],
    max_steps: int,
    seed: int,
) -> SimulationRunResult:
    """单次仿真：时间步进，各 Agent 决策→更新 user_progress→判断达成。"""
    rng = random.Random(seed)
    state = SimulationState(
        agent_states=[AgentState(persona=p) for p in personas],
    )
    log: list[str] = []

    for step in range(1, max_steps + 1):
        state.step = step
        step_delta = 0.0
        log.append(f"--- 步 {step} ---")

        for agent_state in state.agent_states:
            persona = agent_state.persona
            if persona.role == "self":
                action, delta, fat, action_log = decide_self(persona, agent_state, rng)
            elif persona.role == "environment":
                # 环境角色走随机事件，不进 agent 决策
                continue
            else:
                action, delta, fat, action_log = decide_stakeholder(persona, rng)

            agent_state.progress += delta
            agent_state.fatigue = max(0.0, agent_state.fatigue + fat)
            agent_state.history.append(action_log)
            step_delta += delta
            log.append(f"{persona.name}: {action_log} (Δ{delta:+.2f})")

        # 环境随机事件
        env_delta, env_desc = random_event(rng)
        step_delta += env_delta
        state.events.append(env_desc)
        log.append(f"环境: {env_desc} (Δ{env_delta:+.2f})")

        # 累积并夹紧到 [0, 100]
        state.user_progress = max(0.0, min(100.0, state.user_progress + step_delta))

        # 达成判断
        if state.user_progress >= 100.0:
            state.goal_achieved = True
            state.achieved_step = step
            break

    # 蒙特卡洛看自然分布，不设硬阻断：跑满步数后按最终进度归类阻断原因
    if not state.goal_achieved:
        if state.user_progress < 30.0:
            state.blocker = "全程推进乏力，目标距离过远"
        else:
            state.blocker = f"时间窗耗尽，最终进度 {state.user_progress:.0f}/100"

    return SimulationRunResult(
        run_id=seed,
        achieved=state.goal_achieved,
        achieved_step=state.achieved_step,
        final_progress=state.user_progress,
        key_blocker="" if state.goal_achieved else state.blocker,
        event_log=log,
    )


def run_monte_carlo(
    personas: list[AgentPersona],
    max_steps: int = DEFAULT_MAX_STEPS,
    n: int = DEFAULT_RUNS,
) -> MonteCarloResult:
    """跑 N 次仿真，统计达成概率与时间分布。

    参数：
      n: 蒙特卡洛次数，MVP 默认 50（成本可控）
      max_steps: 单次最大步数，MVP 默认 20
    """
    results = [run_once(personas, max_steps, seed=i) for i in range(n)]
    achieved = [r for r in results if r.achieved]
    prob = len(achieved) / n if n else 0.0

    # 时间分布：达成步数分桶
    time_dist: dict[str, int] = {}
    for r in achieved:
        if r.achieved_step is None:
            continue
        bucket = _step_bucket(r.achieved_step, max_steps)
        time_dist[bucket] = time_dist.get(bucket, 0) + 1

    # 阻断原因 Top 3
    blockers = Counter(r.key_blocker for r in results if r.key_blocker).most_common(3)
    mean_final = sum(r.final_progress for r in results) / n if n else 0.0

    return MonteCarloResult(
        total_runs=n,
        achieved_count=len(achieved),
        probability=prob,
        time_distribution=time_dist,
        key_blockers=blockers,
        mean_final_progress=mean_final,
    )


def _step_bucket(step: int, max_steps: int) -> str:
    """把步数分到 5 步一桶的区间标签。"""
    # 桶宽 5，从 1 开始
    start = ((step - 1) // 5) * 5 + 1
    end = start + 4
    return f"{start}-{end}步"


# 对外便捷入口（L4 调用） ======================================
def simulate(
    personas: list[AgentPersona],
    max_steps: int = DEFAULT_MAX_STEPS,
    n: int = DEFAULT_RUNS,
) -> MonteCarloResult:
    """L4 predictor 调用入口。"""
    return run_monte_carlo(personas, max_steps, n)
