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


# 全局默认配置
SETTINGS = LLMSettings.from_env()
