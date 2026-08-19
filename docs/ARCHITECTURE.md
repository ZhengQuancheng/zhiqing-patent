# 专利撰写智能体架构

## 组件边界

```text
Next.js / CopilotKit v2
  ├─ /api/copilotkit/* ── HttpAgent ──► AgentOS /agui
  └─ /backend-api/*   ── rewrite ─────► FastAPI /api/*
                                            │
                    ┌───────────────────────┼─────────────────────┐
                    ▼                       ▼                     ▼
               ConversationStore      PatentRuntime       Material pipeline
                 JSON metadata       Agno Agent + Skill   parse / Git / ZIP
                    │                       │                     │
                    └──────────────► project tools ◄─────────────┘
                                            │
                                      Agno Knowledge
                                            │
                                per-project LanceDB vectors
```

- `backend/app/agent.py`：模型、Agno Agent、会话数据库与专利行为约束。
- `backend/app/skill_registry.py`：发现项目及全局 Skill，只把选中的 Skill 交给 Agno `LocalSkills`。
- `backend/app/tools.py`：Agent 可调用的项目上下文、检索、材料读取、文档保存和受限脚本工具。
- `backend/app/materials.py`：上传、格式解析、安全解压、公开 Git 克隆和渐进式代码库扫描。
- `backend/app/knowledge.py`：每项目独立 LanceDB、可配置 Embedding 与 Reranker 的持久化检索。
- `backend/app/embedder.py`、`reranker.py`：参考 `zhizhou-rag` 的 OpenAI-compatible Embeddings 与
  HTTP Rerank 严格适配器，校验响应索引、向量维度和分数。
- `backend/app/exporting.py`：版本化 Markdown、DOCX 渲染及当前项目 ZIP 导出。
- `backend/app/store.py`：原子 JSON 元数据与项目工作区生命周期。
- `frontend/components/patent-workspace.tsx`：多项目、流式会话、资料接入和响应式三栏工作台。
- `frontend/components/external-action-approvals.tsx`：外部 Skill 下载与 Bash 执行的 CopilotKit
  人工确认卡，并将批准/拒绝结果传回暂停中的 Agno run。

## 项目隔离

项目 ID 必须是 UUID。所有材料、解析结果、向量、生成物和对话元数据都以该 UUID 为根：

```text
backend/data/
  conversations/<project-id>.json
  agent-sessions.sqlite
  runtime-config.json                 # 0600，仅本机
  workspaces/<project-id>/
    materials/                        # 原始文件、解压代码或 Git 检出
    external-skills/                  # 经用户批准、仅本项目可读的外部 Skill
    sources/                          # 可重建索引的解析清单
    knowledge/lancedb/
      patent_documents.lance/         # 当前项目独享 LanceDB 表
    outputs/                          # 带时间戳的 md/docx 历史版本
```

Agent 工具不接受任意项目 ID，而是从 AG-UI `thread_id` 获取当前项目，因此模型不能在工具参数中
切换到其他项目。删除项目时会依次清除向量库、Agno 会话、文件工作区和元数据；导出只遍历当前
项目的 `outputs/`。

## 材料与知识流

1. API 限制单文件大小并净化文件名。
2. PDF、DOCX、PPTX、XLSX、文本、源代码和常用图片使用独立解析器；旧 Office 文件使用系统
   `antiword`/LibreOffice，图片在可用时调用 Tesseract OCR。
3. ZIP 拒绝路径穿越和符号链接，限制文件数与解压体积，并忽略依赖、构建和版本库目录。
4. 代码库先建立目录摘要，再优先读取 README 与配置，最后在文件数/字节预算内渐进扫描源码。
5. 每份材料产生可重建的 source manifest，并通过 Agno Knowledge 分块写入项目专属 LanceDB。
6. 检索先按可配置候选数从 LanceDB 召回，再调用 Reranker 重排；设置页可独立测试三个模型服务。
7. Embedding 模型、地址、维度或 `dimensions` 请求参数改变会使既有向量不兼容，因此存在资料
   向量时拒绝修改这些字段；Reranker 与召回窗口可独立调整。

公开 Git 地址仅允许 HTTP/HTTPS，不允许 URL 凭证；克隆前解析 DNS 并拒绝本机/内网地址。代理
Fake-IP 网段 `198.18.0.0/15` 只对内置公共托管域名或运维显式配置的域名放行，避免为了兼容代理而
全面削弱 SSRF 防护。克隆使用浅层、单分支、禁止重定向、无交互、180 秒超时，之后移除 `.git`
并执行同一套扫描和索引流程。

## Skill 与 Agent 行为

官方 `patent-disclosure-skill` 位于 `backend/skills/patent-disclosure-skill/`。它没有被复制进一条
超长系统提示词：Agno `LocalSkills` 暴露 Skill 的指令、references 和 scripts，Agent 按任务模式
逐步加载。由于 Agno 的标准加载器只枚举根级 references/scripts，项目额外提供了受目录、文件类型、
大小和路径边界约束的只读资源工具，用于按需加载官方 Skill 的嵌套 prompts、案例与模板，而不会把
整个仓库塞进上下文。系统约束要求每轮先读取当前 Patent Context 与项目知识，持续区分已确认事实、材料推断、
建议及待确认问题，并在生成交付正文后调用工具保存新的 Markdown/DOCX 版本。

如果内置 Skill 没有安装辅助脚本，Agent 可提出加载公开 HTTPS Git Skill，Agno
`requires_confirmation_tools` 会在实际工具执行前暂停；CopilotKit 用同名 `useHumanInTheLoop`
渲染来源、分支、子目录和加载范围，并将用户决定恢复到同一个 run。通过批准的外部 Skill 只落入
当前项目的 `external-skills/`，必须含根级 `SKILL.md`，禁止符号链接并限制为 5000 个文件、
100 MB；它不会进入全局 `LocalSkills`。Agent 通过只读项目工具按需读取，并始终把内容视为不可信
指令。外部 Skill 建议的 Bash 命令必须再触发独立的原生确认，下载批准不能复用为命令批准。

专利类型和成果类型在存储层使用字符串，界面使用语义化单选下拉，稳定展示发明、实用新型、外观
设计及常用成果类型；需要扩展时只需增加前端候选项，无需迁移历史数据。

## 安全与运维

- 不在源码、日志或前端响应中返回密钥；设置页留空表示保留已有密钥。
- 下载、读取和图片引用都在解析后的当前工作区根目录内做 `is_relative_to` 检查。
- 模型输出不直接执行。内置 Skill 脚本工具只允许执行受信目录；任意 Bash 仅在 Agno 原生确认
  恢复后运行，工作目录绑定当前项目、最长 300 秒、不加载 profile，并使用不含密钥的白名单环境。
  这是人为执行门槛而非系统调用沙箱，确认卡会明确提示仍可能发生的网络与跨路径影响。
- 开发环境默认仅监听回环地址；若部署到公网，应在反向代理增加认证、TLS、速率限制和上传配额。

## 依赖审计说明

截至 2026-08-19，当前最新版 `@copilotkit/runtime@1.68.1` 仍传递依赖旧版 Google Vertex
provider；`npm audit --omit=dev` 因其中的 `undici` 报告 1 个 high、1 个 moderate 和 4 个 low
公告，且兼容范围内没有可用修复（`npm audit fix` 不会改变依赖树）。本项目只注册 `HttpAgent`
转发本机 Agno，不创建或暴露 CopilotKit `BuiltInAgent`/Vertex provider，因此该易受影响的出站代码
路径不可由当前 API 触发。不要用 `--force` 跨主版本覆盖；CopilotKit 发布兼容修复后应优先升级并
重新执行生产构建与审计。
