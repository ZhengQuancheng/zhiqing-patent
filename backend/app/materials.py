from __future__ import annotations

import io
import ipaddress
import json
import mimetypes
import os
import re
import shutil
import socket
import subprocess
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from docx import Document as DocxDocument
from fastapi import UploadFile
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation
from pypdf import PdfReader

from app.config import Settings, get_settings
from app.knowledge import knowledge_manager
from app.schemas import PatentAttachment

ARCHIVE_LIMIT_FILES = 8_000
ARCHIVE_LIMIT_BYTES = 400 * 1024 * 1024
INDEX_LIMIT_BYTES = 10 * 1024 * 1024
FILE_TEXT_LIMIT = 500_000
TREE_LIMIT = 500
PROXY_FAKE_IP_NETWORKS = (ipaddress.ip_network("198.18.0.0/15"),)
DEFAULT_PUBLIC_GIT_HOSTS = frozenset(
    {
        "atomgit.com",
        "bitbucket.org",
        "codeberg.org",
        "gitee.com",
        "gitcode.com",
        "github.com",
        "gitlab.com",
    }
)
SKIP_PARTS = {
    ".git",
    ".hg",
    ".svn",
    ".idea",
    ".vscode",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
    "target",
    "coverage",
    "__pycache__",
    ".next",
}
TEXT_SUFFIXES = {
    ".txt",
    ".md",
    ".markdown",
    ".rst",
    ".py",
    ".pyi",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".vue",
    ".svelte",
    ".java",
    ".kt",
    ".kts",
    ".go",
    ".rs",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cs",
    ".php",
    ".rb",
    ".swift",
    ".scala",
    ".sql",
    ".sh",
    ".bash",
    ".zsh",
    ".ps1",
    ".yaml",
    ".yml",
    ".json",
    ".toml",
    ".ini",
    ".cfg",
    ".conf",
    ".xml",
    ".html",
    ".css",
    ".scss",
    ".proto",
    ".graphql",
    ".dockerfile",
}
DOCUMENT_SUFFIXES = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
CONFIG_NAMES = {
    "dockerfile",
    "makefile",
    "readme",
    "license",
    "gemfile",
    "procfile",
    "pom.xml",
    "package-lock.json",
    "uv.lock",
}


def _settings() -> Settings:
    return get_settings()


def workspace_dir(conversation_id: str) -> Path:
    root = _settings().workspaces_dir / conversation_id
    for child in ("materials", "sources", "outputs", "knowledge"):
        (root / child).mkdir(parents=True, exist_ok=True)
    return root


def materials_dir(conversation_id: str) -> Path:
    return workspace_dir(conversation_id) / "materials"


def outputs_dir(conversation_id: str) -> Path:
    return workspace_dir(conversation_id) / "outputs"


def sources_dir(conversation_id: str) -> Path:
    return workspace_dir(conversation_id) / "sources"


def safe_filename(name: str) -> str:
    basename = Path(name.replace("\\", "/")).name.strip()
    cleaned = re.sub(r"[^\w.()\-\u3400-\u9fff ]+", "_", basename, flags=re.UNICODE)
    return cleaned[:180].strip(" .") or "material"


def unique_path(root: Path, name: str) -> Path:
    candidate = root / safe_filename(name)
    index = 2
    while candidate.exists():
        candidate = root / f"{Path(name).stem}-{index}{Path(name).suffix}"
        index += 1
    return candidate


def relative_workspace_path(conversation_id: str, path: Path) -> str:
    return str(path.resolve().relative_to(workspace_dir(conversation_id).resolve()))


def summarize_tree(root: Path, limit: int = TREE_LIMIT) -> str:
    if not root.exists():
        return "（空）"
    lines: list[str] = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part.lower() in SKIP_PARTS for part in relative.parts):
            continue
        suffix = "/" if path.is_dir() else ""
        lines.append(f"{relative}{suffix}")
        if len(lines) >= limit:
            lines.append("…（目录过长，已截断）")
            break
    return "\n".join(lines) or "（空）"


def _decode_text(content: bytes) -> str:
    if b"\x00" in content[:4000]:
        raise ValueError("检测到二进制内容")
    for encoding in ("utf-8-sig", "gb18030", "big5"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _pdf_fragments(path: Path) -> list[dict[str, str]]:
    reader = PdfReader(str(path))
    fragments = []
    for index, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        if text:
            fragments.append(
                {"name": path.name, "source_path": f"{path.name}#page={index + 1}", "text": text}
            )
    if not fragments:
        raise ValueError("PDF 未提取到文本；扫描件请先 OCR")
    return fragments


def _docx_fragments(path: Path) -> list[dict[str, str]]:
    document = DocxDocument(str(path))
    lines = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            lines.append(" | ".join(cell.text.strip() for cell in row.cells))
    text = "\n\n".join(lines).strip()
    if not text:
        raise ValueError("Word 文档未提取到文本")
    return [{"name": path.name, "source_path": path.name, "text": text}]


def _legacy_office_text(path: Path) -> str:
    commands = (["antiword", str(path)], ["soffice", "--headless", "--convert-to", "txt:Text", str(path)])
    for command in commands:
        if shutil.which(command[0]) is None:
            continue
        if command[0] == "soffice":
            with tempfile.TemporaryDirectory() as target:
                completed = subprocess.run(
                    [*command, "--outdir", target], capture_output=True, timeout=90, check=False
                )
                result = Path(target) / f"{path.stem}.txt"
                if completed.returncode == 0 and result.is_file():
                    return _decode_text(result.read_bytes()).strip()
        else:
            completed = subprocess.run(command, capture_output=True, timeout=60, check=False)
            if completed.returncode == 0:
                return _decode_text(completed.stdout).strip()
    raise ValueError("旧版 Office 文件需要安装 LibreOffice（或 DOC 使用 antiword）")


def _pptx_fragments(path: Path) -> list[dict[str, str]]:
    presentation = Presentation(str(path))
    fragments: list[dict[str, str]] = []
    for index, slide in enumerate(presentation.slides):
        texts = [
            shape.text.strip() for shape in slide.shapes if hasattr(shape, "text") and shape.text.strip()
        ]
        if texts:
            fragments.append(
                {
                    "name": path.name,
                    "source_path": f"{path.name}#slide={index + 1}",
                    "text": "\n".join(texts),
                }
            )
    if not fragments:
        raise ValueError("演示文稿未提取到文本")
    return fragments


def _xlsx_fragments(path: Path) -> list[dict[str, str]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    fragments: list[dict[str, str]] = []
    for sheet in workbook.worksheets:
        rows = []
        for row in sheet.iter_rows(values_only=True):
            values = [str(value) if value is not None else "" for value in row]
            if any(values):
                rows.append("\t".join(values))
            if len(rows) >= 10_000:
                rows.append("[工作表过长，已截断]")
                break
        if rows:
            fragments.append(
                {"name": path.name, "source_path": f"{path.name}#{sheet.title}", "text": "\n".join(rows)}
            )
    return fragments


def _image_fragments(path: Path) -> list[dict[str, str]]:
    with Image.open(path) as image:
        image_format = image.format or path.suffix
        description = f"图片资料 {path.name}，尺寸 {image.width}×{image.height}，格式 {image_format}."
    if shutil.which("tesseract"):
        completed = subprocess.run(
            ["tesseract", str(path), "stdout", "-l", "chi_sim+eng"],
            capture_output=True,
            timeout=90,
            check=False,
        )
        if completed.returncode == 0 and completed.stdout.strip():
            description += "\n\nOCR 文本：\n" + _decode_text(completed.stdout)
    else:
        description += " 当前环境未安装 OCR；Agent 应将可见细节标记为待确认。"
    return [{"name": path.name, "source_path": path.name, "text": description}]


def extract_file(path: Path, source_path: str | None = None) -> list[dict[str, str]]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        fragments = _pdf_fragments(path)
    elif suffix == ".docx":
        fragments = _docx_fragments(path)
    elif suffix in {".doc", ".ppt", ".xls"}:
        fragments = [{"name": path.name, "source_path": path.name, "text": _legacy_office_text(path)}]
    elif suffix == ".pptx":
        fragments = _pptx_fragments(path)
    elif suffix == ".xlsx":
        fragments = _xlsx_fragments(path)
    elif suffix in IMAGE_SUFFIXES:
        fragments = _image_fragments(path)
    elif suffix in TEXT_SUFFIXES or path.name.lower() in CONFIG_NAMES or not suffix:
        text = _decode_text(path.read_bytes()[: FILE_TEXT_LIMIT + 1])
        if len(text) > FILE_TEXT_LIMIT:
            text = text[:FILE_TEXT_LIMIT] + "\n[文件过长，已截断索引]"
        fragments = [{"name": path.name, "source_path": path.name, "text": text}]
    else:
        raise ValueError(f"不支持的文件类型：{suffix or '无扩展名'}")
    if source_path:
        for fragment in fragments:
            fragment["source_path"] = source_path + fragment["source_path"][len(path.name) :]
    return fragments


def _is_indexable(path: Path) -> bool:
    return (
        path.suffix.lower() in TEXT_SUFFIXES | DOCUMENT_SUFFIXES | IMAGE_SUFFIXES
        or path.name.lower() in CONFIG_NAMES
    )


def collect_project_fragments(root: Path) -> list[dict[str, str]]:
    fragments = [
        {
            "name": "目录结构",
            "source_path": ".",
            "text": "项目目录结构：\n" + summarize_tree(root),
        }
    ]
    candidates: list[tuple[int, Path]] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if any(part.lower() in SKIP_PARTS for part in relative.parts) or not _is_indexable(path):
            continue
        name = path.name.lower()
        priority = 0 if name.startswith("readme") else 1 if name in CONFIG_NAMES else 2
        candidates.append((priority, path))
    consumed = 0
    for _, path in sorted(candidates, key=lambda item: (item[0], len(item[1].parts), str(item[1])))[:500]:
        if consumed >= INDEX_LIMIT_BYTES:
            break
        try:
            extracted = extract_file(path, str(path.relative_to(root)))
        except (OSError, ValueError, zipfile.BadZipFile):
            continue
        for fragment in extracted:
            remaining = INDEX_LIMIT_BYTES - consumed
            if remaining <= 0:
                break
            text = fragment["text"][:remaining]
            consumed += len(text.encode("utf-8", errors="ignore"))
            fragment["text"] = text
            fragments.append(fragment)
    return fragments


def _safe_extract_zip(content: bytes, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        infos = archive.infolist()
        if len(infos) > ARCHIVE_LIMIT_FILES:
            raise ValueError("压缩包文件数量过多")
        if sum(info.file_size for info in infos) > ARCHIVE_LIMIT_BYTES:
            raise ValueError("压缩包解压后超过 400 MB")
        for info in infos:
            raw_name = info.filename.replace("\\", "/")
            if raw_name.startswith("/") or re.match(r"^[A-Za-z]:/", raw_name):
                raise ValueError("压缩包包含非法路径（绝对路径）")
            normalized = raw_name.lstrip("/")
            parts = Path(normalized).parts
            if info.is_dir() or not parts or any(part.lower() in SKIP_PARTS for part in parts):
                continue
            mode = info.external_attr >> 16
            is_symlink = (mode & 0o170000) == 0o120000
            if info.flag_bits & 0x1:
                raise ValueError("不支持加密压缩包")
            if ".." in parts or is_symlink:
                raise ValueError("压缩包包含非法路径或符号链接")
            target = (destination / Path(*parts)).resolve()
            if not target.is_relative_to(destination.resolve()):
                raise ValueError("压缩包包含越界路径")
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)


def _write_source_manifest(conversation_id: str, attachment_id: str, fragments: list[dict[str, str]]) -> None:
    path = sources_dir(conversation_id) / f"{attachment_id}.json"
    payload = {"attachment_id": attachment_id, "fragments": fragments}
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


async def ingest_upload(conversation_id: str, upload: UploadFile) -> PatentAttachment:
    settings = _settings()
    content = await upload.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if not content:
        raise ValueError("不能上传空文件")
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise ValueError(f"单个文件不能超过 {settings.max_upload_mb} MB")
    name = safe_filename(upload.filename or "material")
    suffix = Path(name).suffix.lower()
    attachment_id = str(uuid4())
    material_root = materials_dir(conversation_id)

    if suffix == ".zip":
        destination = unique_path(material_root, Path(name).stem)
        _safe_extract_zip(content, destination)
        fragments = collect_project_fragments(destination)
        stored_path = destination
        kind = "archive"
    else:
        stored_path = unique_path(material_root, name)
        stored_path.write_bytes(content)
        try:
            fragments = extract_file(stored_path)
        except Exception:
            stored_path.unlink(missing_ok=True)
            raise
        kind = "image" if suffix in IMAGE_SUFFIXES else "document"

    _write_source_manifest(conversation_id, attachment_id, fragments)
    try:
        indexed = await knowledge_manager.index_fragments(conversation_id, attachment_id, fragments)
    except Exception:
        (sources_dir(conversation_id) / f"{attachment_id}.json").unlink(missing_ok=True)
        if stored_path.is_dir():
            shutil.rmtree(stored_path)
        else:
            stored_path.unlink(missing_ok=True)
        raise
    preview = "\n\n".join(fragment["text"] for fragment in fragments)[:6000]
    return PatentAttachment(
        id=attachment_id,
        name=name,
        content_type=upload.content_type or mimetypes.guess_type(name)[0] or "application/octet-stream",
        size=len(content),
        kind=kind,
        path=relative_workspace_path(conversation_id, stored_path),
        extracted_text=preview,
        indexed_chunks=indexed,
        created_at=datetime.now(UTC),
    )


def validate_public_git_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or not parsed.path.strip("/"):
        raise ValueError("仅支持有效的公开 HTTP/HTTPS Git 仓库")
    if parsed.username or parsed.password:
        raise ValueError("Git 地址不能包含账号或密码")
    hostname = parsed.hostname.rstrip(".").lower()
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        addresses = {ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(hostname, port)}
    except (socket.gaierror, ValueError) as exc:
        raise ValueError("无法解析 Git 仓库域名") from exc
    if not addresses:
        raise ValueError("无法解析 Git 仓库域名")

    unsafe_addresses = [address for address in addresses if not address.is_global]
    if unsafe_addresses:
        only_proxy_fake_ips = all(
            any(address in network for network in PROXY_FAKE_IP_NETWORKS) for address in unsafe_addresses
        )
        configured_hosts = {
            item.strip().rstrip(".").lower()
            for item in get_settings().git_fake_ip_hosts.split(",")
            if item.strip()
        }
        trusted_fake_ip_host = hostname in DEFAULT_PUBLIC_GIT_HOSTS | configured_hosts
        if only_proxy_fake_ips and parsed.scheme == "https" and port == 443:
            if not trusted_fake_ip_host:
                raise ValueError(
                    "Git 域名解析为代理 Fake-IP；如确认是公开仓库，请将域名加入 PATENT_GIT_FAKE_IP_HOSTS"
                )
        else:
            raise ValueError("不允许克隆本机或内网仓库")

    if any(address.is_loopback or address.is_link_local for address in addresses):
        raise ValueError("不允许克隆本机或内网仓库")
    path = parsed.path.rstrip("/")
    return urlunsplit((parsed.scheme, parsed.netloc.lower(), path, "", ""))


async def ingest_git(conversation_id: str, url: str, branch: str | None = None) -> PatentAttachment:
    normalized = validate_public_git_url(url)
    if branch and (
        not re.fullmatch(r"[A-Za-z0-9._/\-]+", branch)
        or branch.startswith("-")
        or ".." in branch
        or "@{" in branch
    ):
        raise ValueError("分支名称包含非法字符")
    repo_name = safe_filename(Path(urlsplit(normalized).path).stem or "repository")
    destination = unique_path(materials_dir(conversation_id), repo_name)
    command = [
        "git",
        "-c",
        "http.followRedirects=false",
        "clone",
        "--depth",
        "1",
        "--single-branch",
    ]
    if branch:
        command.extend(["--branch", branch])
    command.extend([normalized, str(destination)])
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=180,
            env={
                **os.environ,
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_LFS_SKIP_SMUDGE": "1",
                "GIT_TERMINAL_PROMPT": "0",
            },
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        shutil.rmtree(destination, ignore_errors=True)
        raise RuntimeError("Git clone 超时（180 秒）") from exc
    if completed.returncode != 0:
        shutil.rmtree(destination, ignore_errors=True)
        detail = (completed.stderr or completed.stdout or "git clone 失败").strip()
        raise RuntimeError(detail[-1000:])
    repository_size = sum(path.stat().st_size for path in destination.rglob("*") if path.is_file())
    if repository_size > ARCHIVE_LIMIT_BYTES:
        shutil.rmtree(destination, ignore_errors=True)
        raise ValueError("仓库检出后超过 400 MB")
    shutil.rmtree(destination / ".git", ignore_errors=True)
    fragments = collect_project_fragments(destination)
    attachment_id = str(uuid4())
    _write_source_manifest(conversation_id, attachment_id, fragments)
    try:
        indexed = await knowledge_manager.index_fragments(conversation_id, attachment_id, fragments)
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        (sources_dir(conversation_id) / f"{attachment_id}.json").unlink(missing_ok=True)
        raise
    return PatentAttachment(
        id=attachment_id,
        name=repo_name,
        content_type="application/x-git",
        size=repository_size,
        kind="repository",
        path=relative_workspace_path(conversation_id, destination),
        source_url=normalized,
        branch=branch,
        extracted_text="\n\n".join(fragment["text"] for fragment in fragments)[:6000],
        indexed_chunks=indexed,
        created_at=datetime.now(UTC),
    )


def delete_attachment_files(conversation_id: str, attachment: PatentAttachment) -> None:
    root = workspace_dir(conversation_id).resolve()
    target = (root / attachment.path).resolve()
    if target.is_relative_to(root):
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink(missing_ok=True)
    (sources_dir(conversation_id) / f"{attachment.id}.json").unlink(missing_ok=True)


def read_material(conversation_id: str, relative_path: str, max_chars: int = 30_000) -> str:
    root = materials_dir(conversation_id).resolve()
    target = (root / relative_path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise ValueError("材料路径不存在或越界")
    fragments = extract_file(target, str(target.relative_to(root)))
    return "\n\n".join(fragment["text"] for fragment in fragments)[:max_chars]
