"use client";

import { Check, DownloadCloud, LoaderCircle, ShieldAlert, Terminal, X } from "lucide-react";
import { useState } from "react";
import { useHumanInTheLoop } from "@copilotkit/react-core/v2";
import { z } from "zod";

import { getToolCallDisplay } from "@/lib/approval-tool-calls";

type ApprovalStatus = "inProgress" | "executing" | "complete";

type ApprovalCardProps = {
  kind: "skill" | "bash";
  title: string;
  description: string;
  status: ApprovalStatus;
  result?: string;
  details: Array<{ label: string; value: string }>;
  command?: string;
  output?: string;
  outputLabel?: string;
  onRespond?: (accepted: boolean) => Promise<void>;
};

function completedDecision(result?: string): "accepted" | "rejected" | "unknown" {
  if (!result) return "unknown";
  try {
    const value = JSON.parse(result) as { accepted?: boolean };
    if (value.accepted === true) return "accepted";
    if (value.accepted === false) return "rejected";
  } catch {
    if (result.includes('"accepted":true')) return "accepted";
    if (result.includes('"accepted":false')) return "rejected";
  }
  return "unknown";
}

function ApprovalCard({
  kind,
  title,
  description,
  status,
  result,
  details,
  command,
  output,
  outputLabel = "工具输出",
  onRespond,
}: ApprovalCardProps) {
  const [decision, setDecision] = useState<"accepted" | "rejected" | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const finalDecision =
    decision ?? (status === "complete" ? (output ? "accepted" : completedDecision(result)) : null);

  async function decide(accepted: boolean) {
    if (!onRespond || submitting) return;
    setSubmitting(true);
    setDecision(accepted ? "accepted" : "rejected");
    try {
      await onRespond(accepted);
    } catch {
      setDecision(null);
      setSubmitting(false);
    }
  }

  return (
    <section
      className={`approval-card approval-card--${kind}`}
      aria-live="polite"
      aria-label={title}
    >
      <div className="approval-card__head">
        <span className="approval-card__icon">
          {kind === "skill" ? <DownloadCloud /> : <Terminal />}
        </span>
        <div>
          <strong>{title}</strong>
          <p>{description}</p>
        </div>
      </div>

      <dl className="approval-card__details">
        {details.map((detail) => (
          <div key={detail.label}>
            <dt>{detail.label}</dt>
            <dd>{detail.value || "（未指定）"}</dd>
          </div>
        ))}
      </dl>

      {command ? (
        <div className="approval-card__code-section">
          <span>命令</span>
          <pre className="approval-card__command"><code>{command}</code></pre>
        </div>
      ) : null}

      {output ? (
        <div className="approval-card__code-section approval-card__code-section--output">
          <span>{outputLabel}</span>
          <pre className="approval-card__command approval-card__output"><code>{output}</code></pre>
        </div>
      ) : null}

      <div className="approval-card__warning">
        <ShieldAlert />
        <span>
          {kind === "skill"
            ? "外部 Skill 属于不可信内容，只加载到当前项目；其建议的命令不会随本次批准自动执行。"
            : "命令在当前项目目录运行且密钥类环境变量会被剥离，但它仍可能访问网络或修改命令中指定的其他路径。"}
        </span>
      </div>

      {status === "inProgress" ? (
        <div className="approval-card__status"><LoaderCircle className="spin" /> 正在接收完整参数…</div>
      ) : status === "executing" && !decision ? (
        <div className="approval-card__actions">
          <button type="button" className="approval-reject" onClick={() => void decide(false)} disabled={submitting}>
            <X /> 拒绝
          </button>
          <button type="button" className="approval-accept" onClick={() => void decide(true)} disabled={submitting}>
            {submitting ? <LoaderCircle className="spin" /> : <Check />}
            {kind === "skill" ? "批准下载并加载" : "批准执行命令"}
          </button>
        </div>
      ) : (
        <div className={`approval-card__status approval-card__status--${finalDecision ?? "unknown"}`}>
          {finalDecision === "accepted" ? <Check /> : finalDecision === "rejected" ? <X /> : <LoaderCircle className="spin" />}
          {finalDecision === "accepted"
            ? output
              ? kind === "skill" ? "加载完成" : "执行完成"
              : "已批准，正在交给后端执行"
            : finalDecision === "rejected"
              ? "已拒绝，不会执行"
              : "决定已提交"}
        </div>
      )}
    </section>
  );
}

const downloadSkillParameters = z.object({
  source_url: z.string(),
  skill_name: z.string().optional(),
  branch: z.string().optional(),
  skill_subdirectory: z.string().optional(),
});

const bashParameters = z.object({
  command: z.string(),
  timeout_seconds: z.number().int().min(1).max(300).optional(),
});

export function ExternalActionApprovals() {
  useHumanInTheLoop({
    name: "download_external_skill",
    description: "由用户批准后，将公开 HTTPS Git Skill 加载到当前专利项目。",
    parameters: downloadSkillParameters,
    render: ({ args, status, result, respond }) => {
      const display = getToolCallDisplay(status, undefined, result);
      return (
        <ApprovalCard
          kind="skill"
          title="请求加载外部 Skill"
          description="请核对来源与加载范围，再决定是否允许下载。"
          status={status}
          result={result}
          output={display.output}
          outputLabel="加载结果"
          details={[
            { label: "仓库", value: args.source_url ?? "" },
            { label: "项目内名称", value: args.skill_name ?? "由仓库目录推导" },
            { label: "分支 / 标签", value: args.branch ?? "默认分支" },
            { label: "Skill 子目录", value: args.skill_subdirectory ?? "仓库根目录" },
            { label: "加载范围", value: "仅当前专利项目，不安装到全局" },
          ]}
          onRespond={respond ? async (accepted) => {
            await respond({
              accepted,
              ...(accepted ? {} : { note: "用户拒绝下载外部 Skill" }),
            });
          } : undefined}
        />
      );
    },
  });

  useHumanInTheLoop({
    name: "run_workspace_bash",
    description: "由用户逐字审核并批准后，在当前专利项目目录执行 Bash 命令。",
    parameters: bashParameters,
    render: ({ args, status, result, respond }) => {
      const display = getToolCallDisplay(status, args.command, result);
      return (
        <ApprovalCard
          kind="bash"
          title="请求执行 Bash 命令"
          description="只有下方显示的完整命令会被提交执行。"
          status={status}
          result={result}
          details={[
            { label: "工作目录", value: "当前专利项目工作区" },
            { label: "超时", value: `${args.timeout_seconds ?? 180} 秒` },
            { label: "环境", value: "剥离 KEY / TOKEN / SECRET / PASSWORD 等凭据变量" },
          ]}
          command={display.command}
          output={display.output}
          outputLabel="命令输出"
          onRespond={respond ? async (accepted) => {
            await respond({
              accepted,
              ...(accepted ? {} : { note: "用户拒绝执行 Bash 命令" }),
            });
          } : undefined}
        />
      );
    },
  });

  return null;
}
