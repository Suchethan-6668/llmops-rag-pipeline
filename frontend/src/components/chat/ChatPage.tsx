import { FormEvent, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { Message } from "../../api/types";
import { scopeChatPlaceholder, scopeChatSubtitle, type ThreadScope } from "../../lib/threadScope";
import { CONTEXT_PREVIEW_MAX, MAIN_CONTENT_MAX, SUGGESTION_PROMPTS } from "../../lib/constants";
import { useDelayedLoading } from "../../hooks/useDelayedLoading";
import { Spinner } from "../common/Spinner";
import { DocumentPathPicker } from "./DocumentPathPicker";
import { DocumentScopeBar } from "./DocumentScopeBar";

interface Props {
  messages: Message[];
  chatBootLoading: boolean;
  backendUp: boolean;
  activeThreadId: string | null;
  activeScope: ThreadScope | null;
  activeScopeReady: boolean;
  indexedDocCount: number;
  documentsLoading: boolean;
  canSend: boolean;
  sending: boolean;
  onSend: (content: string) => void;
  onConfirmScope: (scope: ThreadScope) => void | Promise<void>;
  onChangeDocument: () => void;
}

export function ChatPage({
  messages,
  chatBootLoading,
  backendUp,
  activeThreadId,
  activeScope,
  activeScopeReady,
  indexedDocCount,
  documentsLoading,
  canSend,
  sending,
  onSend,
  onConfirmScope,
  onChangeDocument,
}: Props) {
  const navigate = useNavigate();
  const [input, setInput] = useState("");
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputDisabled = !canSend;

  useEffect(() => {
    const panel = scrollRef.current;
    if (!panel) return;
    panel.scrollTop = panel.scrollHeight;
  }, [messages, sending]);

  const submit = (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || inputDisabled) return;
    onSend(trimmed);
    setInput("");
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    submit(input);
  };

  const hasMessages = messages.length > 0;
  const showChatLoading = useDelayedLoading(chatBootLoading);
  const showDocumentPaths =
    !chatBootLoading &&
    !hasMessages &&
    (!activeThreadId || !activeScopeReady);
  const showSuggestions =
    !!activeThreadId && activeScopeReady && !chatBootLoading && !hasMessages;

  return (
    <div className="chat-page">
      {activeThreadId && activeScopeReady ? (
        <DocumentScopeBar
          indexedCount={indexedDocCount}
          documentsLoading={documentsLoading}
          canChangeDocument={!hasMessages}
          onUploadClick={() => navigate("/documents?from=new-chat")}
          onChangeDocument={onChangeDocument}
        />
      ) : null}

      <div ref={scrollRef} className="chat-page__inner" style={{ maxWidth: MAIN_CONTENT_MAX }}>
        {showChatLoading ? (
          <div className="page-loading">
            <Spinner label="Loading…" />
          </div>
        ) : showDocumentPaths ? (
          <DocumentPathPicker
            backendUp={backendUp}
            initialScope={activeScope}
            onConfirm={onConfirmScope}
          />
        ) : showSuggestions ? (
          <Welcome onSuggestion={submit} disabled={inputDisabled} scope={activeScope} />
        ) : (
          <div className="message-list">
            {messages.map((msg) => (
              <MessageBubble key={msg.id} message={msg} />
            ))}
            {sending ? <TypingIndicator /> : null}
          </div>
        )}
      </div>

      {activeThreadId && activeScopeReady ? (
        <form className="chat-input-bar" onSubmit={onSubmit} style={{ maxWidth: MAIN_CONTENT_MAX }}>
          <input
            type="text"
            className="chat-input"
            placeholder={
              !backendUp
                ? "API offline"
                : indexedDocCount === 0
                  ? "Upload a document to start"
                  : scopeChatPlaceholder(activeScope)
            }
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={inputDisabled}
          />
          <button type="submit" className="btn btn--primary chat-send" disabled={inputDisabled || !input.trim()}>
            Send
          </button>
        </form>
      ) : null}
    </div>
  );
}

function Welcome({
  onSuggestion,
  disabled,
  scope,
}: {
  onSuggestion: (text: string) => void;
  disabled: boolean;
  scope: ThreadScope | null;
}) {
  const subtitle = scopeChatSubtitle(scope);

  return (
    <div className="welcome">
      <h1 className="welcome__title">LLMOps RAG Assistant</h1>
      <p className="welcome__subtitle">{subtitle}</p>
      <div className="suggestions">
        {SUGGESTION_PROMPTS.map((s) => (
          <button
            key={s.label}
            type="button"
            className="suggestion-card"
            disabled={disabled}
            onClick={() => onSuggestion(s.prompt)}
          >
            {s.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function MessageBubble({ message }: { message: Message }) {
  const isUser = message.role === "user";
  const contexts = message.contexts?.filter(Boolean) ?? [];

  return (
    <div className={`message message--${message.role}`}>
      <div className="message__bubble">{message.content}</div>
      {!isUser && contexts.length > 0 ? (
        <details className="sources">
          <summary>Sources · {contexts.length} retrieved</summary>
          <ul>
            {contexts.map((ctx, i) => (
              <li key={i}>
                <pre>{ctx.length > CONTEXT_PREVIEW_MAX ? `${ctx.slice(0, CONTEXT_PREVIEW_MAX)}…` : ctx}</pre>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

function TypingIndicator() {
  return (
    <div className="message message--assistant">
      <div className="typing" aria-label="Assistant is thinking">
        <span />
        <span />
        <span />
      </div>
    </div>
  );
}
