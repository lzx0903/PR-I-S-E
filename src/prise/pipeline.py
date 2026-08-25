"""PR.I.S.E. 六层闭环编排：L0→L1→L2→L3→L4→L5。

流程：
  L0 意图解析   Goal → VariableFramework
  L1 信息采集   VariableFramework → InfoMatrix（显性+隐性）
  L2 现状描述   InfoMatrix → DescriptionResult（当前值/阈值/差距）
  L3 因果归因   InfoMatrix + Description → ExplanationResult（个人/系统权重+杠杆变量）
  L4 趋势预测   InfoMatrix + Description + Explanation → PredictionResult（基线/干预/可控变量）
  L5 行动建议   InfoMatrix + Explanation + Prediction → AdviceResult（如何控制变量加速目标）

answer_fn 回调将信息采集与具体 UI 解耦——
CLI 传 input()，未来 Web 后端可传 HTTP 请求处理函数。
"""

from __future__ import annotations

from typing import Callable

from prise.core.advisor import Advisor
from prise.core.collector import InfoCollector
from prise.core.describer import Describer
from prise.core.explainer import Explainer
from prise.core.intent import IntentParser
from prise.core.predictor import Predictor
from prise.llm.client import LLMClient
from prise.models.schemas import (
    AdviceResult,
    DescriptionResult,
    ExplanationResult,
    Goal,
    InfoMatrix,
    PredictionResult,
    VariableFramework,
)


class Pipeline:
    def __init__(self, llm: LLMClient | None = None):
        self.llm = llm or LLMClient()
        self.intent = IntentParser(self.llm)
        self.collector = InfoCollector(self.llm)
        self.describer = Describer(self.llm)
        self.explainer = Explainer(self.llm)
        self.predictor = Predictor(self.llm)
        self.advisor = Advisor(self.llm)

    def run(
        self,
        raw_goal: str,
        answer_fn: Callable[[str], str],
        on_framework: Callable[[VariableFramework], None] | None = None,
        on_matrix: Callable[[InfoMatrix], None] | None = None,
        on_description: Callable[[DescriptionResult], None] | None = None,
        on_explanation: Callable[[ExplanationResult], None] | None = None,
        on_prediction: Callable[[PredictionResult], None] | None = None,
    ) -> AdviceResult:
        """执行 L0→L1→L2→L3→L4→L5 六层闭环。"""
        # L0 意图解析
        goal = Goal(raw_input=raw_goal)
        framework = self.intent.parse(goal)
        if on_framework:
            on_framework(framework)

        # L1 信息采集（双通道）
        matrix = self.collector.collect(framework, answer_fn)
        if on_matrix:
            on_matrix(matrix)

        # L2 现状描述
        description = self.describer.describe(matrix)
        if on_description:
            on_description(description)

        # L3 因果归因
        explanation = self.explainer.explain(matrix, description)
        if on_explanation:
            on_explanation(explanation)

        # L4 趋势预测（基于 L2 现状 + L3 归因）
        prediction = self.predictor.predict(matrix, description, explanation)
        if on_prediction:
            on_prediction(prediction)

        # L5 行动建议（基于 L3 归因 + L4 预测）
        return self.advisor.advise(matrix, explanation, prediction)
