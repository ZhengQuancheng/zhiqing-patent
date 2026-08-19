from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import httpx
from agno.knowledge.embedder.base import Embedder


@dataclass
class CompatibleEmbedder(Embedder):
    """Strict adapter for OpenAI-compatible Embeddings endpoints."""

    id: str = "BAAI/bge-m3"
    dimensions: int | None = 1024
    enable_batch: bool = True
    batch_size: int = 32
    api_key: str | None = field(default=None, repr=False)
    base_url: str = "https://api.siliconflow.cn/v1/embeddings"
    send_dimensions: bool = False
    timeout: float = 45.0

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("Embedding 模型名称不能为空")
        if not isinstance(self.dimensions, int) or isinstance(self.dimensions, bool) or self.dimensions <= 0:
            raise ValueError("Embedding 向量维度必须是正整数")
        if not isinstance(self.batch_size, int) or isinstance(self.batch_size, bool) or self.batch_size <= 0:
            raise ValueError("Embedding 批大小必须是正整数")

    @property
    def endpoint(self) -> str:
        return self.base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _payload(self, inputs: str | list[str]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.id,
            "input": inputs,
            "encoding_format": "float",
        }
        if self.send_dimensions:
            payload["dimensions"] = self.dimensions
        return payload

    def _parse_response(
        self, body: Any, expected_count: int
    ) -> tuple[list[list[float]], dict[str, Any] | None]:
        if not isinstance(body, dict) or not isinstance(body.get("data"), list):
            raise RuntimeError("Embedding 返回值缺少 data 数组")
        data = body["data"]
        if len(data) != expected_count:
            raise RuntimeError(f"预期 {expected_count} 个向量，实际返回 {len(data)} 个")

        by_index: dict[int, list[float]] = {}
        for position, item in enumerate(data):
            if not isinstance(item, dict):
                raise RuntimeError("Embedding 结果项不是 JSON 对象")
            index = item.get("index", position)
            vector = item.get("embedding")
            if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < expected_count:
                raise RuntimeError("Embedding 返回了无效的向量索引")
            if index in by_index:
                raise RuntimeError("Embedding 返回了重复的向量索引")
            if not isinstance(vector, list) or len(vector) != self.dimensions:
                actual = len(vector) if isinstance(vector, list) else 0
                raise RuntimeError(f"预期 {self.dimensions} 维向量，实际返回 {actual} 维")
            parsed: list[float] = []
            for value in vector:
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(float(value))
                ):
                    raise RuntimeError("Embedding 向量包含无效数值")
                parsed.append(float(value))
            by_index[index] = parsed

        if set(by_index) != set(range(expected_count)):
            raise RuntimeError("Embedding 返回的向量索引不完整")
        usage = body.get("usage")
        return [by_index[index] for index in range(expected_count)], (
            usage if isinstance(usage, dict) else None
        )

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.is_error:
            raise RuntimeError(f"Embedding 服务返回 HTTP {response.status_code}")

    def _request(self, inputs: str | list[str]) -> tuple[list[list[float]], dict[str, Any] | None]:
        expected_count = 1 if isinstance(inputs, str) else len(inputs)
        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(self.endpoint, headers=self._headers(), json=self._payload(inputs))
        self._raise_for_status(response)
        try:
            body = response.json()
        except ValueError as exc:
            raise RuntimeError("Embedding 返回值不是有效 JSON") from exc
        return self._parse_response(body, expected_count)

    async def _async_request(
        self, inputs: str | list[str]
    ) -> tuple[list[list[float]], dict[str, Any] | None]:
        expected_count = 1 if isinstance(inputs, str) else len(inputs)
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(self.endpoint, headers=self._headers(), json=self._payload(inputs))
        self._raise_for_status(response)
        try:
            body = response.json()
        except ValueError as exc:
            raise RuntimeError("Embedding 返回值不是有效 JSON") from exc
        return self._parse_response(body, expected_count)

    def get_embedding(self, text: str) -> list[float]:
        embeddings, _ = self._request(text)
        return embeddings[0]

    def get_embedding_and_usage(self, text: str) -> tuple[list[float], dict[str, Any] | None]:
        embeddings, usage = self._request(text)
        return embeddings[0], usage

    async def async_get_embedding(self, text: str) -> list[float]:
        embeddings, _ = await self._async_request(text)
        return embeddings[0]

    async def async_get_embedding_and_usage(self, text: str) -> tuple[list[float], dict[str, Any] | None]:
        embeddings, usage = await self._async_request(text)
        return embeddings[0], usage

    def get_embeddings_batch_and_usage(
        self, texts: list[str]
    ) -> tuple[list[list[float]], list[dict[str, Any] | None]]:
        all_embeddings: list[list[float]] = []
        all_usage: list[dict[str, Any] | None] = []
        for start in range(0, len(texts), self.batch_size):
            embeddings, usage = self._request(texts[start : start + self.batch_size])
            all_embeddings.extend(embeddings)
            all_usage.extend([usage] * len(embeddings))
        return all_embeddings, all_usage

    async def async_get_embeddings_batch_and_usage(
        self, texts: list[str]
    ) -> tuple[list[list[float]], list[dict[str, Any] | None]]:
        all_embeddings: list[list[float]] = []
        all_usage: list[dict[str, Any] | None] = []
        for start in range(0, len(texts), self.batch_size):
            embeddings, usage = await self._async_request(texts[start : start + self.batch_size])
            all_embeddings.extend(embeddings)
            all_usage.extend([usage] * len(embeddings))
        return all_embeddings, all_usage
