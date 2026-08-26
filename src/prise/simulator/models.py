"""仿真器内部数据模型。

不直接对外暴露（对外摘要走 schemas.SimulationSummary）。
设计参考 MiroFish 的 Agent 人设 + OASIS 社交仿真，但做个人微观改造：
- 规模：3-7 个关键角色（vs MiroFish 千级群体）
- 接地：用户 Persona 用真实大五档案驱动（缓解 LLM 羊群效应）
- 成本：Agent 决策走规则引擎，不每步调 LLM
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class BigFive(BaseModel):
    """大五人格分数（0-100）。

    O=开放性 C=尽责性 E=外向性 A=宜人性 N=神经质
    """

    O: float = 50.0
    C: float = 50.0
    E: float = 50.0
    A: float = 50.0
    N: float = 50.0


class AgentPersona(BaseModel):
    """一个仿真角色的人设。

    role:
      - self: 用户自己，big_five 来自档案，接地
      - stakeholder: 利益相关方（HR/竞争者/导师/伴侣…），由 LLM 生成
      - environment: 环境因子角色（市场/政策），作为事件注入器

    stance + frequency + intensity 三者共同决定 stakeholder 行为：
      - stance: 方向（support/obstruct/neutral）
      - obstruct_frequency: 发动概率 0-1（挑剔 HR 0.8 vs 流程慢 HR 0.4）
      - obstruct_intensity: 阻挠强度 0-1（严厉 HR 0.9 vs 软阻挠 0.5）
    这样 LLM 生成角色时就定下「怎么阻挠」，规则引擎只读不算。
    """

    id: str
    name: str = ""
    role: Literal["self", "stakeholder", "environment"] = "stakeholder"
    archetype: str = Field("", description="角色原型一句话，如「挑剔的 HR 主管」")
    big_five: BigFive | None = None  # self 必填，stakeholder 可空（用 stance 驱动）
    stance: Literal["support", "obstruct", "neutral"] = Field(
        "neutral", description="对用户目标的态度"
    )
    obstruct_frequency: float = Field(
        0.5, ge=0, le=1, description="阻挠/支持发动概率 0-1，由 LLM 基于角色原型生成"
    )
    obstruct_intensity: float = Field(
        0.5, ge=0, le=1, description="阻挠/支持强度 0-1，由 LLM 基于角色原型生成"
    )
    decision_bias: str = Field("", description="决策偏好描述，供规则引擎参考")
    relation_to_goal: str = Field("", description="与用户目标的关系")


class AgentState(BaseModel):
    """仿真中某个 Agent 的运行时状态。"""

    persona: AgentPersona
    progress: float = 0.0  # 该 Agent 对用户目标推进/阻挠的累积贡献
    fatigue: float = 0.0  # 疲劳/压力累积（高神经质累积更快）
    history: list[str] = Field(default_factory=list, description="每步动作日志")


class SimulationState(BaseModel):
    """一次仿真的全局状态。"""

    step: int = 0
    user_progress: float = 0.0  # 0-100，达到 100 视为目标达成
    agent_states: list[AgentState] = Field(default_factory=list)
    events: list[str] = Field(default_factory=list, description="每步环境事件日志")
    goal_achieved: bool = False
    achieved_step: int | None = None
    blocked: bool = False  # 是否陷入不可达（连续多步 progress 倒退）
    blocker: str = ""


class SimulationRunResult(BaseModel):
    """单次仿真结果。"""

    run_id: int
    achieved: bool
    achieved_step: int | None = None
    final_progress: float = 0.0
    key_blocker: str = ""
    event_log: list[str] = Field(default_factory=list)
    env_state_counts: dict[str, int] = Field(
        default_factory=dict,
        description="本次 run 环境状态步数统计 {'顺风':n,'平稳':n,'逆风':n}",
    )


class MonteCarloResult(BaseModel):
    """N 次仿真的统计汇总。"""

    total_runs: int
    achieved_count: int
    probability: float = Field(0.0, description="achieved/total，达成概率")
    time_distribution: dict[str, int] = Field(
        default_factory=dict,
        description="达成步骤区间->次数，如 {'1-5步':3,'6-10步':7}",
    )
    key_blockers: list[tuple[str, int]] = Field(
        default_factory=list, description="[(阻断原因, 出现次数)] 按频次降序"
    )
    mean_final_progress: float = 0.0
    env_state_ratio: dict[str, float] = Field(
        default_factory=dict,
        description="环境演化统计：各状态步数占比（顺风/平稳/逆风），"
        "来自马尔可夫状态机的轨迹汇总",
    )
    method_note: str = Field(
        "蒙特卡洛多智能体仿真（规则引擎驱动，借鉴 MiroFish 仿真即推理范式；"
        "环境为内生马尔可夫演化，初始条件来自通道 C 三源综合判定）",
        description="方法说明，诚实标注",
    )
