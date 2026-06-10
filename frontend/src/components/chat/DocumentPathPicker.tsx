import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import { Spinner } from "../common/Spinner";
import {
  ALL_DOCUMENTS_SCOPE,
  scopeFromDocuments,
  selectionFromScope,
  type ThreadScope,
} from "../../lib/threadScope";
import { DocOption } from "../documents/DocOption";

interface Props {
  backendUp: boolean;
  initialScope?: ThreadScope | null;
  onConfirm: (scope: ThreadScope) => void | Promise<void>;
}

export function DocumentPathPicker({ backendUp, initialScope, onConfirm }: Props) {
  const navigate = useNavigate();
  const initial = selectionFromScope(initialScope);
  const [allSelected, setAllSelected] = useState(initial.all);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set(initial.selectedIds));
  const [confirming, setConfirming] = useState(false);

  const docsQuery = useQuery({
    queryKey: ["documents"],
    queryFn: api.listDocuments,
    staleTime: 30_000,
    retry: 2,
  });

  const documents = docsQuery.data?.documents ?? [];
  const hasDocs = documents.length > 0;
  const selectedCount = allSelected ? documents.length : selectedIds.size;
  const canConfirm = hasDocs && (allSelected || selectedIds.size > 0);

  const selectAll = () => {
    setAllSelected(true);
    setSelectedIds(new Set());
  };

  const toggleDocument = (documentId: string) => {
    setAllSelected(false);
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(documentId)) next.delete(documentId);
      else next.add(documentId);
      return next;
    });
  };

  const handleConfirm = async () => {
    if (!backendUp || confirming || !canConfirm) return;

    let scope: ThreadScope = ALL_DOCUMENTS_SCOPE;
    if (!allSelected) {
      const docs = documents
        .filter((d) => selectedIds.has(d.id))
        .map((d) => ({ id: d.id, name: d.filename }));
      scope = scopeFromDocuments(docs);
    }

    setConfirming(true);
    try {
      await onConfirm(scope);
    } finally {
      setConfirming(false);
    }
  };

  return (
    <div className="doc-path-picker">
      <p className="doc-path-picker__lead">
        {initialScope
          ? "Pick one or more indexed files, or upload a new one."
          : "Choose one or more indexed files, or upload a new one."}
      </p>

      <div className="doc-path-picker__grid">
        <section className="doc-path-picker__panel doc-path-picker__panel--docs">
          <h2 className="doc-path-picker__heading">Choose from indexed documents</h2>
          <div className="doc-path-picker__panel-body">
            {docsQuery.isPending ? (
              <Spinner label="Loading documents…" />
            ) : !hasDocs ? (
              <p className="muted">No indexed documents yet. Use upload below first.</p>
            ) : (
              <ul className="new-chat-doc-picker">
                <DocOption
                  name="All indexed documents"
                  meta={`${documents.length} file${documents.length === 1 ? "" : "s"}`}
                  selected={allSelected}
                  onSelect={selectAll}
                />
                {documents.map((doc) => (
                  <DocOption
                    key={doc.id}
                    name={doc.filename}
                    meta={`${doc.chunk_count} chunks`}
                    selected={!allSelected && selectedIds.has(doc.id)}
                    onSelect={() => toggleDocument(doc.id)}
                  />
                ))}
              </ul>
            )}
          </div>
          {hasDocs ? (
            <p className="doc-path-picker__selection-hint muted">
              {allSelected
                ? `All ${documents.length} document${documents.length === 1 ? "" : "s"} selected`
                : selectedIds.size === 0
                  ? "Select at least one document"
                  : `${selectedCount} document${selectedCount === 1 ? "" : "s"} selected`}
            </p>
          ) : null}
          <button
            type="button"
            className="btn btn--primary doc-path-picker__panel-action"
            disabled={!backendUp || !canConfirm || confirming || docsQuery.isPending}
            onClick={handleConfirm}
          >
            {confirming ? (
              <span className="doc-path-picker__confirm-inner">
                <Spinner size="sm" />
                Continuing…
              </span>
            ) : (
              "Continue to chat"
            )}
          </button>
        </section>

        <div className="doc-path-picker__divider">or</div>

        <section className="doc-path-picker__panel doc-path-picker__panel--upload">
          <h2 className="doc-path-picker__heading">Upload a new document</h2>
          <div className="doc-path-picker__panel-body">
            <p className="doc-path-picker__hint">
              Upload and index on the Documents page. When ready, you&apos;ll return here to chat.
            </p>
          </div>
          <button
            type="button"
            className="btn btn--primary doc-path-picker__panel-action"
            disabled={!backendUp}
            onClick={() => navigate("/documents?from=new-chat")}
          >
            Go to Documents
          </button>
        </section>
      </div>
    </div>
  );
}
