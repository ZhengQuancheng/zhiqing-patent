import {
  CheckCircle2,
  CircleHelp,
  Download,
  FileCheck2,
  Lightbulb,
  Network,
  Sparkles,
} from "lucide-react";

import { conversationApi } from "@/lib/api";
import type { PatentConversation } from "@/lib/types";

function ContextList({ items, empty = "尚未提取" }: { items: string[]; empty?: string }) {
  if (!items.length) return <p className="context-empty">{empty}</p>;
  return (
    <ul className="context-list">
      {items.slice(0, 8).map((item, index) => (
        <li key={`${item}-${index}`}>{item}</li>
      ))}
    </ul>
  );
}

export function ContextPanel({ conversation }: { conversation: PatentConversation | null }) {
  if (!conversation) return <aside className="context-panel" />;
  const context = conversation.patent_context;
  return (
    <aside className="context-panel">
      <div className="context-head">
        <div>
          <span className="eyebrow">PATENT CONTEXT</span>
          <h2>当前专利信息</h2>
        </div>
        <span className="stage-badge">{context.stage}</span>
      </div>

      <section className="context-section">
        <h3><Sparkles size={14} /> 标题候选</h3>
        <ContextList items={context.title_candidates} empty="上传资料后自动生成" />
      </section>
      <section className="context-section">
        <h3><Network size={14} /> 技术领域</h3>
        <p className={context.technical_field === "待确认" ? "context-empty" : "context-text"}>
          {context.technical_field}
        </p>
      </section>
      <section className="context-section">
        <h3><Lightbulb size={14} /> 核心方案与创新点</h3>
        <ContextList items={[...context.core_solution, ...context.innovations]} />
      </section>
      <section className="context-section">
        <h3><CheckCircle2 size={14} /> 已确认事实</h3>
        <ContextList items={context.confirmed_facts} />
      </section>
      <section className="context-section context-section--pending">
        <h3><CircleHelp size={14} /> 待补充信息</h3>
        <ContextList items={context.pending_questions} empty="当前没有关键缺口" />
      </section>
      <section className="context-section">
        <h3><FileCheck2 size={14} /> 已生成成果</h3>
        {conversation.generated_documents.length ? (
          <div className="document-list">
            {conversation.generated_documents.slice().reverse().map((document) => (
              <div className="document-item" key={document.id}>
                <div>
                  <strong>{document.title}</strong>
                  <span>{document.document_type}</span>
                </div>
                <div className="document-links">
                  <a href={conversationApi.documentUrl(conversation.id, document.id, "md")}>MD</a>
                  {document.docx_path && (
                    <a href={conversationApi.documentUrl(conversation.id, document.id, "docx")}>DOCX</a>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="context-empty">完成撰写后会在这里保存版本</p>
        )}
      </section>
      <div className="context-footnote">
        <Download size={13} /> 导出的 ZIP 只包含当前项目成果
      </div>
    </aside>
  );
}
