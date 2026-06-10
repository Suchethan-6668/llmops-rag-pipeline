import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import type { Thread } from "../../api/types";
import { useDelayedLoading } from "../../hooks/useDelayedLoading";
import { useMediaQuery } from "../../hooks/useMediaQuery";
import { Spinner } from "../common/Spinner";
import { useApp } from "../../context/AppContext";
import { useAuth } from "../../context/AuthContext";
import { DEFAULT_USER_DISPLAY_NAME } from "../../lib/constants";
import { resolveUserDisplayName, userAvatarInitial } from "../../lib/userProfile";

interface Props {
  threads: Thread[];
  threadsLoading: boolean;
  activeThreadId: string | null;
  backendUp: boolean;
  newChatBusy?: boolean;
  onSelectThread: (id: string) => void;
  onNewChat: () => void;
  onRenameThread: (id: string, title: string) => void;
  onDeleteThread: (id: string) => void;
}

export function Sidebar({
  threads,
  threadsLoading,
  activeThreadId,
  backendUp,
  newChatBusy = false,
  onSelectThread,
  onNewChat,
  onRenameThread,
  onDeleteThread,
}: Props) {
  const {
    sidebarCollapsed,
    setSidebarCollapsed,
    pinnedThreadIds,
    togglePinThread,
    setSettingsOpen,
    clearPinnedThreadIds,
  } = useApp();
  const { user, authEnabled, signOut } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const profileName = authEnabled ? resolveUserDisplayName(user) : DEFAULT_USER_DISPLAY_NAME;
  const [menuThreadId, setMenuThreadId] = useState<string | null>(null);
  const [profileMenuOpen, setProfileMenuOpen] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const showThreadsLoading = useDelayedLoading(threadsLoading);
  const isMobile = useMediaQuery("(max-width: 767px)");

  const closeMobileSidebar = () => {
    if (isMobile) setSidebarCollapsed(true);
  };

  useEffect(() => {
    if (!menuThreadId) return;
    const close = () => setMenuThreadId(null);
    window.addEventListener("click", close);
    return () => window.removeEventListener("click", close);
  }, [menuThreadId]);

  useEffect(() => {
    if (!profileMenuOpen) return;
    const close = () => setProfileMenuOpen(false);
    window.addEventListener("click", close);
    return () => window.removeEventListener("click", close);
  }, [profileMenuOpen]);

  if (sidebarCollapsed) {
    return (
      <button
        type="button"
        className="sidebar-reopen"
        onClick={() => setSidebarCollapsed(false)}
        aria-label="Open sidebar"
        title="Open sidebar"
      >
        <PanelIcon />
      </button>
    );
  }

  const startRename = (thread: Thread) => {
    setRenamingId(thread.id);
    setRenameValue(thread.title);
    setMenuThreadId(null);
  };

  const saveRename = () => {
    if (renamingId && renameValue.trim()) {
      onRenameThread(renamingId, renameValue.trim());
    }
    setRenamingId(null);
  };

  return (
    <aside className="sidebar">
      <div className="sidebar__top">
        <div className="sidebar__brand">
          <span className="sidebar__title">LLMOps RAG</span>
        </div>
        <button
          type="button"
          className="icon-btn sidebar__close"
          onClick={() => setSidebarCollapsed(true)}
          aria-label="Close sidebar"
          title="Close sidebar"
        >
          <PanelIcon />
        </button>
      </div>

      <nav className="sidebar__nav">
        <button
          type="button"
          className="nav-btn"
          onClick={() => {
            onNewChat();
            closeMobileSidebar();
          }}
          disabled={!backendUp || newChatBusy}
        >
          {newChatBusy ? "Starting…" : "New chat"}
        </button>
        <NavLink
          to="/"
          className={({ isActive }) => `nav-btn${isActive ? " nav-btn--active" : ""}`}
          end
          onClick={closeMobileSidebar}
        >
          Chat
        </NavLink>
        <NavLink
          to="/documents"
          className={({ isActive }) => `nav-btn${isActive ? " nav-btn--active" : ""}`}
          onClick={closeMobileSidebar}
        >
          Documents
        </NavLink>
      </nav>

      <div className="sidebar__chats">
        <div className="sidebar__section-label">Recent Chats</div>
        <div className="thread-list-scroll">
          <div className="thread-list">
          {showThreadsLoading ? (
            <div className="sidebar-list__loading">
              <Spinner size="sm" label="Loading chats…" />
            </div>
          ) : threads.length === 0 && !threadsLoading ? (
            <p className="sidebar-list__empty">No chats yet.</p>
          ) : (
            threads.map((thread) => {
              const pinned = pinnedThreadIds.includes(thread.id);
              const active = thread.id === activeThreadId;
              const menuOpen = menuThreadId === thread.id;

              return (
                <div
                  key={thread.id}
                  className={`thread-row${active ? " thread-row--active" : ""}${menuOpen ? " thread-row--menu-open" : ""}`}
                >
                  {renamingId === thread.id ? (
                    <div className="thread-rename">
                      <input
                        value={renameValue}
                        onChange={(e) => setRenameValue(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") saveRename();
                          if (e.key === "Escape") setRenamingId(null);
                        }}
                        autoFocus
                      />
                      <div className="thread-rename__actions">
                        <button type="button" className="btn btn--ghost" onClick={() => setRenamingId(null)}>
                          Cancel
                        </button>
                        <button type="button" className="btn btn--primary" onClick={saveRename}>
                          Save
                        </button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <button
                        type="button"
                        className="thread-row__label"
                        onClick={() => {
                          onSelectThread(thread.id);
                          closeMobileSidebar();
                        }}
                      >
                        {pinned ? <span className="thread-row__pin">📌</span> : null}
                        <span className="thread-row__title">{thread.title}</span>
                      </button>
                      <div className="thread-row__menu-wrap">
                        <button
                          type="button"
                          className="icon-btn thread-row__menu"
                          onClick={(e) => {
                            e.stopPropagation();
                            setMenuThreadId(menuOpen ? null : thread.id);
                          }}
                          aria-label="Thread options"
                        >
                          ⋮
                        </button>
                        {menuOpen ? (
                          <div
                            className="thread-menu"
                            role="menu"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <button
                              type="button"
                              role="menuitem"
                              onClick={() => startRename(thread)}
                            >
                              Rename
                            </button>
                            <button
                              type="button"
                              role="menuitem"
                              onClick={() => {
                                togglePinThread(thread.id);
                                setMenuThreadId(null);
                              }}
                            >
                              {pinned ? "Unpin" : "Pin"}
                            </button>
                            <button
                              type="button"
                              role="menuitem"
                              className="thread-menu__danger"
                              onClick={(e) => {
                                e.stopPropagation();
                                setMenuThreadId(null);
                                onDeleteThread(thread.id);
                              }}
                            >
                              Delete
                            </button>
                          </div>
                        ) : null}
                      </div>
                    </>
                  )}
                </div>
              );
            })
          )}
          </div>
        </div>
      </div>

      <div className="sidebar__footer">
        <div className="profile-btn-wrap">
          <button
            type="button"
            className="profile-btn"
            aria-expanded={profileMenuOpen}
            aria-haspopup="menu"
            onClick={(e) => {
              e.stopPropagation();
              if (authEnabled) {
                setProfileMenuOpen((open) => !open);
                return;
              }
              setSettingsOpen(true);
            }}
          >
            <span className="profile-btn__avatar" aria-hidden="true">
              {userAvatarInitial(profileName)}
            </span>
            <span className="profile-btn__name" title={profileName}>
              {profileName}
            </span>
          </button>
          {authEnabled && profileMenuOpen ? (
            <div className="profile-menu" role="menu" onClick={(e) => e.stopPropagation()}>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setProfileMenuOpen(false);
                  closeMobileSidebar();
                  setSettingsOpen(true);
                }}
              >
                Settings
              </button>
              <button
                type="button"
                role="menuitem"
                className="profile-menu__danger"
                onClick={async () => {
                  setProfileMenuOpen(false);
                  await signOut();
                  clearPinnedThreadIds();
                  queryClient.clear();
                  navigate("/login", { replace: true });
                }}
              >
                Sign out
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </aside>
  );
}

function PanelIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect x="3" y="3" width="18" height="18" rx="4" stroke="currentColor" strokeWidth="1.75" />
      <line x1="9" y1="3" x2="9" y2="21" stroke="currentColor" strokeWidth="1.75" />
    </svg>
  );
}
