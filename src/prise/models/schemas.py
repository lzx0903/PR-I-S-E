"""PR.I.S.E. 数据模型。

数据流：Goal ->(L0)-> VariableFramework ->(L1)-> InfoMatrix ->(L5)-> AdviceResult

理论基础标注在各字段注释中，确保每一步都对应明确的理论支撑。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# ===== L0：意图解析层输出 =====

class Goal(BaseModel):
    """用户入口输入。

    理论基础：目标设定理论 (Locke & Latham)——明确目标比模糊焦虑更易导向行动。
    """

    raw_input: str = Field(..., description="用户原始表述，如「我9月能找到工作吗？」")
    target_event: str = Field("", description="结构化的目标事件")
    timeframe: str = Field("", description="预期时间窗，如「9月内」")
    problem_type: Literal["when", "probability", "how", "whether"] = Field(
        "probability",
        description="问题类型：when=何时发生(求时间点/区间); "
        "probability=达成某目标的概率; how=如何达成; whether=是否会发生",
    )
    profile_context: str = Field("", description="用户档案摘要（基本信息/背景/人格），作为 L0 与环境估计的上下文")


class Variable(BaseModel):
    """影响目标结果的一个因素。"""

    name: str = Field(..., description="变量名，如「投递数量」「自我效能感」")
    description: str = Field("", description="该变量如何影响结果的简要说明")
    var_type: Literal["personal", "system"] = Field(
        ..., description="personal=个人可控因素; system=外部环境因素"
    )
    sub_type: Literal["gatekeeper", "environment", ""] = Field(
        "",
        description="system 变量细分：gatekeeper=有具体决策者的关卡（→仿真器生成对应角色）; "
        "environment=弥散环境因素（→仿真器环境参数）; personal 变量留空",
    )
    attach_to: str = Field(
        "", description="挂载的转化名（L0 转化链中某 Transformation 的 name），空=未挂载"
    )
    weight: float = Field(0.0, ge=0, le=1, description="对结果的预估影响权重 0-1")
    # 采集方式：显性问答 / 隐性推断 / 环境数据
    collection_method: Literal["explicit", "implicit", "environment"] = Field(
        "explicit", description="L1 采集该变量的方式"
    )
    # L1 通道A 要问用户的问题
    question: str = Field("", description="向用户采集该变量值时的提问")
    # 采集形式：决定前端渲染什么控件，把开放回答量化
    collection_form: Literal["scale", "numeric", "choice", "text"] = Field(
        "text", description="scale=1-10量表滑块; numeric=数字输入; choice=单选; text=开放文本"
    )
    unit: str = Field("", description="numeric 的单位，如「份/周」「小时/天」")
    scale_min: int = Field(1, description="scale 最低分")
    scale_max: int = Field(10, description="scale 最高分")
    scale_low_label: str = Field("", description="scale 低分端标签，如「极不自信」")
    scale_high_label: str = Field("", description="scale 高分端标签，如「非常自信」")
    options: list[str] = Field(default_factory=list, description="choice 的可选项列表")


class Transformation(BaseModel):
    """第一性原理拆解的一个转化动作：消除一项差距的子过程。

    任何目的 = 从当前状态 S0 到目标终态 S* 的差距消除过程；
    差距被拆为若干转化动作，每个转化要过三道关——
    资源（够不够）、约束（谁有权决定）、不确定性（有多不可控）。
    """

    name: str = Field(..., description="转化名，如「简历通过筛选」")
    gap_desc: str = Field("", description="该转化要消除的差距")
    resource_needs: str = Field("", description="所需资源：时间/钱/技能/关系")
    gatekeeper: str = Field(
        "", description="谁有权决定该转化能否通过（HR/导师/审核方…）；纯靠自己写「自己」"
    )
    uncertainty_source: str = Field(
        "", description="主要不确定性来源：自控行动/他人决策/环境运气"
    )
    variable_names: list[str] = Field(
        default_factory=list, description="挂载到该转化的变量名列表"
    )


class VariableFramework(BaseModel):
    """L0 输出：目标拆解后的变量框架。

    理论基础：第一性原理拆解（终态→差距→转化→三道关）+ 目标分解理论
    + 因果推理——把「能否达成 X」拆为转化链上的变量集合，再决定采集什么信息。
    """

    goal: Goal
    result_definition: str = Field(
        "", description="对「达成目标」的操作化定义（终态条件集），可验证"
    )
    transformations: list[Transformation] = Field(
        default_factory=list, description="转化链：差距消除的动作序列（按依赖顺序）"
    )
    personal_variables: list[Variable] = Field(
        default_factory=list, description="个人可控因素清单"
    )
    system_variables: list[Variable] = Field(
        default_factory=list, description="外部环境/系统因素清单"
    )

    @property
    def all_variables(self) -> list[Variable]:
        return self.personal_variables + self.system_variables


# ===== L1：信息采集层输出 =====

class ExplicitAnswer(BaseModel):
    """通道A：用户显性提供的某个变量的值。"""

    variable_name: str
    question: str
    answer: str


class ImplicitSignal(BaseModel):
    """通道B：从用户言语中捕捉到的隐性信号。

    理论基础：Kelley 归因理论（协变模型：一致性/区别性/共识性）+
    高语境沟通分析——捕捉用户没有直接表达但隐含在表述中的信息。
    """

    signal_type: Literal[
        "attribution_style",  # 归因风格：内控/外控倾向
        "emotion",  # 情绪信号：焦虑/回避/积极
        "avoidance_point",  # 回避点：刻意绕开的话题
        "logic_gap",  # 逻辑断裂点：前后矛盾或跳跃
        "self_efficacy",  # 自我效能感线索
        "self_report_conflict",  # 自报矛盾：自报值与隐性信号不一致（疑似印象管理/社会赞许性偏差）
        "env_perception_bias",  # 环境认知偏差：用户对环境的主观感知与系统客观估计不一致
    ]
    description: str = Field("", description="信号含义解读")
    evidence: str = Field("", description="支撑该解读的原话片段")
    related_variable: str = Field(
        "", description="该信号关联的变量名（可空）"
    )


class EnvironmentAssessment(BaseModel):
    """单个环境变量的综合判定。

    三源（用户观测 + 实时检索 + LLM 常识）综合后，
    LLM 输出该环境变量对目标达成的偏向度 env_bias（-1 到 +1），
    -1=严峻/不利，0=中性，+1=有利/顺遂。
    env_bias 直接传入仿真器，偏移运气分布——
    使预测对环境有记忆，而非纯随机。
    """

    variable_name: str = Field(..., description="环境变量名")
    question: str = Field("", description="估计方向（来自 L0 变量定义）")
    user_observation: str = Field("", description="用户结构化观测（空=未提供）")
    web_search_summary: str = Field("", description="实时检索摘要（空=未配置/无结果）")
    llm_commonsense: str = Field("", description="LLM 常识估计（仅训练知识，不含前两源）")
    estimate: str = Field("", description="三源综合判定结论（档位或区间）")
    env_bias: float = Field(
        0.0, ge=-1.0, le=1.0,
        description="综合偏向度 -1~+1，正=有利，负=不利，0=中性",
    )
    confidence: Literal["低", "中", "高"] = Field(
        "中", description="判定置信度（源多且一致则高）"
    )
    basis: str = Field("", description="env_bias 综合依据说明")


class InfoMatrix(BaseModel):
    """L1 输出：完整信息矩阵 = 显性回答 + 隐性信号 + 环境判定。

    理论基础：生态瞬时评估 (EMA)——在自然语境中采集信息，而非一次性问卷。
    环境判定三源综合借鉴多源信息融合原则，避免单一源（尤其 LLM 常识）的时效性盲区。
    """

    goal: Goal
    framework: VariableFramework
    explicit_answers: list[ExplicitAnswer] = Field(default_factory=list)
    implicit_signals: list[ImplicitSignal] = Field(default_factory=list)
    env_assessments: list[EnvironmentAssessment] = Field(
        default_factory=list,
        description="环境变量综合判定（三源 → env_bias），供仿真器接地",
    )


# ===== L2：描述层输出 =====

class VariableSnapshot(BaseModel):
    """单个变量的现状快照。

    理论基础：描述性统计——把模糊回答结构化为可对比的数值/标签。
    """

    variable_name: str = Field(..., description="变量名")
    current_value: str = Field("", description="当前值（从用户回答结构化提取）")
    target_threshold: str = Field(
        "", description="达成目标所需的目标阈值/水平"
    )
    gap: str = Field("", description="差距描述：当前 vs 阈值")
    gap_status: Literal["不足", "接近", "达标", "超出", "未知"] = Field(
        "未知", description="差距状态"
    )
    trend: str = Field(
        "首次评估，无历史趋势",
        description="趋势（单次无历史数据时标注）",
    )


class DescriptionResult(BaseModel):
    """L2 输出：现状快照。

    理论基础：描述性统计 + 时间序列可视化——
    将信息矩阵转化为结构化、可对比的现状描述。
    """

    goal: Goal
    snapshots: list[VariableSnapshot] = Field(
        default_factory=list, description="各变量现状快照"
    )
    overall_status: str = Field("", description="整体现状一句话总结")


# ===== L3：解释层输出 =====

class AttributionWeight(BaseModel):
    """单个因素的因果归因权重。

    理论基础：Kelley 归因理论（协变模型）——
    基于一致性（consistency）、区别性（distinctiveness）、
    共识性（consensus）判断某因素归因权重。
    """

    factor: str = Field(..., description="因素名")
    factor_type: Literal["personal", "system"] = Field(
        ..., description="个人因素 or 系统因素"
    )
    weight: float = Field(0.0, ge=0, le=1, description="因果权重 0-1")
    consistency: str = Field("", description="一致性分析：该因素是否一贯如此")
    distinctiveness: str = Field("", description="区别性分析：是否仅在此情境出现")
    consensus: str = Field("", description="共识性分析：他人是否也面临此因素")
    reasoning: str = Field("", description="归因推理")


class LeverageVariable(BaseModel):
    """关键杠杆变量：对结果影响最大且可改变。

    理论基础：Kelley 归因 + 交互作用分析——
    从所有变量中识别「高影响 + 可变」的杠杆点，
    供 L4 干预预测和 L5 行动建议聚焦。
    """

    variable_name: str = Field(..., description="变量名")
    impact: str = Field("", description="对结果的影响程度，如「高」")
    mutability: Literal["高", "中", "低"] = Field(
        "中", description="可变性：用户能否改变它"
    )
    reasoning: str = Field("", description="为何是杠杆变量")


class ExplanationResult(BaseModel):
    """L3 输出：因果归因解释。

    理论基础：Kelley 归因理论 + 交互作用分析。
    回答「为什么会是现在这个状态」：
    分离个人因素 vs 系统因素，识别杠杆变量和交互作用。
    """

    goal: Goal
    personal_weight: float = Field(
        0.0, ge=0, le=1, description="个人因素总权重"
    )
    system_weight: float = Field(
        0.0, ge=0, le=1, description="系统因素总权重"
    )
    attribution_weights: list[AttributionWeight] = Field(
        default_factory=list, description="各因素因果权重"
    )
    leverage_variables: list[LeverageVariable] = Field(
        default_factory=list, description="关键杠杆变量名单"
    )
    interaction_effects: str = Field(
        "", description="个人×系统的交互作用（协同或抵消）"
    )
    reasoning: str = Field("", description="整体归因推理")


# ===== L4：预测层输出 =====

class Scenario(BaseModel):
    """一个预测场景（基线或干预）。

    理论基础：概率预测 + 干预分析 + 贝叶斯更新——
    对比「保持现状」与「改变某变量」两种走向。
    """

    name: str = Field(..., description="场景名，如「基线」「干预A」")
    is_baseline: bool = Field(False, description="是否为基线（保持现状）场景")
    probability: float = Field(0.0, ge=0, le=1, description="达成目标的预估概率 0-1")
    probability_label: str = Field("", description="定性概率，如「较低」「中等」")
    key_factors: list[str] = Field(
        default_factory=list, description="该场景下的关键影响因素"
    )
    reasoning: str = Field("", description="为什么是这个概率的推理")
    intervention_variable: str = Field(
        "", description="干预场景所改变的变量名（基线为空）"
    )
    time_range: str = Field(
        "", description="时间区间预测（problem_type=when 时用，如「60-75岁」「3-6个月内」）；"
        "非何时类问题留空",
    )


class ControllableVariable(BaseModel):
    """用户可控制以加速目标达成的变量。

    理论基础：控制点理论 (Locus of Control)——
    区分内控（可改变）与外控（不可改变），聚焦内控行动。
    """

    variable_name: str = Field(..., description="变量名")
    current_state: str = Field("", description="该变量当前状态")
    controllability: Literal["高", "中", "低"] = Field(
        "中", description="用户对该变量的可控程度"
    )
    potential_impact: str = Field(
        "", description="改变该变量对目标的潜在影响，如「+15%」"
    )
    suggested_direction: str = Field(
        "", description="建议调整方向，如「从每周1次提升到每周4次」"
    )


class SimulationSummary(BaseModel):
    """蒙特卡洛仿真摘要（借鉴 MiroFish「仿真即推理」范式，个人微观改造）。

    概率来自规则引擎驱动的蒙特卡洛 N 次仿真，非 LLM 估算；
    规则引擎是大五→决策映射的简化模型，诚实标注其近似性。
    回答用户核心三问：能否实现(概率)/何时实现(时间分布)/为何未达(瓶颈)。
    """

    total_runs: int = Field(0, description="蒙特卡洛仿真总次数")
    achieved_count: int = Field(0, description="达成目标的次数")
    probability: float = Field(
        0.0, ge=0, le=1, description="达成概率 = achieved/total"
    )
    env_bias: float = Field(
        0.0, ge=-1.0, le=1.0,
        description="本次仿真使用的环境判定（-1~+1，来自通道 C 三源综合），"
        "作为环境演化的初始条件——结果可追溯",
    )
    env_state_ratio: dict[str, float] = Field(
        default_factory=dict,
        description="环境演化统计：顺风/平稳/逆风各状态步数占比，"
        "来自马尔可夫状态机的轨迹汇总——回答「目标窗口期环境如何发展」",
    )
    time_distribution: dict[str, int] = Field(
        default_factory=dict,
        description="达成步数区间->次数，回答「何时实现」",
    )
    key_blockers: list[tuple[str, int]] = Field(
        default_factory=list,
        description="[(阻断原因, 次数)] Top3，回答「为何未达」",
    )
    mean_final_progress: float = Field(
        0.0, description="未达成者平均最终进度（0-100）"
    )
    method_note: str = Field(
        "蒙特卡洛多智能体仿真（规则引擎驱动，借鉴 MiroFish 仿真即推理范式）",
        description="方法说明，诚实标注近似性",
    )


class PredictionResult(BaseModel):
    """L4 输出：预测结果。

    理论基础：概率预测 + 干预分析 + 贝叶斯更新 + 蒙特卡洛仿真。
    baseline.probability 优先采用仿真概率（接地），LLM 负责推理与干预场景。
    """

    goal: Goal
    baseline: Scenario = Field(..., description="基线场景：保持现状的预测")
    interventions: list[Scenario] = Field(
        default_factory=list, description="干预场景列表"
    )
    controllable_variables: list[ControllableVariable] = Field(
        default_factory=list, description="可控变量排序"
    )
    confidence: Literal["低", "中", "高"] = Field(
        "中", description="预测置信度"
    )
    reasoning: str = Field("", description="整体预测推理")
    simulation: SimulationSummary | None = Field(
        None, description="蒙特卡洛仿真摘要（启用仿真器时填充，概率接地）"
    )


# ===== L5：建议层输出 =====

class ActionCard(BaseModel):
    """一条可执行的行动建议。

    理论基础：决策科学 + 助推理论 (Thaler & Sunstein) +
    自我效能理论 (Bandura)——建议要具体、可执行、低门槛，
    且始终把控制权留给用户。
    """

    title: str = Field(..., description="一句话行动标题")
    expected_probability_lift: str = Field(
        "", description="预期对目标概率的提升，如「+15%」"
    )
    time_cost: str = Field("", description="时间成本，如「每天30分钟」")
    difficulty: Literal["低", "中", "高"] = Field("中", description="执行难度")
    steps: list[str] = Field(default_factory=list, description="具体步骤")
    rationale: str = Field("", description="为什么这条建议有效")
    theory_basis: str = Field("", description="理论依据")
    priority: int = Field(0, ge=1, description="优先级，1=最高")


class AdviceResult(BaseModel):
    """L5 输出：行动建议集合。"""

    summary: str = Field("", description="对用户现状的一句话总结")
    action_cards: list[ActionCard] = Field(default_factory=list, description="按优先级排序的行动卡")
    disclaimer: str = Field(
        default="系统是决策副驾，不是自动导航——最终选择权在你手里。",
        description="控制权提示",
    )
