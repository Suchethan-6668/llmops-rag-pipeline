import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "../../api/client";
import { useApp } from "../../context/AppContext";
import { useAuth } from "../../context/AuthContext";
import { PHOENIX_UI_URL } from "../../lib/constants";
import { storage, type SettingsView } from "../../lib/storage";
import { resolveUserDisplayName, userAvatarInitial } from "../../lib/userProfile";
import { Modal } from "../common/Modal";
import { AccountSettings } from "./AccountSettings";
import { SettingsNavRow } from "./SettingsNavRow";
import { SettingsSection } from "./SettingsSection";
import { ThemePicker } from "./ThemePicker";

const SUB_VIEW_TITLES: Record<Exclude<SettingsView, "main">, string> = {
  account: "Account",
  appearance: "Appearance",
  connections: "Connections",
  advanced: "Advanced",
  data: "Data",
};

type ClearConfirm = "chats" | "documents" | null;

interface Props {
  backendUp: boolean;
  lastSync: Date | null;
  onClearAllChats: () => Promise<unknown>;
  onClearAllDocuments: () => Promise<unknown>;
  onAfterClear: () => void;
}

type StatusTone = "ok" | "warn" | "bad";

function statusTone(status: string): StatusTone {
  if (status === "Connected" || status === "Ready") return "ok";
  if (status.includes("only") || status.includes("UI")) return "warn";
  return "bad";
}

export function SettingsDialog({
  backendUp,
  lastSync,
  onClearAllChats,
  onClearAllDocuments,
  onAfterClear,
}: Props) {
  const { settingsOpen, setSettingsOpen, themeMode, setThemeMode, showToast } = useApp();
  const { authEnabled, user } = useAuth();
  const [view, setView] = useState<SettingsView>(() =>
    storage.getSettingsOpen() ? storage.getSettingsView() : "main",
  );
  const [clearConfirm, setClearConfirm] = useState<ClearConfirm>(null);

  useEffect(() => {
    if (!settingsOpen) {
      setView("main");
      return;
    }
    setView(storage.getSettingsView());
  }, [settingsOpen]);

  useEffect(() => {
    if (authEnabled || view !== "account") return;
    setView("main");
    storage.setSettingsView("main");
  }, [authEnabled, view]);

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    enabled: settingsOpen && backendUp,
  });

  const docsQuery = useQuery({
    queryKey: ["documents"],
    queryFn: api.listDocuments,
    enabled: settingsOpen && backendUp,
  });

  const clearChatsMutation = useMutation({
    mutationFn: onClearAllChats,
    onSuccess: () => {
      setClearConfirm(null);
      setSettingsOpen(false);
      onAfterClear();
    },
    onError: () => {
      showToast("Could not clear all chats");
    },
  });

  const clearDocumentsMutation = useMutation({
    mutationFn: onClearAllDocuments,
    onSuccess: () => {
      setClearConfirm(null);
      docsQuery.refetch();
    },
    onError: () => {
      showToast("Could not clear all documents");
    },
  });

  const index = healthQuery.data?.index;
  const docCount = docsQuery.data?.count ?? 0;
  const chunks = docsQuery.data?.total_chunks ?? 0;

  const geminiStatus = backendUp ? "Connected" : "Disconnected";
  const chromaStatus = backendUp
    ? index?.globals_configured || docCount > 0 || chunks > 0
      ? "Connected"
      : "Ready"
    : "Disconnected";
  const backendStatus = backendUp ? "Connected" : "Disconnected";
  const phoenix = index?.phoenix;
  const phoenixStatus = !backendUp
    ? "Disconnected"
    : phoenix?.enabled && phoenix?.ui_reachable
      ? "Connected"
      : phoenix?.ui_reachable
        ? "UI only (tracing off)"
        : "Disconnected";

  const closeSettings = () => {
    setClearConfirm(null);
    setView("main");
    storage.setSettingsView("main");
    setSettingsOpen(false);
  };

  const goToView = (next: SettingsView) => {
    setClearConfirm(null);
    setView(next);
    storage.setSettingsView(next);
  };

  const profileName = resolveUserDisplayName(user);
  const isMainView = view === "main";
  const clearBusy = clearChatsMutation.isPending || clearDocumentsMutation.isPending;

  return (
    <Modal
      open={settingsOpen}
      title={isMainView ? "Settings" : SUB_VIEW_TITLES[view]}
      onClose={closeSettings}
      hideHeader
      className={`modal--settings${isMainView ? " modal--settings-main" : " modal--settings-scroll"}`}
    >
      {isMainView ? (
        <>
          {authEnabled ? (
            <header className="settings-banner">
              <button
                type="button"
                className="icon-btn settings-banner__close"
                onClick={closeSettings}
                aria-label="Close"
              >
                ×
              </button>
              <span className="settings-banner__avatar" aria-hidden="true">
                {userAvatarInitial(profileName)}
              </span>
              <p className="settings-banner__name" title={profileName}>
                {profileName}
              </p>
              {user?.email ? (
                <p className="settings-banner__email" title={user.email}>
                  {user.email}
                </p>
              ) : null}
            </header>
          ) : (
            <div className="settings-banner settings-banner--compact">
              <button
                type="button"
                className="icon-btn settings-banner__close"
                onClick={closeSettings}
                aria-label="Close"
              >
                ×
              </button>
            </div>
          )}

          <div className="settings-stack">
            {authEnabled ? (
              <SettingsNavRow
                label="Account"
                hint="Name, email, password"
                onClick={() => goToView("account")}
              />
            ) : null}

            <SettingsNavRow
              label="Appearance"
              hint="System, light, or dark"
              onClick={() => goToView("appearance")}
            />

            <SettingsNavRow
              label="Connections"
              hint="Backend, models, and services"
              onClick={() => goToView("connections")}
            />

            <SettingsNavRow
              label="Advanced"
              hint="Models and Phoenix dashboard"
              onClick={() => goToView("advanced")}
            />

            <SettingsNavRow
              label="Data"
              hint="Clear chats and documents"
              onClick={() => goToView("data")}
            />
          </div>
        </>
      ) : (
        <SettingsSubPage
          title={SUB_VIEW_TITLES[view]}
          onBack={() => goToView("main")}
          onClose={closeSettings}
        >
          {view === "account" ? (
            <AccountSettings backendUp={backendUp} onCloseSettings={closeSettings} />
          ) : null}

          {view === "appearance" ? (
            <SettingsSection title="Theme">
              <ThemePicker value={themeMode} onChange={setThemeMode} />
            </SettingsSection>
          ) : null}

          {view === "connections" ? (
            <SettingsSection title="Status">
              <div className="settings-status-grid">
                <StatusBadge label="Backend" status={backendStatus} />
                <StatusBadge label="Gemini" status={geminiStatus} />
                <StatusBadge label="ChromaDB" status={chromaStatus} />
                <StatusBadge label="Phoenix" status={phoenixStatus} />
              </div>
              {lastSync ? (
                <p className="settings-footnote">Last sync · {lastSync.toLocaleTimeString()}</p>
              ) : null}
            </SettingsSection>
          ) : null}

          {view === "advanced" ? (
            <SettingsSection title="Details">
              <dl className="settings-kv">
                <div className="settings-kv__row">
                  <dt>Phoenix UI</dt>
                  <dd>
                    <a href={PHOENIX_UI_URL} target="_blank" rel="noreferrer">
                      Open dashboard
                    </a>
                  </dd>
                </div>
                {index?.llm_model ? (
                  <div className="settings-kv__row">
                    <dt>LLM model</dt>
                    <dd>{index.llm_model}</dd>
                  </div>
                ) : null}
                {index?.embedding_model ? (
                  <div className="settings-kv__row">
                    <dt>Embeddings</dt>
                    <dd>{index.embedding_model}</dd>
                  </div>
                ) : null}
              </dl>
            </SettingsSection>
          ) : null}

          {view === "data" ? (
            <>
              <SettingsSection title="Chats" variant="danger">
                {clearConfirm === "chats" ? (
                  <div className="settings-confirm">
                    <p className="settings-confirm__text">
                      Delete all chats? This cannot be undone.
                    </p>
                    <div className="settings-confirm__actions">
                      <button
                        type="button"
                        className="btn btn--ghost btn--sm"
                        disabled={clearBusy}
                        onClick={() => setClearConfirm(null)}
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        className="btn btn--ghost btn--sm btn--danger"
                        disabled={!backendUp || clearBusy}
                        onClick={() => clearChatsMutation.mutate()}
                      >
                        {clearChatsMutation.isPending ? "Deleting…" : "Delete all"}
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
                    <p className="account-field__hint account-field__hint--danger">
                      Remove every chat thread from this workspace.
                    </p>
                    <button
                      type="button"
                      className="btn btn--ghost btn--sm btn--danger"
                      disabled={!backendUp || clearBusy}
                      onClick={() => setClearConfirm("chats")}
                    >
                      Clear all chats
                    </button>
                  </>
                )}
              </SettingsSection>

              <SettingsSection title="Documents" variant="danger">
                {clearConfirm === "documents" ? (
                  <div className="settings-confirm">
                    <p className="settings-confirm__text">
                      Delete all documents and their indexed chunks? This cannot be undone.
                    </p>
                    <div className="settings-confirm__actions">
                      <button
                        type="button"
                        className="btn btn--ghost btn--sm"
                        disabled={clearBusy}
                        onClick={() => setClearConfirm(null)}
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        className="btn btn--ghost btn--sm btn--danger"
                        disabled={!backendUp || clearBusy || docCount === 0}
                        onClick={() => clearDocumentsMutation.mutate()}
                      >
                        {clearDocumentsMutation.isPending ? "Deleting…" : "Delete all"}
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
                    <p className="account-field__hint account-field__hint--danger">
                      Remove every uploaded file and its search index
                      {docCount > 0 ? ` (${docCount} document${docCount === 1 ? "" : "s"})` : ""}.
                    </p>
                    <button
                      type="button"
                      className="btn btn--ghost btn--sm btn--danger"
                      disabled={!backendUp || clearBusy || docCount === 0}
                      onClick={() => setClearConfirm("documents")}
                    >
                      Clear all documents
                    </button>
                  </>
                )}
              </SettingsSection>
            </>
          ) : null}
        </SettingsSubPage>
      )}
    </Modal>
  );
}

function SettingsSubPage({
  title,
  onBack,
  onClose,
  children,
}: {
  title: string;
  onBack: () => void;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <div className="settings-layout settings-layout--sub">
      <div className="settings-subhead">
        <button type="button" className="settings-subhead__back" onClick={onBack}>
          <span className="settings-subhead__arrow" aria-hidden="true">
            ←
          </span>
          <span>Settings</span>
        </button>
        <h2 className="settings-subhead__title">{title}</h2>
        <button type="button" className="icon-btn settings-subhead__close" onClick={onClose} aria-label="Close">
          ×
        </button>
      </div>
      <div className="settings-stack settings-stack--sub">{children}</div>
    </div>
  );
}

function StatusBadge({ label, status }: { label: string; status: string }) {
  const tone = statusTone(status);
  return (
    <div className="settings-status">
      <span className="settings-status__label">{label}</span>
      <span className={`settings-status__badge settings-status__badge--${tone}`}>
        <span className="settings-status__dot" aria-hidden="true" />
        {status}
      </span>
    </div>
  );
}
