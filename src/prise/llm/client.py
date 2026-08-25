"""LLM 客户端：DeepSeek / OpenAI 兼容封装。

DeepSeek 与 OpenAI 共享 chat completions 协议，因此用 openai SDK
设置 base_url 即可通用。支持：
- chat(): 普通对话补全
- chat_json(): 强制 JSON 输出（response_format=json_object）
- dry-run 模式：未配置 API Key 时返回桩数据，便于本地调试
"""

from __future__ import annotations

import json
from typing import Any

from openai import OpenAI

from prise.config import SETTINGS


class LLMClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None,
                 model: str | None = None):
        self.model = model or SETTINGS.model
        self._base_url = base_url or SETTINGS.base_url
        self._api_key = api_key or SETTINGS.api_key
        self._dry_run = not (self._api_key and SETTINGS.is_configured)
        self._client: OpenAI | None = None
        if not self._dry_run:
            self._client = OpenAI(api_key=self._api_key, base_url=self._base_url)

    @property
    def is_dry_run(self) -> bool:
        return self._dry_run

    def chat(self, messages: list[dict[str, str]], temperature: float = 0.7,
             max_tokens: int = 2048) -> str:
        """普通对话补全，返回纯文本。"""
        if self._dry_run:
            return "[dry-run] 未配置 LLM_API_KEY，跳过真实调用。"
        resp = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return resp.choices[0].message.content or ""

    def chat_json(self, messages: list[dict[str, str]], temperature: float = 0.3,
                  max_tokens: int = 2048) -> dict[str, Any]:
        """强制 JSON 输出。messages 中应包含明确的 JSON schema 指引。"""
        if self._dry_run:
            return {"dry_run": True, "note": "未配置 API Key"}
        resp = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
        )
        content = resp.choices[0].message.content or "{}"
        return json.loads(content)
