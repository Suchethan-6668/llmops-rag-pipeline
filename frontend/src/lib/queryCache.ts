import type { QueryClient } from "@tanstack/react-query";
import type { Document, DocumentsListResponse, Thread, UploadResponse } from "../api/types";

export function removeThreadFromCache(queryClient: QueryClient, threadId: string): Thread[] {
  const next =
    queryClient.getQueryData<Thread[]>(["threads"])?.filter((t) => t.id !== threadId) ?? [];
  queryClient.setQueryData<Thread[]>(["threads"], next);
  queryClient.removeQueries({ queryKey: ["messages", threadId] });
  return next;
}

export function removeDocumentFromCache(
  queryClient: QueryClient,
  documentId: string,
): DocumentsListResponse | undefined {
  const prev = queryClient.getQueryData<DocumentsListResponse>(["documents"]);
  if (!prev) return undefined;
  const documents = prev.documents.filter((d) => d.id !== documentId);
  const next: DocumentsListResponse = {
    count: documents.length,
    total_chunks: documents.reduce((sum, d) => sum + d.chunk_count, 0),
    documents,
  };
  queryClient.setQueryData<DocumentsListResponse>(["documents"], next);
  return next;
}

export function pickLatestThreadId(threads: Thread[]): string | null {
  if (threads.length === 0) return null;
  const latest = [...threads].sort(
    (a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
  )[0];
  return latest?.id ?? null;
}

export function bumpThreadUpdatedAt(
  queryClient: QueryClient,
  threadId: string,
  at = new Date().toISOString(),
): void {
  queryClient.setQueryData<Thread[]>(["threads"], (old) => {
    if (!old) return old;
    return old.map((t) => (t.id === threadId ? { ...t, updated_at: at } : t));
  });
}

export function addUploadedDocumentToCache(
  queryClient: QueryClient,
  upload: UploadResponse,
): void {
  const doc: Document = {
    id: upload.id,
    filename: upload.filename,
    chunk_count: upload.chunks_added,
    created_at: new Date().toISOString(),
  };
  queryClient.setQueryData<DocumentsListResponse>(["documents"], (old) => {
    if (!old) {
      return {
        count: 1,
        total_chunks: upload.chunks_added,
        documents: [doc],
      };
    }
    if (old.documents.some((d) => d.id === doc.id)) return old;
    return {
      count: old.count + 1,
      total_chunks: old.total_chunks + upload.chunks_added,
      documents: [doc, ...old.documents],
    };
  });
}
