import { getApiAccessToken } from "../lib/apiAuth";
import type {
  DocumentsListResponse,
  HealthResponse,
  Message,
  MessageCreateResponse,
  Thread,
  UploadResponse,
} from "./types";

const API_BASE = (import.meta.env.VITE_BACKEND_URL as string | undefined)?.replace(/\/$/, "") ?? "/api";

const QUERY_TIMEOUT_MS = Number(import.meta.env.VITE_QUERY_TIMEOUT ?? 180_000);
const UPLOAD_TIMEOUT_MS = Number(import.meta.env.VITE_UPLOAD_TIMEOUT ?? 1_800_000);

class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  timeoutMs = 30_000,
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const token = getApiAccessToken();
    const res = await fetch(`${API_BASE}${path}`, {
      ...init,
      signal: controller.signal,
      headers: {
        ...(init.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...init.headers,
      },
    });

    if (!res.ok) {
      let detail = res.statusText;
      try {
        const body = (await res.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch {
        /* ignore */
      }
      throw new ApiError(res.status, detail);
    }

    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  } finally {
    clearTimeout(timer);
  }
}

export const api = {
  health: () => request<HealthResponse>("/health"),

  listThreads: () => request<Thread[]>("/threads"),

  createThread: (title = "New chat") =>
    request<Thread>("/threads", {
      method: "POST",
      body: JSON.stringify({ title }),
    }),

  updateThread: (id: string, title: string) =>
    request<Thread>(`/threads/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),

  deleteThread: (id: string) =>
    request<void>(`/threads/${id}`, { method: "DELETE" }),

  listMessages: (threadId: string) =>
    request<Message[]>(`/threads/${threadId}/messages`),

  sendMessage: (threadId: string, content: string, documentIds?: string[] | null) =>
    request<MessageCreateResponse>(
      `/threads/${threadId}/messages`,
      {
        method: "POST",
        body: JSON.stringify({
          content,
          use_history: true,
          ...(documentIds && documentIds.length > 0
            ? { document_ids: documentIds }
            : {}),
        }),
      },
      QUERY_TIMEOUT_MS,
    ),

  listDocuments: () => request<DocumentsListResponse>("/documents"),

  uploadDocument: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<UploadResponse>(
      "/documents/upload",
      { method: "POST", body: form },
      UPLOAD_TIMEOUT_MS,
    );
  },

  deleteDocument: (id: string) =>
    request<void>(`/documents/${id}`, { method: "DELETE" }),

  deleteAccount: () => request<void>("/account", { method: "DELETE" }),
};
