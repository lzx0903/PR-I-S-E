"""PR.I.S.E. 配置：从环境变量读取 LLM 设置。"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class LLMSettings:
    api_key: str
    base_url: str
    model: str

    @classmethod
    def from_env(cls) -> "LLMSettings":
        api_key = os.getenv("LLM_API_KEY", "")
        base_url = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
        model = os.getenv("LLM_MODEL", "deepseek-chat")
        return cls(api_key=api_key, base_url=base_url, model=model)

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_key != "your-deepseek-api-key")


@dataclass(frozen=True)
class SearchSettings:
    """实时搜索配置：为通道 C 环境判定提供当前公共信息。

    无 Key 时优雅降级——环境判定退回「用户观测 + LLM 常识基线」二源，
    不阻塞主流程。
    """

    provider: str  # tavily | bocha | ""（未配置）
    api_key: str

    @classmethod
    def from_env(cls) -> "SearchSettings":
        provider = os.getenv("SEARCH_PROVIDER", "").strip().lower()
        api_key = os.getenv("SEARCH_API_KEY", "").strip()
        if api_key and not provider:
            provider = "tavily"  # 有 Key 未指定 provider 时默认 tavily
        return cls(provider=provider, api_key=api_key)

    @property
    def is_configured(self) -> bool:
        return bool(self.provider and self.api_key)


# 全局默认配置
SETTINGS = LLMSettings.from_env()
SEARCH_SETTINGS = SearchSettings.from_env()
