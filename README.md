# README

本仓库现已包含可运行的 `backend/` 与 `frontend/`。后端使用 Agno 2.9、AgentOS、AG-UI、
FastAPI、项目独享的 LanceDB 向量库以及官方 `patent-disclosure-skill`；前端使用 Next.js 16、
React 19 与 CopilotKit v2。

## 1. 启动后端

需要 Python 3.12、`uv`，以及兼容 OpenAI Chat Completions、Embeddings 和 HTTP Rerank 的模型
服务。默认主模型为 DeepSeek V4 Flash；参考 `zhizhou-rag`，默认 Embedding 为 `BAAI/bge-m3`
（1024 维）、Reranker 为 `BAAI/bge-reranker-v2-m3`。三个密钥彼此独立，只从环境变量或设置页
写入的本地 `0600` 配置文件读取。

```bash
cd backend
cp .env.example .env
# 编辑 .env，填写主模型、Embedding 和 Reranker 的地址/密钥
uv sync
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

健康检查：`http://127.0.0.1:8000/api/health`；AG-UI 端点：
`http://127.0.0.1:8000/agui`。

## 2. 启动前端

需要 Node.js 20.9 或更高版本。

```bash
cd frontend
cp .env.local.example .env.local
npm install
npm run dev
```

打开 `http://localhost:3000`。设置页可分别修改并测试主模型、Embedding 与 Reranker，还可设置
LanceDB 初始召回数、重排保留数和分块大小。Embedding/Reranker 地址是完整请求地址（包括
`/v1/embeddings` 或 `/v1/rerank`）；已有资料向量时会锁定 Embedding 地址、模型和维度，防止
同一 LanceDB 表混入不兼容向量。

每个专利项目使用独立目录：

```text
backend/data/workspaces/<project-id>/knowledge/lancedb/patent_documents.lance
```

## 3. CopilotKit 开发提示

前端同时提供 `/api/copilotkit/info` 多路由发现端点和 `/api/copilotkit` 单路由兼容端点。如果看到
`Runtime info request failed with status 404`，先确认这两个端点都不是 404，并重启曾缓存旧路由的
Next 开发进程。`Lit is in dev mode` 来自 CopilotKit 间接依赖的 Lit 开发构建，是 `next dev` 下的
提示而非运行错误；生产构建使用优化版本，无需通过屏蔽日志处理。

## 4. Git 仓库接入

Git 地址仅支持不含账号密码的公开 HTTP/HTTPS 仓库。系统会拒绝回环、内网和链路本地地址，避免
服务端请求伪造。在启用代理/VPN Fake-IP DNS 时，GitHub、GitLab、Gitee、Bitbucket、Codeberg、
GitCode 和 AtomGit 解析到 `198.18.0.0/15` 仍可安全接入；其他确认公开的托管域名可在后端 `.env`
中显式加入：

```dotenv
PATENT_GIT_FAKE_IP_HOSTS=git.example.com,code.example.com
```

## 5. 外部 Skill 与 Bash 授权

当内置 Skill 缺少安装辅助脚本或现有能力不足时，Agent 可以提出两类操作，但不能自行批准：

- **加载外部 Skill**：界面会列出公开 HTTPS Git 仓库、分支/标签、Skill 子目录和项目内名称。
  用户批准后，系统才会浅克隆并校验 `SKILL.md`、大小、文件数和符号链接；内容只保存到
  `backend/data/workspaces/<project-id>/external-skills/`，不会安装到全局 Skill 目录。
- **执行 Bash**：界面会逐字展示命令、项目工作目录和超时。每条命令都要单独批准；下载 Skill
  的批准不包含该 Skill 推荐的命令。执行环境不加载 shell profile，并剥离密钥类环境变量。

外部 Skill 始终按不可信内容处理，不能覆盖系统指令或内置 Skill 规则。Bash 确认是一道人为执行
门槛，并非操作系统沙箱：批准的命令仍可能访问网络或修改命令中明确指定的其他路径。点击“拒绝”
后不会执行，也不允许 Agent 换成等效命令绕过确认。

## 6. 验证

```bash
cd backend
uv run ruff check app tests
uv run pytest -q
uv run python -m scripts.smoke_api

cd ../frontend
npm test
npm run lint
npx tsc --noEmit
npm run build
```

后端测试覆盖项目物理隔离、删除清理、向量索引隔离、ZIP 与外部 Skill 的路径/符号链接防护、
敏感工具原生确认、Bash 环境净化、DOCX 生成和仅当前项目导出。

完整模块边界、数据流、磁盘布局和安全决策见 [架构说明](docs/ARCHITECTURE.md)。
