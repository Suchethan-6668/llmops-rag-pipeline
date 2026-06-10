import { Spinner } from "../common/Spinner";

export function AuthLoadingScreen() {
  return (
    <div className="auth-loading" role="status" aria-live="polite" aria-busy="true">
      <div className="auth-loading__card">
        <Spinner label="Loading your session…" />
        <p className="auth-loading__text">LLMOps RAG</p>
      </div>
    </div>
  );
}
