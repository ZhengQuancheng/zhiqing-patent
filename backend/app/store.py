from __future__ import annotations

import json
import shutil
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from app.config import Settings, get_settings
from app.schemas import (
    ConversationCreateRequest,
    ConversationUpdateRequest,
    GeneratedDocument,
    PatentAttachment,
    PatentContextPatch,
    PatentConversation,
)


def now_utc() -> datetime:
    return datetime.now(UTC)


class ConversationStore:
    """Small, atomic JSON store; large project assets live in isolated workspaces."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._lock = threading.RLock()

    @staticmethod
    def _validated_id(conversation_id: str) -> str:
        try:
            return str(UUID(conversation_id))
        except ValueError as exc:
            raise ValueError("无效的项目 ID") from exc

    def conversation_path(self, conversation_id: str) -> Path:
        return self.settings.conversations_dir / f"{self._validated_id(conversation_id)}.json"

    def workspace(self, conversation_id: str, create: bool = True) -> Path:
        path = self.settings.workspaces_dir / self._validated_id(conversation_id)
        if create:
            for child in ("materials", "sources", "outputs", "knowledge"):
                (path / child).mkdir(parents=True, exist_ok=True)
        return path

    def list(self) -> list[PatentConversation]:
        results: list[PatentConversation] = []
        with self._lock:
            for path in self.settings.conversations_dir.glob("*.json"):
                try:
                    results.append(PatentConversation.model_validate_json(path.read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    continue
        return sorted(results, key=lambda item: item.updated_at, reverse=True)

    def get(self, conversation_id: str) -> PatentConversation | None:
        path = self.conversation_path(conversation_id)
        if not path.is_file():
            return None
        with self._lock:
            return PatentConversation.model_validate_json(path.read_text(encoding="utf-8"))

    def save(self, conversation: PatentConversation) -> PatentConversation:
        path = self.conversation_path(conversation.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        payload = json.dumps(conversation.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"
        with self._lock:
            temporary.write_text(payload, encoding="utf-8")
            temporary.replace(path)
        return conversation

    def create(self, request: ConversationCreateRequest) -> PatentConversation:
        timestamp = now_utc()
        conversation = PatentConversation(
            id=str(uuid4()),
            name=request.name.strip(),
            requirements=request.requirements,
            created_at=timestamp,
            updated_at=timestamp,
        )
        self.workspace(conversation.id)
        return self.save(conversation)

    def update(
        self, conversation_id: str, request: ConversationUpdateRequest
    ) -> PatentConversation | None:
        conversation = self.get(conversation_id)
        if conversation is None:
            return None
        updates: dict[str, object] = {"updated_at": now_utc()}
        if request.name is not None:
            updates["name"] = request.name.strip()
        if request.requirements is not None:
            updates["requirements"] = request.requirements
        if request.messages is not None:
            updates["messages"] = request.messages
        if request.latest_draft is not None:
            updates["latest_draft"] = request.latest_draft
        return self.save(conversation.model_copy(update=updates))

    def delete(self, conversation_id: str) -> bool:
        path = self.conversation_path(conversation_id)
        if not path.exists():
            return False
        workspace = self.workspace(conversation_id, create=False)
        with self._lock:
            path.unlink(missing_ok=True)
            if workspace.is_dir():
                shutil.rmtree(workspace)
        return True

    def add_attachment(
        self, conversation_id: str, attachment: PatentAttachment
    ) -> PatentConversation | None:
        conversation = self.get(conversation_id)
        if conversation is None:
            return None
        updated = conversation.model_copy(
            update={
                "attachments": [*conversation.attachments, attachment],
                "updated_at": now_utc(),
            }
        )
        return self.save(updated)

    def remove_attachment(
        self, conversation_id: str, attachment_id: str
    ) -> tuple[PatentConversation, PatentAttachment] | None:
        conversation = self.get(conversation_id)
        if conversation is None:
            return None
        attachment = next((item for item in conversation.attachments if item.id == attachment_id), None)
        if attachment is None:
            return None
        updated = conversation.model_copy(
            update={
                "attachments": [item for item in conversation.attachments if item.id != attachment_id],
                "updated_at": now_utc(),
            }
        )
        return self.save(updated), attachment

    def patch_context(
        self, conversation_id: str, patch: PatentContextPatch
    ) -> PatentConversation | None:
        conversation = self.get(conversation_id)
        if conversation is None:
            return None
        values = patch.model_dump(exclude_none=True)
        values["updated_at"] = now_utc()
        context = conversation.patent_context.model_copy(update=values)
        return self.save(
            conversation.model_copy(update={"patent_context": context, "updated_at": now_utc()})
        )

    def add_generated_document(
        self, conversation_id: str, document: GeneratedDocument, markdown: str
    ) -> PatentConversation | None:
        conversation = self.get(conversation_id)
        if conversation is None:
            return None
        documents = [*conversation.generated_documents, document][-100:]
        return self.save(
            conversation.model_copy(
                update={
                    "generated_documents": documents,
                    "latest_draft": markdown,
                    "updated_at": now_utc(),
                }
            )
        )


store = ConversationStore()
