from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent
RUNTIME_FIELDS = {
    "chunk_size",
    "embedding_base_url",
    "embedding_dimensions",
    "embedding_model_id",
    "embedding_send_dimensions",
    "model_base_url",
    "model_id",
    "reranker_base_url",
    "reranker_model_id",
    "reranker_top_n",
    "retrieval_candidates",
}
SECRET_FIELDS = {"embedding_api_key", "model_api_key", "reranker_api_key"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = "专利撰写智能体"
    frontend_origin: str = Field(default="http://localhost:3000", validation_alias="FRONTEND_ORIGIN")
    model_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices("MAIN_MODEL_API_KEY", "DEEPSEEK_API_KEY"),
    )
    model_base_url: str = Field(
        default="https://api.deepseek.com",
        validation_alias=AliasChoices(
            "MAIN_MODEL_BASE_URL",
            "DEEPSEEK_BASE_URL",
            "DEEPSEEK_API_BASE",
        ),
    )
    model_id: str = Field(
        default="deepseek-v4-flash",
        validation_alias=AliasChoices("MAIN_MODEL_ID", "DEEPSEEK_MODEL"),
    )
    embedding_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices("EMBEDDING_API_KEY", "SILICONFLOW_API_KEY"),
    )
    embedding_base_url: str = Field(
        default="https://api.siliconflow.cn/v1/embeddings",
        validation_alias=AliasChoices("EMBEDDING_BASE_URL", "SILICONFLOW_EMBEDDING_URL"),
    )
    embedding_model_id: str = Field(
        default="BAAI/bge-m3",
        validation_alias=AliasChoices("EMBEDDING_MODEL_ID", "EMBEDDING_MODEL"),
    )
    embedding_dimensions: int = Field(default=1024, ge=1, le=8192)
    embedding_send_dimensions: bool = False
    reranker_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices("RERANKER_API_KEY", "SILICONFLOW_API_KEY"),
    )
    reranker_base_url: str = Field(
        default="https://api.siliconflow.cn/v1/rerank",
        validation_alias=AliasChoices("RERANKER_BASE_URL", "RERANKER_ENDPOINT"),
    )
    reranker_model_id: str = Field(
        default="BAAI/bge-reranker-v2-m3",
        validation_alias=AliasChoices("RERANKER_MODEL_ID", "RERANKER_MODEL"),
    )
    retrieval_candidates: int = Field(default=12, ge=1, le=100)
    reranker_top_n: int = Field(default=6, ge=1, le=50)
    chunk_size: int = Field(default=1400, ge=300, le=6000)
    max_upload_mb: int = Field(default=80, ge=1, le=500, validation_alias="PATENT_MAX_UPLOAD_MB")
    git_fake_ip_hosts: str = Field(default="", validation_alias="PATENT_GIT_FAKE_IP_HOSTS")

    @field_validator("model_base_url", "embedding_base_url", "reranker_base_url")
    @classmethod
    def normalize_base_url(cls, value: str) -> str:
        return value.strip().rstrip("/")

    @property
    def data_dir(self) -> Path:
        return Path(os.environ.get("PATENT_DATA_DIR", BACKEND_DIR / "data")).expanduser().resolve()

    @property
    def conversations_dir(self) -> Path:
        return self.data_dir / "conversations"

    @property
    def workspaces_dir(self) -> Path:
        return self.data_dir / "workspaces"

    @property
    def agent_db_file(self) -> Path:
        return self.data_dir / "agent-sessions.sqlite"

    @property
    def runtime_config_file(self) -> Path:
        configured = os.environ.get("PATENT_RUNTIME_CONFIG_FILE")
        if configured:
            return Path(configured).expanduser().resolve()
        return self.data_dir / "runtime-config.json"

    @property
    def skills_dir(self) -> Path:
        configured = os.environ.get("PATENT_SKILLS_DIR")
        return Path(configured).expanduser().resolve() if configured else (BACKEND_DIR / "skills").resolve()


def _runtime_config_path() -> Path:
    configured = os.environ.get("PATENT_RUNTIME_CONFIG_FILE")
    if configured:
        return Path(configured).expanduser().resolve()
    data_dir = Path(os.environ.get("PATENT_DATA_DIR", BACKEND_DIR / "data"))
    return data_dir.expanduser().resolve() / "runtime-config.json"


def _load_runtime_config() -> dict[str, Any]:
    path = _runtime_config_path()
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return {key: value for key, value in payload.items() if key in RUNTIME_FIELDS | SECRET_FIELDS}


def save_runtime_config(settings: Settings, secret_updates: dict[str, str | None]) -> None:
    path = settings.runtime_config_file
    path.parent.mkdir(parents=True, exist_ok=True)
    current = _load_runtime_config()
    payload = {field: getattr(settings, field) for field in sorted(RUNTIME_FIELDS)}
    for field in SECRET_FIELDS:
        replacement = secret_updates.get(field)
        if replacement:
            payload[field] = replacement
        elif current.get(field):
            payload[field] = current[field]
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(path)


@lru_cache
def get_settings() -> Settings:
    settings = Settings(**_load_runtime_config())
    settings.conversations_dir.mkdir(parents=True, exist_ok=True)
    settings.workspaces_dir.mkdir(parents=True, exist_ok=True)
    return settings
