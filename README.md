# PR.I.S.E.

> **P**rediction & **R**easoning for **I**nsight, **S**upport & **E**valuation —— 行为预测与辅助决策系统

把「我能不能 / 什么时候 / 怎样才能达成 X」这类模糊目标，拆解为可验证的变量框架，经过信息采集、归因、预测，最终给出可执行的行动建议。系统始终把控制权留给用户——是决策副驾，不是自动导航。

---

## 核心特性

- **六层闭环架构** L0 意图解析 → L1 信息采集 → L2 现状描述 → L3 因果归因 → L4 趋势预测 → L5 行动建议
- **问题类型识别** 自动判定 `when`(何时发生) / `probability`(达成概率) / `how`(如何达成) / `whether`(是否发生)，按类型输出不同形式的结果（时间区间 vs 概率 vs 行动路径），不擅自改写用户问题
- **量化采集** 把开放回答拆为 `scale`(1-10 量表) / `numeric`(数字) / `choice`(单选) / `text`(文本)，优先用行为锚点（可观测频次）降低自我报告偏差
- **双通道信息采集** 通道 A 显性问答 + 通道 B 隐性信号（归因风格 / 情绪 / 回避点 / 逻辑断裂 / 自我效能 / 自报矛盾）
- **环境双值对比** 环境变量不依赖用户自报：系统做客观估计，用户可填主观感知，两者差异产出 `env_perception_bias`（环境认知偏差）信号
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
        L0["L0 意图解析<br/>目标 → 结果定义 + 变量框架 + 权重 + 采集问题"]
        L1["L1 信息采集<br/>通道A 显性 + 通道B 隐性 + 环境双值"]
        L2["L2 现状描述<br/>变量快照：当前值 / 目标阈值 / 差距 / 趋势"]
        L3["L3 因果归因<br/>Kelley 协变：个人×系统权重 + 杠杆变量"]
        L4["L4 趋势预测<br/>基线 + 干预场景 + 可控变量 + 置信度"]
        L5["L5 行动建议<br/>助推理论 + 自我效能 → 行动卡"]
        L0 --> L1 --> L2 --> L3 --> L4 --> L5
    end
    L5 -->|可执行行动反馈| U
    P[用户档案<br/>基本信息/背景/人格] -.->|个性化上下文| L0
    P -.->|个性化上下文| L1
```

### L1 信息采集：双通道 + 环境双值

```mermaid
flowchart LR
    subgraph A[通道A 显性]
        A1[行为锚点量化问答]
    end
    subgraph B[通道B 隐性]
        B1[LLM 言语分析]
        B1 --> B2[归因风格/情绪/回避点<br/>逻辑断裂/自我效能/自报矛盾]
    end
    subgraph C[通道C 环境估计]
        C1[系统 LLM 常识估计]
    end
    subgraph D[通道D 偏差检测]
        D1[用户感知 vs 系统估计]
        D1 --> D2[env_perception_bias<br/>环境认知偏差信号]
    end
    A1 --> M[InfoMatrix 信息矩阵]
    B2 --> M
    C1 --> M
    D2 --> M
    M --> L2[L2 现状描述]
```

---

## 目录结构

```
PR-I-S-E/
├── src/prise/
│   ├── core/                  # 六层核心逻辑
│   │   ├── intent.py          # L0 意图解析
│   │   ├── collector.py       # L1 信息采集（四通道）
│   │   ├── describer.py       # L2 现状描述
│   │   ├── explainer.py       # L3 因果归因
│   │   ├── predictor.py       # L4 趋势预测
│   │   └── advisor.py         # L5 行动建议
│   ├── llm/client.py          # DeepSeek/OpenAI 兼容封装
│   ├── models/schemas.py      # Pydantic 数据模型
│   ├── config.py              # 配置加载
│   └── pipeline.py            # L0→L5 编排
├── web/
│   ├── server.py              # FastAPI 后端（/api/framework, /api/analyze SSE）
│   └── static/
│       ├── index.html         # 前端 UI（暗色，控件智能渲染）
│       └── profile.js         # 用户档案模块（localStorage）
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
```

> 未配置 Key 时可用 `--dry-run` 模式跑通流程（使用预置桩数据，不消耗 API）。

### 3. 运行方式

#### Web 界面（推荐）

```bash
uvicorn web.server:app --reload --port 8000
```

浏览器访问 `http://127.0.0.1:8000/`（用 Chrome/Edge，避免内置预览浏览器）。

流程：
1. 在「用户档案」卡片填入基本信息 / 背景 / 人格（自填滑块，或点「实测大五(30题)」「实测八维(24题)」走量表实测），保存
2. 输入预测目标，点「开始拆解」→ L0 生成变量框架
3. 逐个回答变量问题（环境变量可填主观感知，留空则纯系统估计）
4. 点「开始预测与分析」→ SSE 流式返回 L1→L5 各层结果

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
| L0 | 用户目标 + 档案上下文 | `VariableFramework` | personal_variables / system_variables / weight / problem_type |
| L1 | 框架 + 用户答案 + 环境估计 | `InfoMatrix` | explicit_answers / implicit_signals |
| L2 | InfoMatrix | `DescriptionResult` | snapshots（current_value / target_threshold / gap） |
| L3 | InfoMatrix + Description | `ExplanationResult` | attribution_weights / leverage_variables |
| L4 | + Explanation | `PredictionResult` | baseline / interventions / controllable_variables / confidence |
| L5 | + Prediction | `AdviceResult` | action_cards（priority / steps / theory_basis） |

---

## 理论基础

- **目标分解理论 + 因果推理** —— L0 把模糊目标拆为可验证的变量框架
- **Kelley 归因理论（协变模型）** —— L3 基于一致性 / 区别性 / 共识性判断归因权重
- **生态瞬时评估 (EMA)** —— L1 在自然语境采集而非一次性问卷
- **自我效能理论 (Bandura)** —— L1 隐性信号 + L5 行动卡设计
- **控制点理论 (Locus of Control)** —— L4 区分内控（可改变）与外控，聚焦内控行动
- **概率预测 + 贝叶斯更新** —— L4 基线 vs 干预场景对比
- **助推理论 (Thaler & Sunstein)** —— L5 低门槛可执行建议
- **可得性偏差 / 乐观-悲观偏差** —— 环境双值偏差检测的理论依据

降低自我报告偏差的方法：行为锚点优先、通道 B 矛盾检测、可信度标注、间接测量、环境变量系统估计。

---

## 路线图

- [x] L0–L5 六层闭环 + CLI 编排
- [x] Web UI + SSE 流式输出
- [x] 用户档案模块（localStorage）+ 人格量表实测（大五 / 八维）
- [x] 环境双值 + 环境认知偏差信号
- [ ] 人格数据接入 L3/L4 预测校正
- [ ] IPIP 大五扩充至 120/300 题完整版
- [ ] localStorage 升级为后端 SQLite + 注册制
- [ ] 接入外部数据源替换 LLM 常识估计环境信息

---

## 项目理念

系统是**决策副驾**，不是自动导航——最终选择权在用户手里。每条预测都标注置信度与信息缺口，鼓励用户基于可干预的杠杆变量行动，而非被动接受结论。
