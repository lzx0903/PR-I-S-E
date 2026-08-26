# PR.I.S.E.

[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)

> **P**rediction & **R**easoning for **I**nsight, **S**upport & **E**valuation —— 行为预测与辅助决策系统

把「我能不能 / 什么时候 / 怎样才能达成 X」这类模糊目标，拆解为可验证的变量框架，经过信息采集、归因、预测，最终给出可执行的行动建议。系统始终把控制权留给用户——是决策副驾，不是自动导航。

---

## 核心特性

- **六层闭环架构** L0 意图解析 → L1 信息采集 → L2 现状描述 → L3 因果归因 → L4 趋势预测 → L5 行动建议
- **第一性原理拆解（L0）** 任何目的 = 从当前状态 S₀ 到目标终态 S* 的差距消除过程。L0 按四步脚手架拆解：终态定义（第三方可判定 / 量化锚点 / 时限）→ 现状差距 → 转化链（每个转化标注守门人、所需资源、不确定性来源）→ 变量挂载到转化。领域知识只是材料，结构是原理——求职、考研、健康目标共用同一套拆解逻辑
- **蒙特卡洛仿真器（L4）** 概率不靠 LLM 拍脑袋：规则引擎驱动的多智能体仿真（MVP 规模 3-4 角色 vs 学术界千级，成本降 2-3 个数量级），输出达成概率、时间分布、Top3 瓶颈、环境演化占比。仿真角色与 L0 转化链的守门人显式对齐
- **人格归一化层** 支持大五 / 荣格八维 / MBTI 三套系统导入，统一归一化为大五供仿真器接地：大五优先（实测 > 自填），无大五时八维换算（N 维无对应取中值，不臆造），MBTI 仅作参考项不参与计算
- **问题类型识别** 自动判定 `when`(何时发生) / `probability`(达成概率) / `how`(如何达成) / `whether`(是否发生)，按类型输出不同形式的结果（时间区间 vs 概率 vs 行动路径），不擅自改写用户问题
- **量化采集** 把开放回答拆为 `scale`(1-10 量表) / `numeric`(数字) / `choice`(单选) / `text`(文本)，优先用行为锚点（可观测频次）降低自我报告偏差
- **双通道信息采集** 通道 A 显性问答 + 通道 B 隐性信号（归因风格 / 情绪 / 回避点 / 逻辑断裂 / 自我效能 / 自报矛盾）
- **环境三源综合判定（通道 C）** 环境变量不依赖单一来源：用户观测（可观测问法采集，问现象不问结论）+ 实时检索（Tavily / 博查，无 Key 优雅降级为二源）+ LLM 常识基线，三源交叉综合输出 `env_bias`（-1~+1 环境偏向度）与置信度；源间冲突明示不硬凑，每个变量分源留痕（各自说了什么、如何综合）
- **环境内生演化（马尔可夫状态机）** 环境不是静态参数，而是仿真世界的一等公民：`env_bias` 作为**初始条件**抽样初始状态，之后顺风 / 平稳 / 逆风三态按惯性（~0.75 保持率）+ 转移概率游走——环境有演化规律、有路径依赖（一次仿真内可由顺转逆，实测 45% 的 run 出现急剧转折），用户的运气与环境事件跟随当前状态而非固定参数
- **环境认知偏差检测（通道 D）** 用户感知 vs 系统判定对比，差异产出 `env_perception_bias` 信号；判定置信度加权聚合（高 1.0 / 中 0.6 / 低 0.3）后传入仿真器
- **深层档案库** 观测层（每次 L1 信号沉淀）→ 历史层（预测记录）→ 模式层（LLM 提炼稳定画像，如「习惯性高估自我效能」，可信度高于自报），系统越用越懂用户
- **用户档案模块** 基本信息 / 背景 / 人格（自填滑块 + 量表实测两条路径），作为 L0 框架生成与环境估计的个性化上下文
- **诚实约束** 基于已知变量推断，不臆测；信息不足如实标注「信息不足」与置信度
- **双运行模式** CLI 交互 + Web 可视化界面（SSE 流式输出各层结果）

---

## 架构图

### 六层闭环主流程

```mermaid
flowchart TD
    U([用户目标]) --> L0
    subgraph PR["PR.I.S.E. 六层闭环"]
        L0["L0 意图解析<br/>第一性原理：终态定义 → 差距 → 转化链（守门人）→ 变量挂载"]
        L1["L1 信息采集<br/>通道A 显性 + 通道B 隐性 + 环境双值"]
        L2["L2 现状描述<br/>变量快照：当前值 / 目标阈值 / 差距 / 趋势"]
        L3["L3 因果归因<br/>Kelley 协变：个人×系统权重 + 杠杆变量"]
        L4["L4 趋势预测<br/>蒙特卡洛仿真接地 + 基线/干预场景 + 可控变量"]
        L5["L5 行动建议<br/>助推理论 + 自我效能 → 行动卡"]
        L0 --> L1 --> L2 --> L3 --> L4 --> L5
    end
    L5 -->|可执行行动反馈| U
    P[用户档案<br/>基本信息/背景/人格归一化大五/深层档案] -.->|个性化上下文| L0
    P -.->|人格接地| L4
```

### L0 第一性原理拆解

```mermaid
flowchart LR
    G([目的]) --> S["终态定义 S*<br/>第三方可判定 · 量化锚点 · 时限"]
    S --> D["差距 Δ<br/>现状逐条比对"]
    D --> T["转化链 T₁→T₂→T₃<br/>每个转化标注三道关"]
    T --> V["变量挂载<br/>只为未知且影响大的关生成"]
    subgraph GATE["三道关"]
        R[资源：时间/钱/技能/关系]
        K[约束：谁有权决定（守门人）]
        UN[不确定性：自控行动/他人决策/环境运气]
    end
    T -.-> GATE
    V --> SIM[仿真器：守门人转化 → 对应角色<br/>环境判定 env_bias → 演化初始条件]
```

### L1 信息采集：双通道 + 环境三源判定

```mermaid
flowchart LR
    subgraph A[通道A 显性]
        A1[行为锚点量化问答]
    end
    subgraph B[通道B 隐性]
        B1[LLM 言语分析]
        B1 --> B2[归因风格/情绪/回避点<br/>逻辑断裂/自我效能/自报矛盾]
    end
    subgraph C[通道C 环境三源综合判定]
        C1[源1 用户观测<br/>可观测问法]
        C2[源2 实时检索<br/>Tavily/博查]
        C3[源3 LLM 常识基线]
        C1 --> C4[三源交叉综合<br/>env_bias -1~+1 + 置信度 + 分源留痕]
        C2 --> C4
        C3 --> C4
    end
    subgraph D[通道D 偏差检测]
        D1[用户感知 vs 系统判定]
        D1 --> D2[env_perception_bias<br/>环境认知偏差信号]
    end
    A1 --> M[InfoMatrix 信息矩阵]
    B2 --> M
    C4 --> M
    D2 --> M
    M --> L2[L2 现状描述]
    M -.->|env_bias 置信度加权聚合| E[仿真器环境演化<br/>马尔可夫状态机初始条件]
```

### L4 仿真器：环境内生演化

```mermaid
flowchart LR
    EB([env_bias 初始条件<br/>通道C 三源综合]) --> SM[EnvironmentStateMachine<br/>马尔可夫三态]
    SM --> S1[顺风：利好35%/利空5%]
    SM --> S2[平稳：偶发事件]
    SM --> S3[逆风：利空35%/利好5%]
    S1 & S2 & S3 -->|每步转移 惯性~0.75| SM
    S1 & S2 & S3 -->|当前状态平移运气分布| SELF[self 决策]
    S1 & S2 & S3 -->|从当前状态抽样事件| PROG[进度累积]
    SELF --> PROG
    PROG --> MC[蒙特卡洛 ×50<br/>概率/时间分布/瓶颈/环境占比]
```

---

## 目录结构

```
PR-I-S-E/
├── src/prise/
│   ├── core/                  # 六层核心逻辑
│   │   ├── intent.py          # L0 意图解析（第一性原理四步拆解）
│   │   ├── collector.py       # L1 信息采集（四通道）
│   │   ├── describer.py       # L2 现状描述
│   │   ├── explainer.py       # L3 因果归因
│   │   ├── predictor.py       # L4 趋势预测（仿真概率接地）
│   │   └── advisor.py         # L5 行动建议
│   ├── simulator/             # 蒙特卡洛仿真器（规则引擎驱动，零 LLM 成本）
│   │   ├── models.py          # BigFive / AgentPersona / MonteCarloResult 数据模型
│   │   ├── role_generator.py  # 角色生成：守门人转化 → 仿真角色
│   │   ├── rule_engine.py     # 大五→决策映射 + EnvironmentStateMachine 环境演化
│   │   └── engine.py          # 蒙特卡洛多智能体仿真（环境内生演化）
│   ├── llm/client.py          # DeepSeek/OpenAI 兼容封装
│   ├── search.py              # 实时搜索客户端（Tavily/博查，通道 C 检索源）
│   ├── models/schemas.py      # Pydantic 数据模型（含 Transformation 转化链）
│   ├── config.py              # 配置加载
│   └── pipeline.py            # L0→L5 编排
├── web/
│   ├── server.py              # FastAPI 后端（/api/framework, /api/analyze SSE）
│   └── static/
│       ├── index.html         # 前端 UI（快照卡 + 渐进披露布局）
│       └── profile.js         # 用户档案模块（人格归一化 + 深层档案，localStorage）
├── main.py                    # CLI 入口
├── requirements.txt
├── .env.example               # 配置模板
└── .gitignore
```

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

依赖：`openai` · `pydantic` · `python-dotenv` · `fastapi` · `uvicorn`

### 2. 配置 LLM API Key

复制 `.env.example` 为 `.env`，填入 [DeepSeek](https://platform.deepseek.com) API Key：

```bash
cp .env.example .env
```

```dotenv
LLM_API_KEY=sk-你的deepseek密钥
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat

# 可选：实时搜索（通道 C 环境判定的检索源）
# SEARCH_PROVIDER=tavily        # tavily 或 bocha（博查，中文质量更好）
# SEARCH_API_KEY=你的搜索密钥
```

> 未配置 Key 时可用 `--dry-run` 模式跑通流程（使用预置桩数据，不消耗 API）。
> 搜索 Key 未配置时环境判定自动退回「用户观测 + 常识基线」二源，不影响主流程。

### 3. 运行方式

#### Web 界面（推荐）

```bash
uvicorn web.server:app --reload --port 8000
```

浏览器访问 `http://127.0.0.1:8000/`（用 Chrome/Edge，避免内置预览浏览器）。

流程：
1. 在「用户档案」卡片填入基本信息 / 背景 / 人格（自填滑块，或点「实测大五(30题)」「实测八维(24题)」走量表实测），保存
2. 输入预测目标，点「开始拆解」→ L0 生成变量框架
3. 逐个回答变量问题——环境变量问的是**你观察到的现象**（如「招聘平台上该岗位数量近期变化」），填写观测会作为三源判定之一；留空则系统用实时检索 + 常识基线判定
4. 点「开始预测与分析」→ SSE 流式返回 L1→L5 各层结果：L1 展示环境综合判定卡（风向 / env_bias / 置信度 / 分源留痕），L4 仿真块展示初始环境判定与环境演化占比（顺风 / 平稳 / 逆风步数分布）

#### CLI 交互

```bash
python main.py              # 真实模式（需 .env 配置 Key）
python main.py --dry-run    # 演示模式（无需 Key）
```

按提示输入目标与各变量回答，终端逐层打印 L0→L5 结果。

---

## 数据模型概览

| 层 | 输入 | 输出 | 关键字段 |
|----|------|------|---------|
| L0 | 用户目标 + 档案上下文 | `VariableFramework` | transformations（转化链：gatekeeper / gap_desc / uncertainty_source）/ personal_variables / system_variables（sub_type: gatekeeper / environment） / attach_to |
| L1 | 框架 + 用户答案 + 环境三源判定 | `InfoMatrix` | explicit_answers / implicit_signals / **env_assessments**（env_bias / confidence / user_observation / web_search_summary / llm_commonsense / basis 分源留痕） |
| L2 | InfoMatrix | `DescriptionResult` | snapshots（current_value / target_threshold / gap） |
| L3 | InfoMatrix + Description | `ExplanationResult` | attribution_weights / leverage_variables |
| L4 | + Explanation | `PredictionResult` | baseline / interventions / simulation（蒙特卡洛：probability / time_distribution / key_blockers / **env_bias** / **env_state_ratio**） |
| L5 | + Prediction | `AdviceResult` | action_cards（priority / steps / theory_basis） |

---

## 理论基础

- **第一性原理拆解** —— L0 把任何目的还原为「S₀ → S* 差距消除」结构：终态定义 → 差距 → 转化链（资源/约束/不确定性三道关）→ 变量挂载
- **仿真即推理（借鉴 MiroFish 范式）** —— L4 用规则引擎驱动的多智能体蒙特卡洛仿真接地概率，而非 LLM 直接估算；角色生成借鉴智能体演化，MVP 缩减至 3-4 角色
- **马尔可夫过程** —— 环境内生演化：初始条件（env_bias）+ 状态转移（惯性 + 转向概率），环境有持续性与路径依赖，初始判定的微小偏差经演化放大（实测 bias=0 基线 84.5% vs 旧版恒定中性 100%——环境判定质量直接决定预测质量）
- **多源信息融合** —— 通道 C 三源综合（用户观测 / 实时检索 / 常识基线）：单源各有盲区（自报样本小、LLM 训练数据滞后），交叉验证 + 置信度标注
- **大五人格模型 + McCrae & Costa 跨体系相关研究** —— 人格归一化层的换算依据（八维→大五近似映射）
- **目标分解理论 + 因果推理** —— L0 把模糊目标拆为可验证的变量框架
- **Kelley 归因理论（协变模型）** —— L3 基于一致性 / 区别性 / 共识性判断归因权重
- **生态瞬时评估 (EMA)** —— L1 在自然语境采集而非一次性问卷
- **自我效能理论 (Bandura)** —— L1 隐性信号 + L5 行动卡设计
- **控制点理论 (Locus of Control)** —— L4 区分内控（可改变）与外控，聚焦内控行动
- **概率预测 + 贝叶斯更新** —— L4 基线 vs 干预场景对比
- **助推理论 (Thaler & Sunstein)** —— L5 低门槛可执行建议
- **可得性偏差 / 乐观-悲观偏差** —— 环境认知偏差检测的理论依据

降低自我报告偏差的方法：行为锚点优先、通道 B 矛盾检测、可信度标注、间接测量、环境三源综合判定、历史模式画像校正（可信度高于自报）。

---

## 路线图

- [x] L0–L5 六层闭环 + CLI 编排
- [x] Web UI + SSE 流式输出
- [x] 用户档案模块（localStorage）+ 人格量表实测（大五 / 八维）
- [x] 环境认知偏差信号（通道 D）
- [x] 蒙特卡洛仿真器（v0.4.0）：规则引擎驱动，概率接地
- [x] 深层档案库（v0.4.0）：观测层 / 历史层 / 模式层
- [x] 第一性原理拆解（v0.5.0）：L0 转化链 + 守门人 + 人格归一化层 + UI 快照布局
- [x] 环境接地（v0.6.0）：通道 C 三源综合判定（用户观测 + 实时检索 + 常识基线 → env_bias）+ 环境内生演化（马尔可夫状态机：初始条件接地 + 惯性 + 路径依赖）+ L0 可观测问法 + 前端环境判定卡与演化占比
- [ ] 环境状态机参数标定：转移概率按目标类型分参数（求职市场 vs 考研政策的惯性不同）
- [ ] 搜索源实测：配置 SEARCH_API_KEY 后验证三源 vs 二源判定差异
- [ ] 仿真器规则引擎细化：守门人决策维度、转化依赖链逐步耗时
- [ ] 模式画像接入 L4 预测校正（校准用户自报偏差）
- [ ] IPIP 大五扩充至 120/300 题完整版
- [ ] localStorage 升级为后端 SQLite + 注册制

---

## 项目理念

系统是**决策副驾**，不是自动导航——最终选择权在用户手里。每条预测都标注置信度与信息缺口，鼓励用户基于可干预的杠杆变量行动，而非被动接受结论。

---

## 开源协议

本项目采用 [AGPL-3.0](LICENSE) 协议发布。

- 你可以自由使用、修改和分发本项目，包括商业用途
- **传染性条款**：基于本项目修改的衍生作品必须以相同协议开源
- **网络服务条款**：即使只提供网络服务而不分发软件（SaaS 场景），也必须向使用者提供修改后的源代码——这是 AGPL 相对 GPL 的核心增强，防止「改了但不公开」的云服务套壳
- 原始作者保留署名权
