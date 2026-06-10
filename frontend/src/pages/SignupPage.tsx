import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { AuthLayout } from "../components/auth/AuthLayout";
import { useAuth } from "../context/AuthContext";
import {
  clampDisplayNameInput,
  DISPLAY_NAME_MAX_LENGTH,
  validateDisplayName,
} from "../lib/userProfile";

export function SignupPage() {
  const { signUp } = useAuth();

  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setBusy(true);
    try {
      const name = clampDisplayNameInput(displayName).trim();
      const nameError = validateDisplayName(name);
      if (nameError) {
        setError(nameError);
        return;
      }

      const { error: err, needsEmailConfirmation } = await signUp(email.trim(), password, name);
      if (err) {
        setError(err);
        return;
      }
      if (needsEmailConfirmation) {
        setInfo("Check your email for a confirmation link, then sign in.");
        return;
      }
      setInfo("Account created. You can sign in now.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout title="Create account" subtitle="Sign up to save chats and documents in the cloud.">
      <form className="auth-form" onSubmit={onSubmit}>
        {error ? <div className="inline-error">{error}</div> : null}
        {info ? <div className="inline-info">{info}</div> : null}
        <label className="auth-field">
          <span>Name</span>
          <input
            type="text"
            autoComplete="name"
            required
            minLength={1}
            value={displayName}
            maxLength={DISPLAY_NAME_MAX_LENGTH}
            onChange={(e) => setDisplayName(clampDisplayNameInput(e.target.value))}
            placeholder="Your name"
          />
        </label>
        <label className="auth-field">
          <span>Email</span>
          <input
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <label className="auth-field">
          <span>Password</span>
          <input
            type="password"
            autoComplete="new-password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <button type="submit" className="btn btn--primary auth-form__submit" disabled={busy}>
          {busy ? "Creating account…" : "Create account"}
        </button>
      </form>
      <p className="auth-links auth-links--muted">
        Already have an account? <Link to="/login">Sign in</Link>
      </p>
    </AuthLayout>
  );
}
