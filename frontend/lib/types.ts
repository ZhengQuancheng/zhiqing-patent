export type ConversationRole = "user" | "assistant" | "system" | "developer" | "tool" | "reasoning";

export type ConversationRequirement = {
  patent_type: string;
  document_type: string;
};

export type PatentContext = {
  stage: string;
  title_candidates: string[];
  technical_field: string;
  background: string[];
  technical_problems: string[];
  core_solution: string[];
  technical_flow: string[];
  system_components: string[];
  innovations: string[];
  differences: string[];
  beneficial_effects: string[];
  independent_claim_features: string[];
  dependent_claim_features: string[];
  drawing_requirements: string[];
  embodiments: string[];
  confirmed_facts: string[];
  inferences: string[];
  pending_questions: string[];
  updated_at: string | null;
};

export type AttachmentRecord = {
  id: string;
  name: string;
  content_type: string;
  size: number;
  kind: string;
  path: string;
  source_url?: string | null;
  branch?: string | null;
  extracted_text: string;
  indexed_chunks: number;
  created_at: string;
};

export type ConversationMessage = {
  id: string;
  role: ConversationRole;
  content: string;
};

export type GeneratedDocument = {
  id: string;
  title: string;
  document_type: string;
  markdown_path: string;
  docx_path?: string | null;
  created_at: string;
};

export type PatentConversation = {
  id: string;
  name: string;
  requirements: ConversationRequirement;
  patent_context: PatentContext;
  attachments: AttachmentRecord[];
  messages: ConversationMessage[];
  generated_documents: GeneratedDocument[];
  latest_draft: string;
  created_at: string;
  updated_at: string;
};

export type HealthPayload = {
  status: string;
  model: string;
  credentials_configured: boolean;
  knowledge: {
    vector_db: string;
    embedding_model: string;
    reranker_model: string;
    embedding_credentials: boolean;
    reranker_credentials: boolean;
  };
  skills: string[];
};

export type ModelSettings = {
  model_base_url: string;
  model_id: string;
  embedding_base_url: string;
  embedding_model_id: string;
  embedding_dimensions: number;
  embedding_send_dimensions: boolean;
  reranker_base_url: string;
  reranker_model_id: string;
  retrieval_candidates: number;
  reranker_top_n: number;
  chunk_size: number;
  credentials: { model: boolean; embedding: boolean; reranker: boolean };
  attachment_count: number;
  embedding_locked: boolean;
  vector_db: string;
};

export type ModelSettingsUpdate = {
  model_base_url: string;
  model_id: string;
  model_api_key: string | null;
  embedding_base_url: string;
  embedding_api_key: string | null;
  embedding_model_id: string;
  embedding_dimensions: number;
  embedding_send_dimensions: boolean;
  reranker_base_url: string;
  reranker_api_key: string | null;
  reranker_model_id: string;
  retrieval_candidates: number;
  reranker_top_n: number;
  chunk_size: number;
};

export type ConnectionTestResult = {
  component: "main_model" | "embedding" | "reranker";
  ok: boolean;
  message: string;
  latency_ms: number;
};
