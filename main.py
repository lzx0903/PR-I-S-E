"""PR.I.S.E. 命令行入口。

用法：
  python main.py                 # 真实模式（需 .env 配置 LLM_API_KEY）
  python main.py --dry-run       # 无 API Key 也能跑通流程的演示模式

运行前需设置 Python 包路径（main.py 已内置 sys.path 处理）。
"""

from __future__ import annotations

import sys
from pathlib import Path

# 让 src/ 可被导入
sys.path.insert(0, str(Path(__file__).parent / "src"))

from prise.config import SETTINGS
from prise.models.schemas import (
    AdviceResult,
    DescriptionResult,
    ExplanationResult,
    InfoMatrix,
    PredictionResult,
    VariableFramework,
)
from prise.pipeline import Pipeline

BANNER = r"""
 ____  ____ ___ _  _ ____
|  _ \|  _ \_ _| \| / ___|  P.R.I.S.E.
| |_) | |_) | ||  ' \___ \  行为预测与辅助决策系统
|  __/|  __/| || |\  |___) | Prediction & Reasoning for Insight,
|_|   |_|  |___|_| \_|____/  Support & Evaluation
"""


def print_framework(fw: VariableFramework) -> None:
    print(f"\n{'='*60}")
    print("L0 意图解析 —— 变量框架")
    print(f"{'='*60}")
    print(f"目标事件：{fw.goal.raw_input}")
    print(f"结果定义：{fw.result_definition}")

    def _show(title: str, variables) -> None:
        if not variables:
            return
        print(f"\n【{title}】")
        for v in variables:
            print(f"  • {v.name}（权重 {v.weight}，{v.collection_method}）")
            print(f"    {v.description}")
            print(f"    问题：{v.question}")

    _show("个人变量 personal", fw.personal_variables)
    _show("系统变量 system", fw.system_variables)


def print_matrix(mx: InfoMatrix) -> None:
    print(f"\n{'='*60}")
    print("L1 信息采集 —— 隐性信号（通道B）")
    print(f"{'='*60}")
    if not mx.implicit_signals:
        print("（未捕捉到明显隐性信号）")
        return
    for s in mx.implicit_signals:
        print(f"  • [{s.signal_type}] {s.description}")
        print(f"    依据：「{s.evidence}」")
        if s.related_variable:
            print(f"    关联变量：{s.related_variable}")
        print()


def print_description(d: DescriptionResult) -> None:
    print(f"\n{'='*60}")
    print("L2 现状描述 —— 变量快照")
    print(f"{'='*60}")
    print(d.overall_status)
    for s in d.snapshots:
        print(f"  • {s.variable_name}（{s.gap_status}）")
        print(f"    当前：{s.current_value}")
        print(f"    目标：{s.target_threshold}")
        print(f"    差距：{s.gap}")
        print(f"    趋势：{s.trend}")
    print()


def print_explanation(e: ExplanationResult) -> None:
    print(f"\n{'='*60}")
    print("L3 因果归因 —— 为什么是现在这个状态")
    print(f"{'='*60}")
    print(f"个人因素权重：{e.personal_weight:.0%}  系统因素权重：{e.system_weight:.0%}")
    if e.attribution_weights:
        print(f"\n【归因明细】")
        for a in e.attribution_weights:
            print(f"  • [{a.factor_type}] {a.factor}（权重 {a.weight}）")
            print(f"    一致性：{a.consistency}")
            print(f"    区别性：{a.distinctiveness}")
            print(f"    共识性：{a.consensus}")
            print(f"    推理：{a.reasoning}")
    if e.leverage_variables:
        print(f"\n【关键杠杆变量】")
        for lv in e.leverage_variables:
            print(f"  • {lv.variable_name}（影响{lv.impact}，可变{lv.mutability}）")
            print(f"    {lv.reasoning}")
    if e.interaction_effects:
        print(f"\n【交互作用】{e.interaction_effects}")
    if e.reasoning:
        print(f"\n整体推理：{e.reasoning}")
    print()


def print_prediction(p: PredictionResult) -> None:
    print(f"\n{'='*60}")
    print("L4 预测 —— 趋势推演")
    print(f"{'='*60}")
    # 基线
    b = p.baseline
    print(f"\n【基线预测（保持现状）】")
    print(f"  达成概率：{b.probability:.0%}（{b.probability_label}）")
    print(f"  推理：{b.reasoning}")
    # 干预
    if p.interventions:
        print(f"\n【干预场景】")
        for s in p.interventions:
            print(f"  • {s.name}")
            print(f"    改变变量：{s.intervention_variable}")
            print(f"    达成概率：{s.probability:.0%}（{s.probability_label}）"
                  f"  Δ{((s.probability - b.probability) * 100):+.0f}%")
            print(f"    推理：{s.reasoning}")
    # 可控变量
    if p.controllable_variables:
        print(f"\n【可控变量（你能控制以加速目标）】")
        for c in p.controllable_variables:
            print(f"  • {c.variable_name}（可控{c.controllability}，潜在影响{c.potential_impact}）")
            print(f"    当前：{c.current_state}")
            print(f"    方向：{c.suggested_direction}")
    print(f"\n预测置信度：{p.confidence}")
    if p.reasoning:
        print(f"整体推理：{p.reasoning}")


def print_advice(result: AdviceResult) -> None:
    print(f"\n{'='*60}")
    print("L5 建议 —— 如何控制变量加速目标")
    print(f"{'='*60}")
    print(result.summary)
    print()
    if not result.action_cards:
        print("（无建议生成）")
    for card in result.action_cards:
        print(f"  [{card.priority}] {card.title}")
        print(f"      预期提升：{card.expected_probability_lift}  "
              f"时间成本：{card.time_cost}  难度：{card.difficulty}")
        print(f"      理论依据：{card.theory_basis}")
        print(f"      理由：{card.rationale}")
        print(f"      步骤：")
        for i, step in enumerate(card.steps, 1):
            print(f"        {i}. {step}")
        print()
    print(f"— {result.disclaimer}")


def main() -> int:
    args = sys.argv[1:]
    dry_run = "--dry-run" in args

    print(BANNER)

    if dry_run:
        print("[dry-run 演示模式] 无需 API Key，使用预置数据跑通流程。\n")
    elif not SETTINGS.is_configured:
        print("⚠ 未检测到 LLM_API_KEY。")
        print("  请复制 .env.example 为 .env 并填入 DeepSeek API Key，")
        print("  或使用 --dry-run 演示模式：python main.py --dry-run\n")
        return 1

    print("请输入你想预测的目标（例如：我什么时候能得到一份好的工作？）")
    raw_goal = input("> ").strip()
    if not raw_goal:
        print("目标不能为空。")
        return 1

    pipeline = Pipeline()
    if dry_run:
        pipeline.llm._dry_run = True  # 强制 dry-run

    def answer_fn(question: str) -> str:
        print(f"\n{question}")
        return input("> ").strip()

    result = pipeline.run(
        raw_goal=raw_goal,
        answer_fn=answer_fn,
        on_framework=print_framework,
        on_matrix=print_matrix,
        on_description=print_description,
        on_explanation=print_explanation,
        on_prediction=print_prediction,
    )
    print_advice(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
