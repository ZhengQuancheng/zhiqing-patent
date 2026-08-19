import type {
  ConnectionTestResult,
  ModelSettings,
  ModelSettingsUpdate,
  PatentConversation,
} from "@/lib/types";

const API = "/backend-api";

async function parseJson<T>(responseOrPromise: Response | Promise<Response>): Promise<T> {
  const response = await responseOrPromise;
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: "请求失败" }));
    throw new Error(typeof body.detail === "string" ? body.detail : "请求失败");
  }
  return response.json() as Promise<T>;
}

function filenameFromDisposition(header: string | null, fallback: string) {
  const match = header && /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (!match?.[1]) return fallback;
  try {
    return decodeURIComponent(match[1]);
  } catch {
    return match[1];
  }
}

export const systemApi = {
  health: () => parseJson<import("@/lib/types").HealthPayload>(fetch(`${API}/health`, { cache: "no-store" })),
};

export const modelApi = {
  getSettings: () => parseJson<ModelSettings>(fetch(`${API}/settings`, { cache: "no-store" })),
  saveSettings: (payload: ModelSettingsUpdate) =>
    parseJson<ModelSettings>(
      fetch(`${API}/settings`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      })
    ),
  testConnection: (component: ConnectionTestResult["component"]) =>
    parseJson<ConnectionTestResult>(
      fetch(`${API}/settings/test/${component}`, { method: "POST" })
    ),
};

export const conversationApi = {
  list: () => parseJson<PatentConversation[]>(fetch(`${API}/conversations`, { cache: "no-store" })),
  get: (id: string) => parseJson<PatentConversation>(fetch(`${API}/conversations/${id}`, { cache: "no-store" })),
  create: (payload: { name?: string; requirements?: PatentConversation["requirements"] }) =>
    parseJson<PatentConversation>(
      fetch(`${API}/conversations`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      })
    ),
  update: (
    id: string,
    payload: Partial<Pick<PatentConversation, "name" | "requirements" | "messages" | "latest_draft">>
  ) =>
    parseJson<PatentConversation>(
      fetch(`${API}/conversations/${id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      })
    ),
  remove: async (id: string) => {
    const response = await fetch(`${API}/conversations/${id}`, { method: "DELETE" });
    if (!response.ok) await parseJson(response);
  },
  upload: (id: string, files: File[]) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    return parseJson<PatentConversation>(
      fetch(`${API}/conversations/${id}/attachments`, { method: "POST", body: form })
    );
  },
  removeAttachment: (id: string, attachmentId: string) =>
    parseJson<PatentConversation>(
      fetch(`${API}/conversations/${id}/attachments/${attachmentId}`, { method: "DELETE" })
    ),
  cloneGit: (id: string, url: string, branch?: string) =>
    parseJson<PatentConversation>(
      fetch(`${API}/conversations/${id}/git`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, branch: branch || null }),
      })
    ),
  async exportZip(id: string) {
    const response = await fetch(`${API}/conversations/${id}/export`, { cache: "no-store" });
    if (!response.ok) await parseJson(response);
    return {
      blob: await response.blob(),
      filename: filenameFromDisposition(response.headers.get("Content-Disposition"), "patent.zip"),
    };
  },
  documentUrl: (id: string, documentId: string, format: "md" | "docx") =>
    `${API}/conversations/${id}/documents/${documentId}?format=${format}`,
};
