from __future__ import annotations

from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator


class RuntimeSettingsView(BaseModel):
    model_base_url: str
    model_id: str
    embedding_base_url: str
    embedding_model_id: str
    embedding_dimensions: int
    embedding_send_dimensions: bool
    reranker_base_url: str
    reranker_model_id: str
    retrieval_candidates: int
    reranker_top_n: int
    chunk_size: int
    credentials: dict[str, bool]
    attachment_count: int
    embedding_locked: bool
    vector_db: str = "LanceDB"


class RuntimeSettingsUpdate(BaseModel):
    model_base_url: str = Field(min_length=8, max_length=500)
    model_id: str = Field(min_length=1, max_length=200)
    model_api_key: str | None = Field(default=None, max_length=1000, repr=False)
    embedding_base_url: str = Field(min_length=8, max_length=500)
    embedding_api_key: str | None = Field(default=None, max_length=1000, repr=False)
    embedding_model_id: str = Field(min_length=1, max_length=200)
    embedding_dimensions: int = Field(ge=1, le=8192)
    embedding_send_dimensions: bool = False
    reranker_base_url: str = Field(min_length=8, max_length=500)
    reranker_api_key: str | None = Field(default=None, max_length=1000, repr=False)
    reranker_model_id: str = Field(min_length=1, max_length=200)
    retrieval_candidates: int = Field(ge=1, le=100)
    reranker_top_n: int = Field(ge=1, le=50)
    chunk_size: int = Field(ge=300, le=6000)

    @field_validator("model_base_url", "embedding_base_url", "reranker_base_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        parsed = urlsplit(normalized)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("服务地址必须是有效的 HTTP/HTTPS URL")
        return normalized

    @field_validator("model_id", "embedding_model_id", "reranker_model_id")
    @classmethod
    def validate_model_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("模型名称不能为空")
        return value

    @field_validator("model_api_key", "embedding_api_key", "reranker_api_key", mode="before")
    @classmethod
    def normalize_key(cls, value: object) -> object:
        return value.strip() or None if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_retrieval_window(self) -> RuntimeSettingsUpdate:
        if self.reranker_top_n > self.retrieval_candidates:
            raise ValueError("重排保留数量不能大于初始召回数量")
        return self


class ConnectionTestResult(BaseModel):
    component: Literal["main_model", "embedding", "reranker"]
    ok: bool
    message: str
    latency_ms: int


class ConversationRequirement(BaseModel):
    model_config = {"extra": "ignore"}

    patent_type: str = Field(default="发明专利", min_length=2, max_length=80)
    document_type: str = Field(default="技术交底书", min_length=2, max_length=80)


class PatentContext(BaseModel):
    stage: str = "资料收集"
    title_candidates: list[str] = Field(default_factory=list)
    technical_field: str = "待确认"
    background: list[str] = Field(default_factory=list)
    technical_problems: list[str] = Field(default_factory=list)
    core_solution: list[str] = Field(default_factory=list)
    technical_flow: list[str] = Field(default_factory=list)
    system_components: list[str] = Field(default_factory=list)
    innovations: list[str] = Field(default_factory=list)
    differences: list[str] = Field(default_factory=list)
    beneficial_effects: list[str] = Field(default_factory=list)
    independent_claim_features: list[str] = Field(default_factory=list)
    dependent_claim_features: list[str] = Field(default_factory=list)
    drawing_requirements: list[str] = Field(default_factory=list)
    embodiments: list[str] = Field(default_factory=list)
    confirmed_facts: list[str] = Field(default_factory=list)
    inferences: list[str] = Field(default_factory=list)
    pending_questions: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


class PatentContextPatch(BaseModel):
    stage: str | None = Field(default=None, max_length=80)
    title_candidates: list[str] | None = None
    technical_field: str | None = Field(default=None, max_length=500)
    background: list[str] | None = None
    technical_problems: list[str] | None = None
    core_solution: list[str] | None = None
    technical_flow: list[str] | None = None
    system_components: list[str] | None = None
    innovations: list[str] | None = None
    differences: list[str] | None = None
    beneficial_effects: list[str] | None = None
    independent_claim_features: list[str] | None = None
    dependent_claim_features: list[str] | None = None
    drawing_requirements: list[str] | None = None
    embodiments: list[str] | None = None
    confirmed_facts: list[str] | None = None
    inferences: list[str] | None = None
    pending_questions: list[str] | None = None

    @field_validator("*", mode="before")
    @classmethod
    def constrain_lists(cls, value: object) -> object:
        if isinstance(value, list):
            cleaned = [str(item).strip()[:1000] for item in value if str(item).strip()]
            return cleaned[:100]
        return value


class PatentAttachment(BaseModel):
    id: str
    name: str
    content_type: str = "application/octet-stream"
    size: int
    kind: Literal["document", "archive", "repository", "image"] | str = "document"
    path: str = ""
    source_url: str | None = None
    branch: str | None = None
    extracted_text: str = ""
    indexed_chunks: int = 0
    created_at: datetime


class PatentConversationMessage(BaseModel):
    id: str
    role: str
    content: str


class GeneratedDocument(BaseModel):
    id: str
    title: str
    document_type: str
    markdown_path: str
    docx_path: str | None = None
    created_at: datetime


class PatentConversation(BaseModel):
    id: str
    name: str
    requirements: ConversationRequirement = Field(default_factory=ConversationRequirement)
    patent_context: PatentContext = Field(default_factory=PatentContext)
    attachments: list[PatentAttachment] = Field(default_factory=list)
    messages: list[PatentConversationMessage] = Field(default_factory=list)
    generated_documents: list[GeneratedDocument] = Field(default_factory=list)
    latest_draft: str = ""
    created_at: datetime
    updated_at: datetime


class ConversationCreateRequest(BaseModel):
    name: str = Field(default="新专利项目", min_length=1, max_length=120)
    requirements: ConversationRequirement = Field(default_factory=ConversationRequirement)


class ConversationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    requirements: ConversationRequirement | None = None
    messages: list[PatentConversationMessage] | None = None
    latest_draft: str | None = Field(default=None, max_length=2_000_000)


class GitCloneRequest(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    branch: str | None = Field(default=None, max_length=120)


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    limit: int = Field(default=8, ge=1, le=30)


class KnowledgeSearchHit(BaseModel):
    name: str
    excerpt: str
    score: float | None = None
    source_path: str | None = None
