"use client";

import {
  Archive,
  Bot,
  ChevronLeft,
  ChevronRight,
  Download,
  FileArchive,
  FileText,
  GitBranch,
  LoaderCircle,
  Menu,
  MessageSquareText,
  Paperclip,
  PanelRight,
  Pencil,
  Plus,
  Send,
  Settings2,
  Sparkles,
  Square,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";
import Link from "next/link";
import {
  ChangeEvent,
  DragEvent,
  FormEvent,
  KeyboardEvent,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  UseAgentUpdate,
  useAgent,
  useCopilotKit,
  useRenderToolCall,
} from "@copilotkit/react-core/v2";
import type { ToolCall, ToolMessage } from "@ag-ui/core";

import { ContextPanel } from "@/components/context-panel";
import { ExternalActionApprovals } from "@/components/external-action-approvals";
import { MarkdownMessage } from "@/components/markdown-message";
import { conversationApi, systemApi } from "@/lib/api";
import { collectApprovalToolCallPlacements } from "@/lib/approval-tool-calls";
import type {
  ConversationMessage,
  ConversationRequirement,
  ConversationRole,
  HealthPayload,
  PatentConversation,
} from "@/lib/types";

const DEFAULT_REQUIREMENTS: ConversationRequirement = {
  patent_type: "发明专利",
  document_type: "技术交底书",
};

const PATENT_TYPES = ["发明专利", "实用新型专利", "外观设计专利"];
const DOCUMENT_TYPES = [
  "技术交底书",
  "权利要求书",
  "说明书",
  "说明书摘要",
  "摘要附图说明",
  "完整专利材料",
  "专利通俗解读",
  "审查意见答复草稿",
];

type HealthState = "checking" | "ready" | "configuration_required" | "offline";
type AgentMessage = {
  id?: string;
  role?: string;
  content?: unknown;
  toolCalls?: ToolCall[];
  toolCallId?: string;
};

function extractText(content: unknown): string {
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    return content
      .map((part) => {
        if (typeof part === "string") return part;
        if (part && typeof part === "object" && "text" in part) return String(part.text ?? "");
        return "";
      })
      .join("");
  }
  if (content && typeof content === "object" && "text" in content) {
    return String((content as { text?: unknown }).text ?? "");
  }
  return "";
}

function normalizeRole(role: string | undefined): ConversationRole {
  const allowed: ConversationRole[] = ["user", "assistant", "system", "developer", "tool", "reasoning"];
  return allowed.includes(role as ConversationRole) ? (role as ConversationRole) : "assistant";
}

function visibleMessages(messages: readonly AgentMessage[]): ConversationMessage[] {
  return messages
    .filter((message) => message.role === "user" || message.role === "assistant")
    .map((message) => ({
      id: message.id ?? crypto.randomUUID(),
      role: normalizeRole(message.role),
      content: extractText(message.content),
    }))
    .filter((message) => message.content.trim());
}

function latestAssistantText(messages: readonly AgentMessage[]): string {
  const latest = [...messages]
    .reverse()
    .find((message) => message.role === "assistant" && extractText(message.content).trim());
  return latest ? extractText(latest.content) : "";
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export function PatentWorkspace() {
  const { copilotkit } = useCopilotKit();
  const renderToolCall = useRenderToolCall();
  const [conversations, setConversations] = useState<PatentConversation[]>([]);
  const [currentId, setCurrentId] = useState<string | null>(null);
  const { agent, isReady } = useAgent({
    agentId: `patent_writer_${currentId ?? "bootstrap"}`,
    runtimeAgentId: "patent_writer",
    threadId: currentId ?? "patent-bootstrap",
    updates: [UseAgentUpdate.OnMessagesChanged, UseAgentUpdate.OnRunStatusChanged],
    throttleMs: 45,
  });
  type AgentMessageList = Parameters<typeof agent.setMessages>[0];

  const [prompt, setPrompt] = useState("");
  const [health, setHealth] = useState<HealthState>("checking");
  const [healthPayload, setHealthPayload] = useState<HealthPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyLabel, setBusyLabel] = useState<string | null>(null);
  const [gitOpen, setGitOpen] = useState(false);
  const [gitUrl, setGitUrl] = useState("");
  const [gitBranch, setGitBranch] = useState("");
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [contextOpen, setContextOpen] = useState(false);
  const fileInput = useRef<HTMLInputElement | null>(null);
  const threadRef = useRef<HTMLDivElement | null>(null);
  const runningRef = useRef(false);

  const currentConversation = useMemo(
    () => conversations.find((conversation) => conversation.id === currentId) ?? null,
    [conversations, currentId]
  );

  const agentMessages = agent.messages as AgentMessage[];
  const streamingDraft = latestAssistantText(agentMessages);
  const toolMessages = new Map(
    agentMessages
      .filter((message) => message.role === "tool" && message.toolCallId)
      .map((message) => [message.toolCallId as string, message as unknown as ToolMessage])
  );
  const approvalToolCallsByMessageIndex = new Map<number, ToolCall[]>();
  for (const { messageIndex, toolCall } of collectApprovalToolCallPlacements(agentMessages)) {
    const toolCalls = approvalToolCallsByMessageIndex.get(messageIndex) ?? [];
    toolCalls.push(toolCall);
    approvalToolCallsByMessageIndex.set(messageIndex, toolCalls);
  }
  const messageTimeline = agentMessages
    .map((message, messageIndex) => ({
      message,
      messageIndex,
      content: extractText(message.content),
      toolCalls: approvalToolCallsByMessageIndex.get(messageIndex) ?? [],
    }))
    .filter(
      ({ message, content, toolCalls }) =>
        (message.role === "user" || message.role === "assistant") &&
        (content.trim() || toolCalls.length)
    );

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      try {
        const [healthResponse, existing] = await Promise.all([systemApi.health(), conversationApi.list()]);
        if (!active) return;
        setHealthPayload(healthResponse);
        setHealth(healthResponse.credentials_configured ? "ready" : "configuration_required");
        if (existing.length) {
          setConversations(existing);
          setCurrentId(existing[0].id);
        } else {
          const created = await conversationApi.create({
            name: "新专利项目",
            requirements: DEFAULT_REQUIREMENTS,
          });
          if (!active) return;
          setConversations([created]);
          setCurrentId(created.id);
        }
      } catch (reason) {
        if (!active) return;
        setHealth("offline");
        setError(reason instanceof Error ? reason.message : "工作台初始化失败");
      } finally {
        if (active) setLoading(false);
      }
    }
    void bootstrap();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const conversation = conversations.find((item) => item.id === currentId);
    if (!conversation) return;
    agent.setMessages(conversation.messages as AgentMessageList);
    // The AG-UI agent clone changes with threadId; conversation mutations must not reset a live stream.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agent, currentId]);

  useEffect(() => {
    const node = threadRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [agent.messages, agent.isRunning]);

  useEffect(() => {
    runningRef.current = agent.isRunning;
  }, [agent.isRunning]);

  useEffect(() => {
    return () => {
      if (runningRef.current) agent.abortRun();
    };
  }, [agent]);

  function replaceConversation(conversation: PatentConversation) {
    setConversations((items) =>
      items
        .map((item) => (item.id === conversation.id ? conversation : item))
        .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at))
    );
  }

  async function createConversation() {
    setBusyLabel("创建项目");
    try {
      const created = await conversationApi.create({
        name: "新专利项目",
        requirements: DEFAULT_REQUIREMENTS,
      });
      setConversations((items) => [created, ...items]);
      setCurrentId(created.id);
      setPrompt("");
      setSidebarOpen(false);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "创建失败");
    } finally {
      setBusyLabel(null);
    }
  }

  async function renameConversation(conversation: PatentConversation) {
    const name = window.prompt("项目名称", conversation.name)?.trim();
    if (!name || name === conversation.name) return;
    try {
      replaceConversation(await conversationApi.update(conversation.id, { name }));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "重命名失败");
    }
  }

  async function deleteConversation(conversation: PatentConversation) {
    if (!window.confirm(`删除“${conversation.name}”？原文件、向量、会话和成果都将一并删除。`)) return;
    setBusyLabel("删除项目");
    try {
      await conversationApi.remove(conversation.id);
      const remaining = conversations.filter((item) => item.id !== conversation.id);
      if (remaining.length) {
        setConversations(remaining);
        if (currentId === conversation.id) setCurrentId(remaining[0].id);
      } else {
        const created = await conversationApi.create({
          name: "新专利项目",
          requirements: DEFAULT_REQUIREMENTS,
        });
        setConversations([created]);
        setCurrentId(created.id);
      }
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "删除失败");
    } finally {
      setBusyLabel(null);
    }
  }

  async function updateRequirement<K extends keyof ConversationRequirement>(
    key: K,
    value: ConversationRequirement[K]
  ) {
    if (!currentConversation || !value.trim()) return;
    const requirements = { ...currentConversation.requirements, [key]: value.trim() };
    replaceConversation({ ...currentConversation, requirements });
    try {
      replaceConversation(await conversationApi.update(currentConversation.id, { requirements }));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "要求保存失败");
    }
  }

  async function uploadFiles(files: File[]) {
    if (!currentConversation || !files.length) return;
    setBusyLabel(`解析 ${files.length} 个资料`);
    setError(null);
    try {
      replaceConversation(await conversationApi.upload(currentConversation.id, files));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "资料上传失败");
    } finally {
      setBusyLabel(null);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    void uploadFiles(Array.from(event.target.files ?? []));
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    void uploadFiles(Array.from(event.dataTransfer.files));
  }

  async function removeAttachment(attachmentId: string, name: string) {
    if (!currentConversation || !window.confirm(`移除资料“${name}”并重建当前项目知识库？`)) return;
    setBusyLabel("重建知识库");
    try {
      replaceConversation(await conversationApi.removeAttachment(currentConversation.id, attachmentId));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "资料删除失败");
    } finally {
      setBusyLabel(null);
    }
  }

  async function addGit(event: FormEvent) {
    event.preventDefault();
    if (!currentConversation || !gitUrl.trim()) return;
    setBusyLabel("克隆并索引仓库");
    setError(null);
    try {
      replaceConversation(
        await conversationApi.cloneGit(currentConversation.id, gitUrl.trim(), gitBranch.trim())
      );
      setGitOpen(false);
      setGitUrl("");
      setGitBranch("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Git 仓库接入失败");
    } finally {
      setBusyLabel(null);
    }
  }

  async function submitPrompt() {
    if (!currentConversation || !prompt.trim() || agent.isRunning) return;
    if (!isReady) {
      setError("AG-UI 智能体仍在连接，请稍后重试。");
      return;
    }
    const question = prompt.trim();
    const message: ConversationMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content: question,
    };
    const baseMessages = visibleMessages(agent.messages as AgentMessage[]);
    const pendingMessages = [...baseMessages, message];
    const nextName =
      currentConversation.name === "新专利项目"
        ? question.replace(/[#*`]/g, "").slice(0, 28)
        : currentConversation.name;
    setPrompt("");
    setError(null);
    replaceConversation({ ...currentConversation, name: nextName, messages: pendingMessages });
    agent.addMessage({ id: message.id, role: "user", content: message.content });
    try {
      await conversationApi.update(currentConversation.id, { name: nextName, messages: pendingMessages });
      await copilotkit.runAgent({ agent });
      const completedMessages = visibleMessages(agent.messages as AgentMessage[]);
      const latestDraft = latestAssistantText(agent.messages as AgentMessage[]);
      await conversationApi.update(currentConversation.id, {
        name: nextName,
        messages: completedMessages,
        latest_draft: latestDraft,
      });
      replaceConversation(await conversationApi.get(currentConversation.id));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "智能体生成失败");
    }
  }

  function composerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      void submitPrompt();
    }
  }

  async function exportProject() {
    if (!currentConversation) return;
    setBusyLabel("打包成果");
    try {
      const draft = streamingDraft || currentConversation.latest_draft;
      if (draft) await conversationApi.update(currentConversation.id, { latest_draft: draft });
      const { blob, filename } = await conversationApi.exportZip(currentConversation.id);
      downloadBlob(blob, filename);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "导出失败");
    } finally {
      setBusyLabel(null);
    }
  }

  if (loading) {
    return (
      <main className="loading-screen">
        <div className="brand-mark"><Sparkles size={18} /></div>
        <LoaderCircle className="spin" size={18} />
        <span>正在建立专利工作台</span>
      </main>
    );
  }

  const healthLabel =
    health === "ready"
      ? "服务就绪"
      : health === "configuration_required"
        ? "等待模型密钥"
        : health === "offline"
          ? "后端未连接"
          : "正在检查";

  return (
    <main
      className={`workspace-shell${sidebarOpen ? " sidebar-visible" : ""}${contextOpen ? " context-visible" : ""}`}
      onDragEnter={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragOver={(event) => event.preventDefault()}
      onDrop={onDrop}
    >
      <ExternalActionApprovals />
      <aside className="project-sidebar">
        <div className="brand-block">
          <div className="brand-mark"><Sparkles size={17} /></div>
          <div><strong>知擎</strong><span>Patent Intelligence</span></div>
          <button className="mobile-close" onClick={() => setSidebarOpen(false)} aria-label="关闭项目栏"><X /></button>
        </div>
        <button className="new-project" onClick={() => void createConversation()} disabled={Boolean(busyLabel)}>
          <Plus size={16} /> 新建专利项目
        </button>
        <div className="sidebar-label">专利项目</div>
        <nav className="project-list" aria-label="专利项目列表">
          {conversations.map((conversation) => (
            <div
              className={`project-item${conversation.id === currentId ? " project-item--active" : ""}`}
              key={conversation.id}
            >
              <button
                className="project-main"
                onClick={() => {
                  if (!agent.isRunning) {
                    setCurrentId(conversation.id);
                    setSidebarOpen(false);
                  }
                }}
                disabled={agent.isRunning}
              >
                <MessageSquareText size={15} />
                <span><strong>{conversation.name}</strong><small>{conversation.requirements.document_type}</small></span>
              </button>
              <div className="project-actions">
                <button onClick={() => void renameConversation(conversation)} aria-label="重命名"><Pencil /></button>
                <button onClick={() => void deleteConversation(conversation)} aria-label="删除"><Trash2 /></button>
              </div>
            </div>
          ))}
        </nav>
        <div className="sidebar-footer">
          <Link href="/settings"><Settings2 size={15} /> 模型与连接</Link>
          <div className={`health-row health-row--${health}`}>
            <span className="status-dot" />
            <div><strong>{healthLabel}</strong><small>{healthPayload?.model ?? "deepseek-v4-flash"}</small></div>
          </div>
        </div>
      </aside>

      <section className="chat-panel">
        <header className="chat-header">
          <button className="mobile-menu" onClick={() => setSidebarOpen(true)} aria-label="打开项目列表"><Menu /></button>
          <div className="chat-title">
            <span className="eyebrow">CURRENT WORKSPACE</span>
            <h1>{currentConversation?.name ?? "专利项目"}</h1>
          </div>
          <div className="header-actions">
            <button className="secondary-action" onClick={() => setGitOpen((open) => !open)}>
              <GitBranch size={15} /> <span>Git 仓库</span>
            </button>
            <button className="primary-action" onClick={() => void exportProject()} disabled={Boolean(busyLabel)}>
              <Download size={15} /> <span>下载成果</span>
            </button>
            <button className="mobile-menu" onClick={() => setContextOpen(true)} aria-label="打开专利信息"><PanelRight /></button>
          </div>
        </header>

        <div className="requirement-bar">
          <label>
            <span>专利类型</span>
            <select
              aria-label="专利类型"
              value={currentConversation?.requirements.patent_type ?? ""}
              onChange={(event) => void updateRequirement("patent_type", event.target.value)}
              disabled={!currentConversation}
            >
              {currentConversation && !PATENT_TYPES.includes(currentConversation.requirements.patent_type) && (
                <option value={currentConversation.requirements.patent_type}>
                  {currentConversation.requirements.patent_type}（历史自定义）
                </option>
              )}
              {PATENT_TYPES.map((value) => <option value={value} key={value}>{value}</option>)}
            </select>
          </label>
          <span className="bar-divider" />
          <label>
            <span>成果类型</span>
            <select
              aria-label="成果类型"
              value={currentConversation?.requirements.document_type ?? ""}
              onChange={(event) => void updateRequirement("document_type", event.target.value)}
              disabled={!currentConversation}
            >
              {currentConversation && !DOCUMENT_TYPES.includes(currentConversation.requirements.document_type) && (
                <option value={currentConversation.requirements.document_type}>
                  {currentConversation.requirements.document_type}（历史自定义）
                </option>
              )}
              {DOCUMENT_TYPES.map((value) => <option value={value} key={value}>{value}</option>)}
            </select>
          </label>
          <span className="requirement-note">每个项目单选；Agent 以 Skill 规则为准</span>
        </div>

        {gitOpen && (
          <form className="git-form" onSubmit={addGit}>
            <GitBranch size={16} />
            <input type="url" value={gitUrl} onChange={(event) => setGitUrl(event.target.value)} placeholder="https://github.com/org/repository.git" required />
            <input value={gitBranch} onChange={(event) => setGitBranch(event.target.value)} placeholder="分支（可选）" />
            <button type="submit" disabled={Boolean(busyLabel)}>接入并索引</button>
            <button type="button" className="icon-plain" onClick={() => setGitOpen(false)} aria-label="关闭"><X /></button>
          </form>
        )}

        {currentConversation?.attachments.length ? (
          <div className="attachment-strip">
            {currentConversation.attachments.map((attachment) => (
              <div className="attachment-chip" key={attachment.id} title={attachment.path}>
                {attachment.kind === "repository" ? <GitBranch /> : attachment.kind === "archive" ? <FileArchive /> : <FileText />}
                <span><strong>{attachment.name}</strong><small>{formatSize(attachment.size)} · {attachment.indexed_chunks} 片段</small></span>
                <button onClick={() => void removeAttachment(attachment.id, attachment.name)} aria-label="移除资料"><X /></button>
              </div>
            ))}
          </div>
        ) : null}

        <div className="message-thread" ref={threadRef}>
          {!messageTimeline.length ? (
            <div className="empty-state">
              <div className="empty-orbit"><Bot size={27} /><span /></div>
              <span className="eyebrow">PATENT DISCOVERY</span>
              <h2>把技术资料交给我，<br />从实现中发现可保护的方案。</h2>
              <p>上传文档、代码 ZIP 或 Git 仓库。我会先读材料，再提炼标题、技术问题、核心方案与创新点。</p>
              <div className="starter-actions">
                <button onClick={() => fileInput.current?.click()}><UploadCloud /> 上传技术资料</button>
                <button onClick={() => setGitOpen(true)}><GitBranch /> 接入代码仓库</button>
              </div>
              <div className="workflow-line">
                <span>资料理解</span><ChevronRight /><span>发明点挖掘</span><ChevronRight /><span>缺口确认</span><ChevronRight /><span>文稿生成</span>
              </div>
            </div>
          ) : (
            <div className="messages-inner">
              {messageTimeline.map(({ message, messageIndex, content, toolCalls }) => (
                <article
                  className={`message message--${message.role}`}
                  key={`${message.id ?? message.role ?? "message"}-${messageIndex}`}
                >
                  <div className="message-avatar">{message.role === "user" ? "你" : <Sparkles size={15} />}</div>
                  <div className="message-content">
                    <div className="message-label">{message.role === "user" ? "你" : "知擎 · 专利智能体"}</div>
                    {content ? (
                      message.role === "assistant"
                        ? <MarkdownMessage>{content}</MarkdownMessage>
                        : <p>{content}</p>
                    ) : null}
                    {toolCalls.map((toolCall) => (
                      <div className="approval-tool-call" key={toolCall.id}>
                        {renderToolCall({
                          toolCall,
                          toolMessage: toolMessages.get(toolCall.id),
                        })}
                      </div>
                    ))}
                  </div>
                </article>
              ))}
              {agent.isRunning && (
                <div className="thinking-row"><span /><span /><span /> 正在调用 Patent Skill 分析</div>
              )}
            </div>
          )}
        </div>

        {error && (
          <div className="error-banner" role="alert"><span>{error}</span><button onClick={() => setError(null)}><X /></button></div>
        )}
        <div className="composer-area">
          {busyLabel && <div className="busy-label"><LoaderCircle className="spin" /> {busyLabel}</div>}
          <div className="composer">
            <button className="attach-button" onClick={() => fileInput.current?.click()} disabled={Boolean(busyLabel)} aria-label="上传资料"><Paperclip /></button>
            <input
              ref={fileInput}
              type="file"
              multiple
              hidden
              onChange={onFileChange}
              accept=".pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.txt,.md,.zip,.png,.jpg,.jpeg,.py,.js,.ts,.tsx,.java,.go,.rs,.c,.cpp,.h,.yaml,.yml,.json,.toml"
            />
            <textarea
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              onKeyDown={composerKeyDown}
              placeholder="描述撰写目标，或要求分析资料、补充技术点、修改已有文稿…"
              rows={1}
            />
            {agent.isRunning ? (
              <button className="send-button send-button--stop" onClick={() => agent.abortRun()} aria-label="停止生成"><Square /></button>
            ) : (
              <button className="send-button" onClick={() => void submitPrompt()} disabled={!prompt.trim() || Boolean(busyLabel)} aria-label="发送"><Send /></button>
            )}
          </div>
          <div className="composer-hint"><span>Ctrl / ⌘ + Enter 发送</span><span>技术事实以资料为准 · AI 输出请复核</span></div>
        </div>
      </section>

      <div className="context-mobile-head">
        <button onClick={() => setContextOpen(false)}><ChevronLeft /> 返回</button>
      </div>
      <ContextPanel conversation={currentConversation} />

      {(sidebarOpen || contextOpen) && <button className="mobile-scrim" onClick={() => { setSidebarOpen(false); setContextOpen(false); }} aria-label="关闭面板" />}
      {dragging && (
        <div className="drop-overlay" onDragLeave={() => setDragging(false)}>
          <Archive size={30} /><strong>释放以加入当前专利项目</strong><span>文件会被解析并写入该项目独立知识库</span>
        </div>
      )}
    </main>
  );
}
