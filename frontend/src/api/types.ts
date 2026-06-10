export interface Thread {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  contexts: string[] | null;
  created_at: string;
}

export interface MessageCreateResponse {
  user_message: Message;
  assistant_message: Message;
  answer: string;
  contexts: string[];
  source_count: number;
}

export interface Document {
  id: string;
  filename: string;
  chunk_count: number;
  created_at: string;
}

export interface DocumentsListResponse {
  count: number;
  total_chunks: number;
  documents: Document[];
}

export interface HealthResponse {
  status: string;
  backend_url: string;
  phoenix_ui_url: string;
  index: {
    globals_configured?: boolean;
    active_user_indexes?: number;
    llm_model?: string;
    embedding_model?: string;
    chroma_path?: string;
    phoenix?: {
      enabled?: boolean;
      ui_reachable?: boolean;
      ui_url?: string;
      collector_endpoint?: string | null;
      project?: string | null;
    };
    error?: string;
  };
}

export interface UploadResponse {
  status: string;
  id: string;
  filename: string;
  chunks_added: number;
}
