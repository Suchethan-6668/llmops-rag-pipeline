import type { User } from "@supabase/supabase-js";
import { DEFAULT_USER_DISPLAY_NAME } from "./constants";

export const DISPLAY_NAME_MAX_LENGTH = 22;

/** Clamp display name while typing (character limit only). */
export function clampDisplayNameInput(value: string): string {
  return value.slice(0, DISPLAY_NAME_MAX_LENGTH);
}

export function validateDisplayName(value: string): string | null {
  const name = value.trim();
  if (!name) return "Name cannot be empty.";
  if (name.length > DISPLAY_NAME_MAX_LENGTH) {
    return `Name must be ${DISPLAY_NAME_MAX_LENGTH} characters or fewer.`;
  }
  return null;
}

/** Display name from Supabase user metadata (set at sign-up). */
export function resolveUserDisplayName(user: User | null | undefined): string {
  if (!user) return DEFAULT_USER_DISPLAY_NAME;

  const meta = user.user_metadata ?? {};
  const fromMeta =
    (typeof meta.display_name === "string" && meta.display_name.trim()) ||
    (typeof meta.full_name === "string" && meta.full_name.trim()) ||
    "";

  if (fromMeta) return fromMeta;
  return user.email?.split("@")[0] || DEFAULT_USER_DISPLAY_NAME;
}

export function userAvatarInitial(displayName: string): string {
  const trimmed = displayName.trim();
  if (!trimmed) return "?";
  return trimmed.charAt(0).toUpperCase();
}
