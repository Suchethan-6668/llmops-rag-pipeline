import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import type { Session, User } from "@supabase/supabase-js";
import { authEnabled, getSupabase } from "../lib/supabase";
import { setApiAccessToken } from "../lib/apiAuth";
import { storage } from "../lib/storage";
import { clampDisplayNameInput, validateDisplayName } from "../lib/userProfile";

interface AuthContextValue {
  authEnabled: boolean;
  loading: boolean;
  session: Session | null;
  user: User | null;
  signIn: (email: string, password: string) => Promise<{ error: string | null }>;
  signUp: (
    email: string,
    password: string,
    displayName: string,
  ) => Promise<{ error: string | null; needsEmailConfirmation: boolean }>;
  signOut: () => Promise<void>;
  resetPassword: (email: string) => Promise<{ error: string | null }>;
  updatePassword: (password: string) => Promise<{ error: string | null }>;
  updateDisplayName: (displayName: string) => Promise<{ error: string | null }>;
  updateEmail: (email: string) => Promise<{ error: string | null }>;
  reauthenticate: (email: string, password: string) => Promise<{ error: string | null }>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const supabase = getSupabase();
  const [loading, setLoading] = useState(authEnabled);
  const [session, setSession] = useState<Session | null>(null);

  useEffect(() => {
    if (!authEnabled || !supabase) {
      setApiAccessToken(null);
      setLoading(false);
      return;
    }

    let mounted = true;

    supabase.auth.getSession().then(({ data }) => {
      if (!mounted) return;
      setSession(data.session);
      setApiAccessToken(data.session?.access_token ?? null);
      setLoading(false);
    });

    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession);
      setApiAccessToken(nextSession?.access_token ?? null);
      setLoading(false);
    });

    return () => {
      mounted = false;
      subscription.unsubscribe();
    };
  }, [supabase]);

  const signIn = useCallback(
    async (email: string, password: string) => {
      if (!supabase) return { error: "Authentication is not configured." };
      const { error } = await supabase.auth.signInWithPassword({ email, password });
      return { error: error?.message ?? null };
    },
    [supabase],
  );

  const signUp = useCallback(
    async (email: string, password: string, displayName: string) => {
      if (!supabase) return { error: "Authentication is not configured.", needsEmailConfirmation: false };
      const { data, error } = await supabase.auth.signUp({
        email,
        password,
        options: {
          data: { display_name: displayName.trim() },
        },
      });
      const needsEmailConfirmation = !error && !data.session;
      return { error: error?.message ?? null, needsEmailConfirmation };
    },
    [supabase],
  );

  const signOut = useCallback(async () => {
    setApiAccessToken(null);
    storage.clearSessionData();
    if (supabase) await supabase.auth.signOut();
    setSession(null);
  }, [supabase]);

  const resetPassword = useCallback(
    async (email: string) => {
      if (!supabase) return { error: "Authentication is not configured." };
      const redirectTo = `${window.location.origin}/reset-password`;
      const { error } = await supabase.auth.resetPasswordForEmail(email, { redirectTo });
      return { error: error?.message ?? null };
    },
    [supabase],
  );

  const updatePassword = useCallback(
    async (password: string) => {
      if (!supabase) return { error: "Authentication is not configured." };
      const { error } = await supabase.auth.updateUser({ password });
      return { error: error?.message ?? null };
    },
    [supabase],
  );

  const updateDisplayName = useCallback(
    async (displayName: string) => {
      if (!supabase) return { error: "Authentication is not configured." };
      const name = clampDisplayNameInput(displayName).trim();
      const validationError = validateDisplayName(name);
      if (validationError) return { error: validationError };
      const { error } = await supabase.auth.updateUser({
        data: { display_name: name },
      });
      return { error: error?.message ?? null };
    },
    [supabase],
  );

  const updateEmail = useCallback(
    async (email: string) => {
      if (!supabase) return { error: "Authentication is not configured." };
      const nextEmail = email.trim();
      if (!nextEmail) return { error: "Email cannot be empty." };
      const { error } = await supabase.auth.updateUser({ email: nextEmail });
      return { error: error?.message ?? null };
    },
    [supabase],
  );

  const reauthenticate = useCallback(
    async (email: string, password: string) => {
      if (!supabase) return { error: "Authentication is not configured." };
      const { error } = await supabase.auth.signInWithPassword({
        email: email.trim(),
        password,
      });
      return { error: error?.message ?? null };
    },
    [supabase],
  );

  const value = useMemo(
    () => ({
      authEnabled,
      loading,
      session,
      user: session?.user ?? null,
      signIn,
      signUp,
      signOut,
      resetPassword,
      updatePassword,
      updateDisplayName,
      updateEmail,
      reauthenticate,
    }),
    [
      loading,
      session,
      signIn,
      signUp,
      signOut,
      resetPassword,
      updatePassword,
      updateDisplayName,
      updateEmail,
      reauthenticate,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
