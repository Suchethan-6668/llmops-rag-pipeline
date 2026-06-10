import type { Document } from "../api/types";
import { MAX_UPLOAD_MB } from "./constants";

export const ALLOWED_UPLOAD_EXTENSIONS = [".pdf", ".txt", ".md"] as const;
export { MAX_UPLOAD_MB };

export type DocSortKey = "newest" | "oldest" | "name-asc" | "name-desc" | "chunks-desc";

export function fileExtension(filename: string): string {
  const i = filename.lastIndexOf(".");
  return i >= 0 ? filename.slice(i).toLowerCase() : "";
}

export function fileTypeLabel(filename: string): string {
  const ext = fileExtension(filename);
  if (ext === ".pdf") return "PDF";
  if (ext === ".txt") return "TXT";
  if (ext === ".md") return "MD";
  return ext.replace(".", "").toUpperCase() || "FILE";
}

export function fileTypeIconClass(filename: string): string {
  const ext = fileExtension(filename);
  if (ext === ".pdf") return "doc-card__icon doc-card__icon--pdf";
  if (ext === ".txt") return "doc-card__icon doc-card__icon--txt";
  if (ext === ".md") return "doc-card__icon doc-card__icon--md";
  return "doc-card__icon doc-card__icon--file";
}

export function filterDocuments(documents: Document[], query: string): Document[] {
  const q = query.trim().toLowerCase();
  if (!q) return documents;
  return documents.filter((d) => d.filename.toLowerCase().includes(q));
}

export function sortDocuments(documents: Document[], sortKey: DocSortKey): Document[] {
  const copy = [...documents];
  switch (sortKey) {
    case "oldest":
      return copy.sort(
        (a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime(),
      );
    case "name-asc":
      return copy.sort((a, b) => a.filename.localeCompare(b.filename));
    case "name-desc":
      return copy.sort((a, b) => b.filename.localeCompare(a.filename));
    case "chunks-desc":
      return copy.sort((a, b) => b.chunk_count - a.chunk_count);
    case "newest":
    default:
      return copy.sort(
        (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
      );
  }
}

export function formatDocDate(iso: string): { label: string; title: string } {
  try {
    const date = new Date(iso);
    const title = date.toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    });
    const now = new Date();
    const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const startOfDate = new Date(date.getFullYear(), date.getMonth(), date.getDate());
    const dayDiff = Math.round(
      (startOfToday.getTime() - startOfDate.getTime()) / (24 * 60 * 60 * 1000),
    );
    if (dayDiff === 0) return { label: "Today", title };
    if (dayDiff === 1) return { label: "Yesterday", title };
    if (dayDiff > 1 && dayDiff < 7) return { label: `${dayDiff} days ago`, title };
    return {
      label: date.toLocaleDateString(undefined, {
        month: "short",
        day: "numeric",
        year: "numeric",
      }),
      title,
    };
  } catch {
    return { label: iso, title: iso };
  }
}

export function validateUploadFile(file: File): string | null {
  const ext = fileExtension(file.name);
  if (!ALLOWED_UPLOAD_EXTENSIONS.includes(ext as (typeof ALLOWED_UPLOAD_EXTENSIONS)[number])) {
    return `Unsupported type. Use ${ALLOWED_UPLOAD_EXTENSIONS.join(", ")}.`;
  }
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
    return `File exceeds ${MAX_UPLOAD_MB} MB limit.`;
  }
  return null;
}
