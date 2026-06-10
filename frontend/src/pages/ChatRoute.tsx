import { useOutletContext } from "react-router-dom";
import { ChatPage } from "../components/chat/ChatPage";
import type { useThreads } from "../hooks/useThreads";

type ThreadsContext = ReturnType<typeof useThreads>;

export function ChatRoute() {
  const threads = useOutletContext<ThreadsContext>();

  return (
    <ChatPage
      messages={threads.messages}
      chatBootLoading={threads.chatBootLoading}
      backendUp={threads.backendUp}
      activeThreadId={threads.activeThreadId}
      activeScope={threads.activeScope}
      activeScopeReady={threads.activeScopeReady}
      indexedDocCount={threads.indexedDocCount}
      documentsLoading={threads.documentsLoading}
      canSend={threads.canSend}
      sending={threads.sending}
      onSend={threads.sendMessage}
      onConfirmScope={threads.confirmThreadScope}
      onChangeDocument={threads.resetThreadScope}
    />
  );
}
