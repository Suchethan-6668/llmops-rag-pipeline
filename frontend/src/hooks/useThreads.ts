import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type { DocumentsListResponse, Message, Thread } from "../api/types";
import {
  ALL_DOCUMENTS_SCOPE,
  scopeDocumentIds,
  scopeFromDocument,
  scopeTitle,
  type ThreadScope,
} from "../lib/threadScope";
import { useApp } from "../context/AppContext";
import { THREAD_TITLE_MAX } from "../lib/constants";
import {
  bumpThreadUpdatedAt,
  pickLatestThreadId,
  removeThreadFromCache,
} from "../lib/queryCache";
import { storage } from "../lib/storage";
import { useBackendHealth } from "./useBackendHealth";

function sortThreads(threads: Thread[], pinnedIds: string[]): Thread[] {
  const pinSet = new Set(pinnedIds);
  return [...threads].sort((a, b) => {
    const aPin = pinSet.has(a.id) ? 0 : 1;
    const bPin = pinSet.has(b.id) ? 0 : 1;
    if (aPin !== bPin) return aPin - bPin;
    return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime();
  });
}

function deriveTitleFromMessage(content: string): string {
  const line = content.trim().split("\n")[0] ?? "New chat";
  return line.length > THREAD_TITLE_MAX ? `${line.slice(0, THREAD_TITLE_MAX - 1)}…` : line;
}

function threadTitleForScope(scope: ThreadScope): string {
  if (scope.mode === "all") return "New chat";
  return scopeTitle(scope);
}

function findReusablePendingThread(
  queryClient: ReturnType<typeof useQueryClient>,
): Thread | null {
  const list = queryClient.getQueryData<Thread[]>(["threads"]) ?? [];
  for (const thread of list) {
    if (thread.title !== "New chat") continue;
    if (storage.isThreadScopeReady(thread.id)) continue;
    const messages = queryClient.getQueryData<Message[]>(["messages", thread.id]);
    if (messages && messages.length > 0) continue;
    return thread;
  }
  return null;
}

function resolvePendingThreadId(
  queryClient: ReturnType<typeof useQueryClient>,
  threadIds: Set<string>,
  activeThreadId: string | null,
): string | null {
  const stored = storage.getActiveThreadId();
  if (stored && threadIds.has(stored) && !storage.isThreadScopeReady(stored)) {
    return stored;
  }
  if (
    activeThreadId &&
    threadIds.has(activeThreadId) &&
    !storage.isThreadScopeReady(activeThreadId)
  ) {
    return activeThreadId;
  }

  const reusable = findReusablePendingThread(queryClient);
  return reusable?.id ?? null;
}

const DATA_STALE_MS = 30_000;

export function useThreads() {
  const { backendUp } = useBackendHealth();
  const queryClient = useQueryClient();
  const {
    pinnedThreadIds,
    showToast,
    togglePinThread,
    removePinnedThreadId,
    setPinnedThreadIds,
    clearPinnedThreadIds,
  } = useApp();
  const [activeThreadId, setActiveThreadId] = useState<string | null>(() =>
    storage.getActiveThreadId(),
  );
  const [scopeVersion, setScopeVersion] = useState(0);
  const [creatingPendingChat, setCreatingPendingChat] = useState(false);
  const pendingCreateRef = useRef<Promise<Thread> | null>(null);

  const setActive = useCallback((id: string | null) => {
    storage.setActiveThreadId(id);
    setActiveThreadId(id);
  }, []);

  const bumpScope = useCallback(() => setScopeVersion((v) => v + 1), []);

  const threadsQuery = useQuery({
    queryKey: ["threads"],
    queryFn: api.listThreads,
    staleTime: DATA_STALE_MS,
    retry: 2,
  });

  const documentsQuery = useQuery({
    queryKey: ["documents"],
    queryFn: api.listDocuments,
    staleTime: DATA_STALE_MS,
    retry: 2,
  });

  const indexedDocCount = documentsQuery.data?.count ?? 0;
  const documentsLoading = documentsQuery.isPending;
  const threadsLoading = threadsQuery.isPending;

  const threads = useMemo(
    () => sortThreads(threadsQuery.data ?? [], pinnedThreadIds),
    [threadsQuery.data, pinnedThreadIds],
  );

  const activeScope = useMemo(() => {
    if (!activeThreadId) return null;
    void scopeVersion;
    return storage.getThreadScope(activeThreadId) ?? ALL_DOCUMENTS_SCOPE;
  }, [activeThreadId, scopeVersion]);

  const activeScopeReady = useMemo(() => {
    if (!activeThreadId) return false;
    void scopeVersion;
    return storage.isThreadScopeReady(activeThreadId);
  }, [activeThreadId, scopeVersion]);

  const updateThreadMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      api.updateThread(id, title),
    onMutate: async ({ id, title }) => {
      await queryClient.cancelQueries({ queryKey: ["threads"] });
      const prev = queryClient.getQueryData<Thread[]>(["threads"]);
      queryClient.setQueryData<Thread[]>(["threads"], (old) => {
        if (!old) return old;
        return old.map((t) => (t.id === id ? { ...t, title } : t));
      });
      return { prev };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.prev) queryClient.setQueryData(["threads"], ctx.prev);
      showToast("Could not rename chat");
    },
  });

  const deleteThreadMutation = useMutation({
    mutationFn: (id: string) => api.deleteThread(id),
    onMutate: async (id) => {
      await queryClient.cancelQueries({ queryKey: ["threads"] });
      const prev = queryClient.getQueryData<Thread[]>(["threads"]);
      const prevActive = storage.getActiveThreadId();
      const prevScope = storage.getThreadScope(id);
      const prevScopeReady = storage.isThreadScopeReady(id);
      const wasPinned = storage.getPinnedThreadIds().includes(id);

      const remaining = removeThreadFromCache(queryClient, id);
      storage.removeThreadScopeData(id);
      removePinnedThreadId(id);

      if (prevActive === id) {
        setActive(pickLatestThreadId(remaining));
        bumpScope();
      }

      return { prev, prevActive, prevScope, prevScopeReady, wasPinned };
    },
    onError: (_err, id, ctx) => {
      if (ctx?.prev) queryClient.setQueryData(["threads"], ctx.prev);
      if (ctx?.prevScope) {
        storage.setThreadScope(id, ctx.prevScope);
        storage.setThreadScopeReady(id, ctx.prevScopeReady);
      }
      if (ctx) setActive(ctx.prevActive);
      if (ctx?.wasPinned) togglePinThread(id);
      showToast("Could not delete chat");
    },
  });

  const sendMessageMutation = useMutation({
    mutationFn: ({
      threadId,
      content,
      documentIds,
    }: {
      threadId: string;
      content: string;
      documentIds: string[] | null;
    }) => api.sendMessage(threadId, content, documentIds),
    onMutate: async ({ threadId, content }) => {
      await queryClient.cancelQueries({ queryKey: ["messages", threadId] });
      const prev = queryClient.getQueryData<Message[]>(["messages", threadId]) ?? [];
      const optimistic: Message = {
        id: `temp-${Date.now()}`,
        role: "user",
        content,
        contexts: null,
        created_at: new Date().toISOString(),
      };
      queryClient.setQueryData<Message[]>(["messages", threadId], [...prev, optimistic]);
      return { prev };
    },
    onError: (_err, { threadId }, ctx) => {
      if (ctx?.prev) queryClient.setQueryData(["messages", threadId], ctx.prev);
      showToast("Could not send message");
    },
    onSuccess: (data, { threadId, content }) => {
      const prev = queryClient.getQueryData<Message[]>(["messages", threadId]) ?? [];
      const withoutTemp = prev.filter((m) => !m.id.startsWith("temp-"));
      queryClient.setQueryData<Message[]>(["messages", threadId], [
        ...withoutTemp,
        data.user_message,
        data.assistant_message,
      ]);
      bumpThreadUpdatedAt(queryClient, threadId, data.assistant_message.created_at);

      const thread = queryClient.getQueryData<Thread[]>(["threads"])?.find((t) => t.id === threadId);
      if (thread?.title === "New chat") {
        updateThreadMutation.mutate({
          id: threadId,
          title: deriveTitleFromMessage(content),
        });
      }
    },
  });

  const threadIds = useMemo(
    () => new Set((threadsQuery.data ?? []).map((t) => t.id)),
    [threadsQuery.data],
  );

  const findExistingChatForDocument = useCallback(
    (documentId: string): string | null => {
      const existingId = storage.findThreadIdForDocument(documentId);
      if (!existingId || !threadIds.has(existingId)) return null;
      return existingId;
    },
    [threadIds],
  );

  useEffect(() => {
    if (!threadsQuery.isSuccess) return;
    const list = threadsQuery.data ?? [];
    const validIds = new Set(list.map((t) => t.id));

    for (const threadId of Object.keys(storage.getThreadScopes())) {
      if (!validIds.has(threadId)) storage.removeThreadScopeData(threadId);
    }

    const pins = storage.getPinnedThreadIds().filter((id) => validIds.has(id));
    if (pins.length !== storage.getPinnedThreadIds().length) {
      setPinnedThreadIds(pins);
    }

    if (list.length === 0) {
      if (activeThreadId !== null) setActive(null);
      return;
    }

    const stored = storage.getActiveThreadId();
    if (stored && validIds.has(stored) && stored !== activeThreadId) {
      setActive(stored);
      bumpScope();
      return;
    }

    const activeValid = !!activeThreadId && validIds.has(activeThreadId);
    if (activeValid) return;

    const storedValid = !!stored && validIds.has(stored);
    const nextActive = storedValid ? stored : pickLatestThreadId(list);
    if (nextActive !== activeThreadId) {
      setActive(nextActive);
      bumpScope();
    }
  }, [
    threadsQuery.isSuccess,
    threadsQuery.data,
    activeThreadId,
    setActive,
    bumpScope,
    setPinnedThreadIds,
  ]);

  const messagesQuery = useQuery({
    queryKey: ["messages", activeThreadId],
    queryFn: () => api.listMessages(activeThreadId!),
    enabled: !!activeThreadId,
    staleTime: DATA_STALE_MS,
    retry: 2,
  });

  const selectThread = useCallback((id: string) => setActive(id), [setActive]);

  const applyScopeToThread = useCallback(
    async (threadId: string, scope: ThreadScope): Promise<void> => {
      storage.setThreadScope(threadId, scope);
      storage.setThreadScopeReady(threadId, true);
      const title = scopeTitle(scope);
      queryClient.setQueryData<Thread[]>(["threads"], (old) => {
        if (!old) return old;
        return old.map((t) => (t.id === threadId ? { ...t, title } : t));
      });
      try {
        await api.updateThread(threadId, title);
      } catch {
        showToast("Could not save chat title");
      }
      setActive(threadId);
      bumpScope();
    },
    [queryClient, setActive, bumpScope, showToast],
  );

  const startChatWithScope = useCallback(
    async (scope: ThreadScope) => {
      const thread = await api.createThread(threadTitleForScope(scope));
      queryClient.setQueryData<Thread[]>(["threads"], (old) => [thread, ...(old ?? [])]);
      queryClient.setQueryData<Message[]>(["messages", thread.id], []);
      await applyScopeToThread(thread.id, scope);
      return thread;
    },
    [queryClient, applyScopeToThread],
  );

  const createPendingChat = useCallback(async () => {
    if (pendingCreateRef.current) {
      return pendingCreateRef.current;
    }

    const run = async (): Promise<Thread> => {
      const reusable = findReusablePendingThread(queryClient);
      if (reusable) {
        storage.removeThreadScope(reusable.id);
        storage.setThreadScopeReady(reusable.id, false);
        setActive(reusable.id);
        bumpScope();
        return reusable;
      }

      const thread = await api.createThread("New chat");
      storage.setThreadScopeReady(thread.id, false);
      queryClient.setQueryData<Thread[]>(["threads"], (old) => [thread, ...(old ?? [])]);
      queryClient.setQueryData<Message[]>(["messages", thread.id], []);
      setActive(thread.id);
      bumpScope();
      return thread;
    };

    setCreatingPendingChat(true);
    const promise = run();
    pendingCreateRef.current = promise;
    try {
      return await promise;
    } finally {
      if (pendingCreateRef.current === promise) {
        pendingCreateRef.current = null;
      }
      setCreatingPendingChat(false);
    }
  }, [queryClient, setActive, bumpScope]);

  const confirmThreadScope = useCallback(
    async (scope: ThreadScope): Promise<void> => {
      const threadId =
        resolvePendingThreadId(queryClient, threadIds, activeThreadId) ??
        storage.getActiveThreadId() ??
        activeThreadId;
      if (!threadId || !threadIds.has(threadId)) {
        await startChatWithScope(scope);
        return;
      }
      await applyScopeToThread(threadId, scope);
    },
    [
      activeThreadId,
      threadIds,
      queryClient,
      startChatWithScope,
      applyScopeToThread,
    ],
  );

  /** Open or create a chat scoped to a single document. */
  const openChatForDocument = useCallback(
    async (
      documentId: string,
      filename: string,
      options?: { preferPendingThread?: boolean },
    ) => {
      const scope = scopeFromDocument(documentId, filename);

      if (options?.preferPendingThread) {
        const pendingId = resolvePendingThreadId(queryClient, threadIds, activeThreadId);
        if (pendingId) {
          await applyScopeToThread(pendingId, scope);
          return;
        }
      }

      const existingId = findExistingChatForDocument(documentId);
      if (existingId) {
        await applyScopeToThread(existingId, scope);
        return;
      }

      await startChatWithScope(scope);
    },
    [
      activeThreadId,
      threadIds,
      queryClient,
      findExistingChatForDocument,
      applyScopeToThread,
      startChatWithScope,
      setActive,
      bumpScope,
    ],
  );

  const resetThreadScope = useCallback(() => {
    if (!activeThreadId) return;
    storage.setThreadScopeReady(activeThreadId, false);
    bumpScope();
  }, [activeThreadId, bumpScope]);

  const onDocumentDeleted = useCallback(
    (documentId: string) => {
      storage.pruneScopesForDocument(documentId);
      const activeId = storage.getActiveThreadId();
      if (!activeId) return;
      const scope = storage.getThreadScope(activeId);
      if (scope?.mode === "documents" && scope.documents.some((d) => d.id === documentId)) {
        storage.setThreadScopeReady(activeId, false);
        bumpScope();
      }
    },
    [bumpScope],
  );

  const clearAllChats = useCallback(async () => {
    const list = await api.listThreads();
    await Promise.all(list.map((t) => api.deleteThread(t.id)));
    storage.clearThreadScopes();
    clearPinnedThreadIds();
    queryClient.setQueryData<Thread[]>(["threads"], []);
    queryClient.removeQueries({ queryKey: ["messages"] });
    setActive(null);
    bumpScope();
    showToast("All chats cleared");
  }, [queryClient, setActive, bumpScope, showToast, clearPinnedThreadIds]);

  const clearAllDocuments = useCallback(async () => {
    const list = await api.listDocuments();
    const docs = list.documents;
    if (docs.length === 0) return;

    await Promise.all(docs.map((doc) => api.deleteDocument(doc.id)));
    for (const doc of docs) {
      storage.pruneScopesForDocument(doc.id);
    }

    const activeId = storage.getActiveThreadId();
    if (activeId) {
      storage.setThreadScopeReady(activeId, false);
    }

    queryClient.setQueryData<DocumentsListResponse>(["documents"], {
      count: 0,
      total_chunks: 0,
      documents: [],
    });
    bumpScope();
    showToast("All documents cleared");
  }, [queryClient, bumpScope, showToast]);

  const messages = messagesQuery.data ?? [];
  const activeThread = useMemo(
    () => (threadsQuery.data ?? []).find((t) => t.id === activeThreadId) ?? null,
    [threadsQuery.data, activeThreadId],
  );
  const likelyHasMessages =
    !!activeThread && activeThread.title !== "New chat";
  const messagesBlocking =
    !!activeThreadId && messagesQuery.isPending && likelyHasMessages;
  const chatBootLoading = threadsLoading || messagesBlocking;

  const canSend =
    backendUp &&
    !!activeThreadId &&
    activeScopeReady &&
    indexedDocCount > 0 &&
    !sendMessageMutation.isPending;

  return {
    backendUp,
    threads,
    threadsLoading,
    activeThreadId,
    activeScope,
    activeScopeReady,
    indexedDocCount,
    documentsLoading,
    messages,
    chatBootLoading,
    selectThread,
    openChatForDocument,
    createPendingChat,
    creatingPendingChat,
    confirmThreadScope,
    resetThreadScope,
    onDocumentDeleted,
    clearAllChats,
    clearAllDocuments,
    renameThread: (id: string, title: string) => updateThreadMutation.mutate({ id, title }),
    deleteThread: (id: string) => deleteThreadMutation.mutate(id),
    sendMessage: (content: string) => {
      if (!activeThreadId || indexedDocCount === 0) return;
      const scope = storage.getThreadScope(activeThreadId);
      sendMessageMutation.mutate({
        threadId: activeThreadId,
        content,
        documentIds: scopeDocumentIds(scope),
      });
    },
    sending: sendMessageMutation.isPending,
    canSend,
  };
}
