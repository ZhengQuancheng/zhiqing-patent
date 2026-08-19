from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated, Literal

from agno.os import AgentOS
from agno.os.interfaces.agui import AGUI
from fastapi import File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response

from app.agent import patent_runtime
from app.exporting import build_export_zip, content_disposition
from app.knowledge import knowledge_manager
from app.materials import (
    delete_attachment_files,
    ingest_git,
    ingest_upload,
    validate_public_git_url,
    workspace_dir,
)
from app.schemas import (
    ConnectionTestResult,
    ConversationCreateRequest,
    ConversationUpdateRequest,
    GitCloneRequest,
    KnowledgeSearchHit,
    KnowledgeSearchRequest,
    RuntimeSettingsUpdate,
    RuntimeSettingsView,
)
from app.skill_registry import skill_registry
from app.store import store

logger = logging.getLogger("patent_agent.api")

runtime = patent_runtime
agent_os = AgentOS(
    name="patent-agent-os",
    agents=[runtime.agent],
    interfaces=[AGUI(agent=runtime.agent)],
)
app = agent_os.get_app()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        runtime.settings.frontend_origin,
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _settings_view() -> RuntimeSettingsView:
    settings = runtime.settings
    attachment_count = sum(len(item.attachments) for item in store.list())
    return RuntimeSettingsView(
        model_base_url=settings.model_base_url,
        model_id=settings.model_id,
        embedding_base_url=settings.embedding_base_url,
        embedding_model_id=settings.embedding_model_id,
        embedding_dimensions=settings.embedding_dimensions,
        embedding_send_dimensions=settings.embedding_send_dimensions,
        reranker_base_url=settings.reranker_base_url,
        reranker_model_id=settings.reranker_model_id,
        retrieval_candidates=settings.retrieval_candidates,
        reranker_top_n=settings.reranker_top_n,
        chunk_size=settings.chunk_size,
        credentials={
            "model": bool(settings.model_api_key),
            "embedding": bool(settings.embedding_api_key),
            "reranker": bool(settings.reranker_api_key),
        },
        attachment_count=attachment_count,
        embedding_locked=attachment_count > 0,
    )


@app.get("/api/health")
async def health() -> dict[str, object]:
    return {
        "status": "ok" if runtime.settings.model_api_key else "configuration_required",
        "agent": runtime.agent.id,
        "model": runtime.settings.model_id,
        "credentials_configured": bool(runtime.settings.model_api_key),
        "knowledge": {
            "vector_db": "LanceDB",
            "embedding_model": runtime.settings.embedding_model_id,
            "reranker_model": runtime.settings.reranker_model_id,
            "embedding_credentials": bool(runtime.settings.embedding_api_key),
            "reranker_credentials": bool(runtime.settings.reranker_api_key),
        },
        "skills": skill_registry.public_capabilities(),
    }


@app.get("/api/settings", response_model=RuntimeSettingsView)
async def settings_get() -> RuntimeSettingsView:
    return _settings_view()


@app.put("/api/settings", response_model=RuntimeSettingsView)
async def settings_update(payload: RuntimeSettingsUpdate) -> RuntimeSettingsView:
    try:
        await runtime.apply_settings(payload)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _settings_view()


@app.post("/api/settings/test", response_model=ConnectionTestResult)
async def settings_test() -> ConnectionTestResult:
    try:
        return await runtime.test_connection("main_model")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"连接测试失败：{exc}") from exc


@app.post(
    "/api/settings/test/{component}",
    response_model=ConnectionTestResult,
)
async def settings_component_test(
    component: Literal["main_model", "embedding", "reranker"],
) -> ConnectionTestResult:
    try:
        return await runtime.test_connection(component)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"连接测试失败：{exc}") from exc


@app.get("/api/conversations")
async def conversations_list():
    return store.list()


@app.post("/api/conversations", status_code=201)
async def conversations_create(payload: ConversationCreateRequest):
    conversation = store.create(payload)
    logger.info("Created patent project %s", conversation.id)
    return conversation


@app.get("/api/conversations/{conversation_id}")
async def conversations_get(conversation_id: str):
    try:
        conversation = store.get(conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="专利项目不存在")
    return conversation


@app.put("/api/conversations/{conversation_id}")
async def conversations_update(conversation_id: str, payload: ConversationUpdateRequest):
    try:
        conversation = store.update(conversation_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="专利项目不存在")
    return conversation


@app.delete("/api/conversations/{conversation_id}", status_code=204)
async def conversations_delete(conversation_id: str) -> Response:
    try:
        if store.get(conversation_id) is None:
            raise HTTPException(status_code=404, detail="专利项目不存在")
        knowledge_manager.clear(conversation_id)
        runtime.db.delete_session(conversation_id)
        store.delete(conversation_id)
        logger.info("Deleted patent project and isolated workspace %s", conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(status_code=204)


@app.post("/api/conversations/{conversation_id}/attachments")
async def attachments_upload(conversation_id: str, files: Annotated[list[UploadFile], File(...)]):
    if store.get(conversation_id) is None:
        raise HTTPException(status_code=404, detail="专利项目不存在")
    conversation = None
    for upload in files:
        try:
            attachment = await ingest_upload(conversation_id, upload)
            conversation = store.add_attachment(conversation_id, attachment)
            logger.info(
                "Indexed attachment %s into project %s (%d chunks)",
                attachment.id,
                conversation_id,
                attachment.indexed_chunks,
            )
        except ValueError as exc:
            logger.warning("Rejected attachment for project %s: %s", conversation_id, exc)
            detail = f"解析 {upload.filename or '文件'} 失败：{exc}"
            raise HTTPException(status_code=422, detail=detail) from exc
        except Exception as exc:
            logger.exception("Attachment indexing failed for project %s", conversation_id)
            detail = f"索引 {upload.filename or '文件'} 失败：{exc}"
            raise HTTPException(status_code=500, detail=detail) from exc
    return conversation or store.get(conversation_id)


@app.delete("/api/conversations/{conversation_id}/attachments/{attachment_id}")
async def attachments_delete(conversation_id: str, attachment_id: str):
    removed = store.remove_attachment(conversation_id, attachment_id)
    if removed is None:
        raise HTTPException(status_code=404, detail="资料不存在")
    conversation, attachment = removed
    delete_attachment_files(conversation_id, attachment)
    await knowledge_manager.rebuild(conversation_id)
    return conversation


@app.post("/api/conversations/{conversation_id}/git")
async def repositories_add(conversation_id: str, payload: GitCloneRequest):
    conversation = store.get(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="专利项目不存在")
    try:
        normalized_url = validate_public_git_url(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if any(
        item.source_url == normalized_url and item.branch == payload.branch
        for item in conversation.attachments
    ):
        raise HTTPException(status_code=409, detail="该仓库与分支已接入当前项目")
    try:
        attachment = await ingest_git(conversation_id, normalized_url, payload.branch)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    logger.info("Indexed public repository %s into project %s", payload.url, conversation_id)
    return store.add_attachment(conversation_id, attachment)


@app.post(
    "/api/conversations/{conversation_id}/search",
    response_model=list[KnowledgeSearchHit],
)
async def knowledge_search(conversation_id: str, payload: KnowledgeSearchRequest):
    if store.get(conversation_id) is None:
        raise HTTPException(status_code=404, detail="专利项目不存在")
    return knowledge_manager.search(conversation_id, payload.query, payload.limit)


@app.get("/api/conversations/{conversation_id}/documents/{document_id}")
async def documents_download(conversation_id: str, document_id: str, format: str = "docx"):
    conversation = store.get(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="专利项目不存在")
    document = next((item for item in conversation.generated_documents if item.id == document_id), None)
    if document is None:
        raise HTTPException(status_code=404, detail="成果文件不存在")
    relative = document.markdown_path if format == "md" else document.docx_path
    if not relative:
        raise HTTPException(status_code=404, detail="所选格式不存在")
    root = workspace_dir(conversation_id).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail="成果文件已丢失")
    media_type = (
        "text/markdown; charset=utf-8"
        if path.suffix == ".md"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return FileResponse(path, filename=Path(path).name, media_type=media_type)


@app.get("/api/conversations/{conversation_id}/export")
async def conversations_export(conversation_id: str):
    conversation = store.get(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="专利项目不存在")
    payload, filename = build_export_zip(conversation)
    return Response(
        payload,
        media_type="application/zip",
        headers={"Content-Disposition": content_disposition(filename)},
    )


if __name__ == "__main__":
    agent_os.serve(app="app.main:app", host="127.0.0.1", port=8000, reload=True)
