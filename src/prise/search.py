"""实时搜索客户端：为通道 C 环境判定提供当前公共信息。

支持 Tavily（面向 LLM 的搜索 API）与博查 Bocha（中文搜索质量更好），
由 SEARCH_PROVIDER / SEARCH_API_KEY 环境变量配置。

设计要点：
- 质量优先：Tavily 用 advanced 检索深度，每查询取 6 条结果的标题+摘要
- 优雅降级：无 Key / 超时 / 接口异常时返回空结果，通道 C 自动退回
  「用户观测 + LLM 常识基线」二源，不阻塞主流程
- 结果只取标题+摘要+链接，控制进入 LLM prompt 的 token 量
"""

from __future__ import annotations

import requests

from prise.config import SEARCH_SETTINGS

TIMEOUT_SECONDS = 10
MAX_RESULTS = 6


class SearchClient:
    """轻量搜索封装。单实例可复用，search() 幂等失败安全。"""

    def __init__(self, provider: str = "", api_key: str = ""):
        self.provider = (provider or SEARCH_SETTINGS.provider).lower()
        self.api_key = api_key or SEARCH_SETTINGS.api_key

    @property
    def enabled(self) -> bool:
        return bool(self.provider and self.api_key)

    @property
    def provider_label(self) -> str:
        return {"tavily": "Tavily", "bocha": "博查"}.get(self.provider, self.provider)

    def search(self, query: str, max_results: int = MAX_RESULTS) -> list[dict]:
        """检索，返回 [{title, snippet, url}]；未配置/失败返回 []。"""
        if not self.enabled or not query.strip():
            return []
        try:
            if self.provider == "tavily":
                return self._tavily(query, max_results)
            if self.provider == "bocha":
                return self._bocha(query, max_results)
        except Exception:
            # 网络/配额/格式异常一律降级为无结果，不阻塞预测主流程
            return []
        return []

    # ------------------------------------------------------------------
    def _tavily(self, query: str, max_results: int) -> list[dict]:
        resp = requests.post(
            "https://api.tavily.com/search",
            json={"query": query, "max_results": max_results, "search_depth": "advanced"},
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        data = resp.json()
        return [
            {
                "title": r.get("title", ""),
                "snippet": r.get("content", ""),
                "url": r.get("url", ""),
            }
            for r in data.get("results", [])
        ]

    def _bocha(self, query: str, max_results: int) -> list[dict]:
        resp = requests.post(
            "https://api.bochaai.com/v1/web-search",
            json={"query": query, "count": max_results},
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        data = resp.json()
        pages = (data.get("data") or {}).get("webPages") or {}
        return [
            {
                "title": p.get("name", ""),
                "snippet": p.get("snippet", ""),
                "url": p.get("url", ""),
            }
            for p in pages.get("value", [])
        ]
