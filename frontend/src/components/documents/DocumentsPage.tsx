import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useRef, useState } from "react";
import { useNavigate, useOutletContext, useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { Document, DocumentsListResponse } from "../../api/types";
import { useDelayedLoading } from "../../hooks/useDelayedLoading";
import type { useThreads } from "../../hooks/useThreads";
import { MAIN_CONTENT_MAX } from "../../lib/constants";
import {
  ALLOWED_UPLOAD_EXTENSIONS,
  type DocSortKey,
  fileTypeIconClass,
  fileTypeLabel,
  filterDocuments,
  formatDocDate,
  MAX_UPLOAD_MB,
  sortDocuments,
  validateUploadFile,
} from "../../lib/documentDisplay";
import { isFilenameAlreadyIndexed } from "../../lib/documentNames";
import { addUploadedDocumentToCache, removeDocumentFromCache } from "../../lib/queryCache";
import { useApp } from "../../context/AppContext";
import { Modal } from "../common/Modal";
import { Spinner } from "../common/Spinner";

type ThreadsContext = ReturnType<typeof useThreads>;

interface Props {
  backendUp: boolean;
}

type UploadPhase = "idle" | "checking" | "indexing";

export function DocumentsPage({ backendUp }: Props) {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const fromNewChat = searchParams.get("from") === "new-chat";
  const queryClient = useQueryClient();
  const { showToast } = useApp();
  const threads = useOutletContext<ThreadsContext>();
  const fileRef = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploadPhase, setUploadPhase] = useState<UploadPhase>("idle");
  const [dragOver, setDragOver] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [sortKey, setSortKey] = useState<DocSortKey>("newest");
  const [deleteTarget, setDeleteTarget] = useState<Document | null>(null);

  const docsQuery = useQuery({
    queryKey: ["documents"],
    queryFn: api.listDocuments,
    staleTime: 30_000,
    retry: 2,
  });

  const uploadMutation = useMutation({
    mutationFn: (file: File) => api.uploadDocument(file),
    onSuccess: async (data) => {
      addUploadedDocumentToCache(queryClient, data);
      setError(null);
      setUploadPhase("idle");
      if (fromNewChat) {
        await threads.openChatForDocument(data.id, data.filename, {
          preferPendingThread: true,
        });
        navigate("/", { replace: true });
      } else {
        showToast(`Indexed ${data.filename}`);
      }
    },
    onError: (err: Error) => {
      setError(err.message);
      setUploadPhase("idle");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteDocument(id),
    onMutate: async (id) => {
      await queryClient.cancelQueries({ queryKey: ["documents"] });
      const prev = queryClient.getQueryData<DocumentsListResponse>(["documents"]);
      removeDocumentFromCache(queryClient, id);
      threads.onDocumentDeleted(id);
      return { prev };
    },
    onError: (err: Error, _id, ctx) => {
      setError(err.message);
      if (ctx?.prev) queryClient.setQueryData(["documents"], ctx.prev);
      showToast("Could not delete document");
    },
    onSuccess: (_data, id) => {
      setError(null);
      const name = deleteTarget?.id === id ? deleteTarget.filename : "Document";
      setDeleteTarget(null);
      showToast(`Deleted ${name}`);
    },
  });

  const processFile = useCallback(
    async (file: File) => {
      if (!backendUp) return;

      const validationError = validateUploadFile(file);
      if (validationError) {
        setError(validationError);
        return;
      }

      setUploadPhase("checking");
      setError(null);
      try {
        const list = await api.listDocuments();
        const indexedNames = list.documents.map((d) => d.filename);
        if (isFilenameAlreadyIndexed(file.name, indexedNames)) {
          setError(
            `"${file.name}" is already indexed. Delete the existing copy or rename the file.`,
          );
          setUploadPhase("idle");
          return;
        }
        setUploadPhase("indexing");
        uploadMutation.mutate(file);
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Could not check existing documents";
        setError(msg);
        showToast(msg);
        setUploadPhase("idle");
      }
    },
    [backendUp, showToast, uploadMutation],
  );

  const onFileInput = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (file) await processFile(file);
  };

  const onDrop = async (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    const file = e.dataTransfer.files?.[0];
    if (file) await processFile(file);
  };

  const openDocChat = async (documentId: string, filename: string) => {
    await threads.openChatForDocument(documentId, filename, {
      preferPendingThread: fromNewChat,
    });
    navigate("/");
  };

  const confirmDelete = () => {
    if (!deleteTarget) return;
    deleteMutation.mutate(deleteTarget.id);
  };

  const allDocs = docsQuery.data?.documents ?? [];
  const visibleDocs = useMemo(
    () => sortDocuments(filterDocuments(allDocs, searchQuery), sortKey),
    [allDocs, searchQuery, sortKey],
  );

  const documentsLoading = docsQuery.isPending;
  const showDocumentsLoading = useDelayedLoading(documentsLoading);
  const uploadBusy = uploadPhase !== "idle";
  const docCount = docsQuery.data?.count ?? 0;
  const totalChunks = docsQuery.data?.total_chunks ?? 0;

  return (
    <div className="documents-page">
      {fromNewChat ? (
        <div className="scope-bar scope-bar--minimal">
          <button type="button" className="scope-bar__back" onClick={() => navigate("/")}>
            ← Back to chat
          </button>
        </div>
      ) : null}

      <div className="documents-page__inner" style={{ maxWidth: MAIN_CONTENT_MAX }}>
        <div className="documents-page__fixed">
          <header className="page-header page-header--compact">
            <h1 className="page-header__title">
              Upload a file to index for RAG
              {docCount > 0 ? (
                <span className="page-header__meta">
                  {" "}
                  · {docCount} file{docCount === 1 ? "" : "s"} · {totalChunks} chunk
                  {totalChunks === 1 ? "" : "s"}
                </span>
              ) : null}
            </h1>
          </header>

          {error ? <div className="inline-error">{error}</div> : null}

          <div
            className={`upload-card upload-dropzone${dragOver ? " upload-dropzone--active" : ""}${uploadBusy ? " upload-dropzone--busy" : ""}`}
            onDragEnter={(e) => {
              e.preventDefault();
              if (backendUp && !uploadBusy) setDragOver(true);
            }}
            onDragOver={(e) => {
              e.preventDefault();
              if (backendUp && !uploadBusy) setDragOver(true);
            }}
            onDragLeave={(e) => {
              e.preventDefault();
              if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragOver(false);
            }}
            onDrop={onDrop}
          >
            <input
              ref={fileRef}
              type="file"
              accept={ALLOWED_UPLOAD_EXTENSIONS.join(",")}
              className="sr-only"
              onChange={onFileInput}
              disabled={!backendUp || uploadBusy}
            />

            {uploadPhase === "checking" ? (
              <Spinner label="Checking for duplicates…" />
            ) : uploadPhase === "indexing" ? (
              <div className="upload-progress">
                <p className="upload-progress__label">Uploading &amp; indexing…</p>
                <div className="upload-progress__bar" aria-hidden="true">
                  <div className="upload-progress__bar-fill" />
                </div>
                <p className="upload-hint">Large PDFs can take a few minutes. Keep this tab open.</p>
              </div>
            ) : (
              <>
                <p className="upload-dropzone__title">
                  {dragOver ? "Drop file to upload" : "Drag & drop a file here"}
                </p>
                <p className="upload-dropzone__sub">or</p>
                <button
                  type="button"
                  className="btn btn--primary"
                  disabled={!backendUp}
                  onClick={() => fileRef.current?.click()}
                >
                  Choose file
                </button>
                <div className="upload-formats">
                  {ALLOWED_UPLOAD_EXTENSIONS.map((ext) => (
                    <span key={ext} className="upload-formats__badge">
                      {ext.slice(1).toUpperCase()}
                    </span>
                  ))}
                  <span className="upload-formats__limit">max {MAX_UPLOAD_MB} MB</span>
                </div>
              </>
            )}
          </div>

          {!showDocumentsLoading && allDocs.length > 0 ? (
            <div className="doc-toolbar">
              <input
                type="text"
                className="doc-toolbar__search"
                placeholder="Search by filename…"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                autoComplete="off"
                spellCheck={false}
                aria-label="Search documents"
              />
              <select
                className="doc-toolbar__sort"
                value={sortKey}
                onChange={(e) => {
                  setSortKey(e.target.value as DocSortKey);
                  e.currentTarget.blur();
                }}
                aria-label="Sort documents"
              >
                <option value="newest">Newest first</option>
                <option value="oldest">Oldest first</option>
                <option value="name-asc">Name A–Z</option>
                <option value="name-desc">Name Z–A</option>
                <option value="chunks-desc">Most chunks</option>
              </select>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                disabled={docsQuery.isFetching}
                onClick={() => docsQuery.refetch()}
              >
                {docsQuery.isFetching ? "Refreshing…" : "Refresh"}
              </button>
            </div>
          ) : null}
        </div>

        <div className="documents-page__scroll">
          {showDocumentsLoading ? (
            <div className="page-loading">
              <Spinner label="Loading documents…" />
            </div>
          ) : allDocs.length === 0 && !documentsLoading ? (
            <div className="empty-state">
              <p>No documents yet</p>
              <p className="muted">
                Upload a resume, paper, or notes file above to build your knowledge base.
              </p>
            </div>
          ) : visibleDocs.length === 0 ? (
            <p className="muted doc-toolbar__empty">No documents match your search.</p>
          ) : (
            <ul className="doc-list doc-list--scroll">
              {visibleDocs.map((doc) => {
                const date = formatDocDate(doc.created_at);
                return (
                  <li key={doc.id} className="doc-card">
                    <div className={fileTypeIconClass(doc.filename)} aria-hidden="true">
                      {fileTypeLabel(doc.filename)}
                    </div>
                    <div className="doc-card__meta">
                      <div className="doc-card__name" title={doc.filename}>
                        {doc.filename}
                      </div>
                      <div className="doc-card__sub" title={date.title}>
                        {doc.chunk_count} chunk{doc.chunk_count === 1 ? "" : "s"} · {date.label}
                      </div>
                    </div>
                    <div className="doc-card__actions">
                      <button
                        type="button"
                        className="btn btn--ghost btn--sm"
                        disabled={!backendUp}
                        onClick={() => openDocChat(doc.id, doc.filename)}
                      >
                        Chat with document
                      </button>
                      <button
                        type="button"
                        className="btn btn--ghost btn--sm btn--danger"
                        disabled={deleteMutation.isPending}
                        onClick={() => setDeleteTarget(doc)}
                      >
                        Delete
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>

      <Modal
        open={deleteTarget !== null}
        title="Delete document?"
        onClose={() => setDeleteTarget(null)}
      >
        <p className="modal__text">
          Remove <strong>{deleteTarget?.filename}</strong> from your library? Indexed chunks and
          the uploaded file will be deleted. This cannot be undone.
        </p>
        <div className="modal__actions">
          <button type="button" className="btn btn--ghost" onClick={() => setDeleteTarget(null)}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn--ghost btn--danger"
            disabled={deleteMutation.isPending}
            onClick={confirmDelete}
          >
            {deleteMutation.isPending ? "Deleting…" : "Delete"}
          </button>
        </div>
      </Modal>
    </div>
  );
}
