export type ScopedDocument = { id: string; name: string };

export type ThreadScope =
  | { mode: "all" }
  | { mode: "documents"; documents: ScopedDocument[] };

export const ALL_DOCUMENTS_SCOPE: ThreadScope = { mode: "all" };

export function scopeFromDocument(documentId: string, documentName: string): ThreadScope {
  return { mode: "documents", documents: [{ id: documentId, name: documentName }] };
}

export function scopeFromDocuments(documents: ScopedDocument[]): ThreadScope {
  if (documents.length === 0) return ALL_DOCUMENTS_SCOPE;
  return { mode: "documents", documents };
}

type RawScope = {
  mode?: string;
  documents?: unknown;
  documentId?: string;
  documentName?: string;
};

export function normalizeScope(raw: unknown): ThreadScope {
  if (!raw || typeof raw !== "object") return ALL_DOCUMENTS_SCOPE;

  const scope = raw as RawScope;
  if (scope.mode === "all") return ALL_DOCUMENTS_SCOPE;

  if (scope.mode === "documents" && Array.isArray(scope.documents)) {
    const documents = scope.documents
      .filter(
        (d): d is ScopedDocument =>
          !!d &&
          typeof d === "object" &&
          typeof (d as ScopedDocument).id === "string" &&
          typeof (d as ScopedDocument).name === "string",
      )
      .map((d) => ({ id: d.id, name: d.name }));
    return scopeFromDocuments(documents);
  }

  if (
    scope.mode === "document" &&
    typeof scope.documentId === "string" &&
    typeof scope.documentName === "string"
  ) {
    return scopeFromDocument(scope.documentId, scope.documentName);
  }

  return ALL_DOCUMENTS_SCOPE;
}

/** Document IDs to send to the API, or null to search all indexed docs. */
export function scopeDocumentIds(scope: ThreadScope | null | undefined): string[] | null {
  if (!scope || scope.mode === "all") return null;
  return scope.documents.map((d) => d.id);
}

export function scopeIncludesDocument(
  scope: ThreadScope | null | undefined,
  documentId: string,
): boolean {
  if (!scope || scope.mode === "all") return false;
  return scope.documents.some((d) => d.id === documentId);
}

export function scopeTitle(scope: ThreadScope): string {
  if (scope.mode === "all") return "All documents";
  const names = scope.documents.map((d) => d.name);
  if (names.length === 0) return "New chat";
  if (names.length === 1) return names[0];
  if (names.length === 2) return `${names[0]} + ${names[1]}`;
  return `${names[0]} + ${names.length - 1} more`;
}

/** Human-readable scope label for chat prompts (filename(s) or null = all docs). */
export function scopePromptTarget(scope: ThreadScope | null | undefined): string | null {
  if (!scope || scope.mode === "all") return null;
  const names = scope.documents.map((d) => d.name);
  if (names.length === 0) return null;
  if (names.length === 1) return names[0];
  if (names.length === 2) return `${names[0]} and ${names[1]}`;
  return `${names[0]} + ${names.length - 1} more`;
}

export function scopeChatSubtitle(scope: ThreadScope | null): string {
  const target = scopePromptTarget(scope);
  if (!target) return "Ask questions about your uploaded documents.";
  return `Ask questions about ${target}.`;
}

export function scopeChatPlaceholder(scope: ThreadScope | null): string {
  const target = scopePromptTarget(scope);
  if (!target) return "Ask about your documents…";
  return `Ask about ${target}…`;
}

export function selectionFromScope(scope: ThreadScope | null | undefined): {
  all: boolean;
  selectedIds: string[];
} {
  const normalized = scope ? normalizeScope(scope) : ALL_DOCUMENTS_SCOPE;
  if (normalized.mode === "all") {
    return { all: true, selectedIds: [] };
  }
  return { all: false, selectedIds: normalized.documents.map((d) => d.id) };
}
