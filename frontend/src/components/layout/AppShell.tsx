import { Outlet, useNavigate } from "react-router-dom";
import { useBackendHealth } from "../../hooks/useBackendHealth";
import { useThreads } from "../../hooks/useThreads";
import { StatusBanner } from "../common/StatusBanner";
import { Toast } from "../common/Toast";
import { SettingsDialog } from "../settings/SettingsDialog";
import { Sidebar } from "./Sidebar";
import { useApp } from "../../context/AppContext";
import { useMediaQuery } from "../../hooks/useMediaQuery";

export function AppShell() {
  const { status, backendUp, lastSync } = useBackendHealth();
  const navigate = useNavigate();
  const { toast, showToast, sidebarCollapsed, setSidebarCollapsed } = useApp();
  const isMobile = useMediaQuery("(max-width: 767px)");
  const threads = useThreads();

  const goToChat = () => navigate("/");

  const handleNewChat = async () => {
    try {
      await threads.createPendingChat();
      goToChat();
    } catch {
      showToast("Could not start new chat");
    }
  };

  const handleSelectThread = (threadId: string) => {
    threads.selectThread(threadId);
    goToChat();
  };

  const handleAfterClear = async () => {
    await threads.createPendingChat();
    goToChat();
  };

  return (
    <div className="app-shell">
      {!sidebarCollapsed && isMobile ? (
        <button
          type="button"
          className="sidebar-backdrop"
          aria-label="Close menu"
          onClick={() => setSidebarCollapsed(true)}
        />
      ) : null}
      <Sidebar
        threads={threads.threads}
        threadsLoading={threads.threadsLoading}
        activeThreadId={threads.activeThreadId}
        backendUp={backendUp}
        newChatBusy={threads.creatingPendingChat}
        onSelectThread={handleSelectThread}
        onNewChat={handleNewChat}
        onRenameThread={threads.renameThread}
        onDeleteThread={threads.deleteThread}
      />
      <main className={`main${sidebarCollapsed ? " main--sidebar-collapsed" : ""}`}>
        <StatusBanner status={status} />
        <Outlet context={threads} />
      </main>
      <SettingsDialog
        backendUp={backendUp}
        lastSync={lastSync}
        onClearAllChats={threads.clearAllChats}
        onClearAllDocuments={threads.clearAllDocuments}
        onAfterClear={handleAfterClear}
      />
      <Toast message={toast} />
    </div>
  );
}
