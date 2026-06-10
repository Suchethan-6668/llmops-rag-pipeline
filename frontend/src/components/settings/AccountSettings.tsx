import { useQueryClient } from "@tanstack/react-query";
import { FormEvent, useEffect, useState } from "react";
import { SettingsSection } from "./SettingsSection";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import { useApp } from "../../context/AppContext";
import { useAuth } from "../../context/AuthContext";
import {
  clampDisplayNameInput,
  DISPLAY_NAME_MAX_LENGTH,
  resolveUserDisplayName,
  userAvatarInitial,
} from "../../lib/userProfile";

interface Props {
  backendUp: boolean;
  onCloseSettings: () => void;
}

export function AccountSettings({ backendUp, onCloseSettings }: Props) {
  const {
    user,
    signOut,
    updateDisplayName,
    updateEmail,
    updatePassword,
    reauthenticate,
  } = useAuth();
  const { showToast, clearPinnedThreadIds } = useApp();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [deletePassword, setDeletePassword] = useState("");
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);

  const [nameBusy, setNameBusy] = useState(false);
  const [emailBusy, setEmailBusy] = useState(false);
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [nameError, setNameError] = useState<string | null>(null);
  const [emailError, setEmailError] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [emailInfo, setEmailInfo] = useState<string | null>(null);

  const profileName = resolveUserDisplayName(user);
  const userEmail = user?.email ?? "";

  useEffect(() => {
    setDisplayName(profileName);
    setEmail(userEmail);
  }, [profileName, userEmail]);

  const onSaveName = async (e: FormEvent) => {
    e.preventDefault();
    setNameError(null);
    if (displayName.trim() === profileName) return;

    setNameBusy(true);
    try {
      const { error } = await updateDisplayName(displayName);
      if (error) {
        setNameError(error);
        return;
      }
      showToast("Display name updated");
    } finally {
      setNameBusy(false);
    }
  };

  const onSaveEmail = async (e: FormEvent) => {
    e.preventDefault();
    setEmailError(null);
    setEmailInfo(null);
    if (email.trim() === userEmail) return;

    setEmailBusy(true);
    try {
      const { error } = await updateEmail(email);
      if (error) {
        setEmailError(error);
        return;
      }
      setEmailInfo("Check your inbox to confirm the new email.");
      showToast("Confirmation email sent");
    } finally {
      setEmailBusy(false);
    }
  };

  const onChangePassword = async (e: FormEvent) => {
    e.preventDefault();
    setPasswordError(null);

    if (newPassword.length < 8) {
      setPasswordError("Password must be at least 8 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError("Passwords do not match.");
      return;
    }

    setPasswordBusy(true);
    try {
      const { error: authError } = await reauthenticate(userEmail, currentPassword);
      if (authError) {
        setPasswordError("Current password is incorrect.");
        return;
      }

      const { error } = await updatePassword(newPassword);
      if (error) {
        setPasswordError(error);
        return;
      }

      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      showToast("Password updated");
    } finally {
      setPasswordBusy(false);
    }
  };

  const onDeleteAccount = async (e: FormEvent) => {
    e.preventDefault();
    setDeleteError(null);
    if (!backendUp) {
      setDeleteError("Backend is unavailable. Try again when connected.");
      return;
    }

    setDeleteBusy(true);
    try {
      const { error: authError } = await reauthenticate(userEmail, deletePassword);
      if (authError) {
        setDeleteError("Password is incorrect.");
        return;
      }

      await api.deleteAccount();
      clearPinnedThreadIds();
      queryClient.clear();
      await signOut();
      onCloseSettings();
      navigate("/login", {
        replace: true,
        state: { message: "Your account has been deleted." },
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : "Could not delete account";
      setDeleteError(message);
    } finally {
      setDeleteBusy(false);
    }
  };

  return (
    <div className="account-settings">
      <header className="account-settings__hero">
        <span className="account-settings__avatar" aria-hidden="true">
          {userAvatarInitial(profileName)}
        </span>
        <p className="account-settings__name" title={profileName}>
          {profileName}
        </p>
        <p className="account-settings__email" title={userEmail}>
          {userEmail}
        </p>
      </header>

      <SettingsSection title="Profile">
        <form className="account-field" onSubmit={onSaveName}>
          <span className="account-field__label">Display name</span>
          <div className="account-field__row">
            <input
              type="text"
              className="account-field__input"
              value={displayName}
              onChange={(e) => setDisplayName(clampDisplayNameInput(e.target.value))}
              autoComplete="name"
              maxLength={DISPLAY_NAME_MAX_LENGTH}
              placeholder="Your name"
              title={displayName}
              aria-label="Display name"
            />
            <button
              type="submit"
              className="btn btn--ghost btn--sm account-field__action"
              disabled={nameBusy || displayName.trim() === profileName || !displayName.trim()}
            >
              {nameBusy ? "Saving…" : "Save"}
            </button>
          </div>
          <p className="account-field__hint">Up to {DISPLAY_NAME_MAX_LENGTH} characters</p>
          {nameError ? <p className="account-field__error">{nameError}</p> : null}
        </form>

        <form className="account-field" onSubmit={onSaveEmail}>
          <span className="account-field__label">Email</span>
          <div className="account-field__row">
            <input
              type="email"
              className="account-field__input"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
              aria-label="Email"
            />
            <button
              type="submit"
              className="btn btn--ghost btn--sm account-field__action"
              disabled={emailBusy || email.trim() === userEmail || !email.trim()}
            >
              {emailBusy ? "Sending…" : "Update"}
            </button>
          </div>
          <p className="account-field__hint">We&apos;ll send a confirmation link to the new address.</p>
          {emailError ? <p className="account-field__error">{emailError}</p> : null}
          {emailInfo ? <p className="account-field__info">{emailInfo}</p> : null}
        </form>
      </SettingsSection>

      <SettingsSection title="Security">
        <form className="account-field-group" onSubmit={onChangePassword}>
          <label className="account-field account-field--stacked">
            <span className="account-field__label">Current password</span>
            <input
              type="password"
              className="account-field__input account-field__input--full"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              autoComplete="current-password"
            />
          </label>
          <label className="account-field account-field--stacked">
            <span className="account-field__label">New password</span>
            <input
              type="password"
              className="account-field__input account-field__input--full"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              autoComplete="new-password"
              minLength={8}
            />
          </label>
          <label className="account-field account-field--stacked">
            <span className="account-field__label">Confirm password</span>
            <input
              type="password"
              className="account-field__input account-field__input--full"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              autoComplete="new-password"
              minLength={8}
            />
          </label>
          {passwordError ? <p className="account-field__error">{passwordError}</p> : null}
          <button
            type="submit"
            className="btn btn--ghost btn--sm account-field-group__submit"
            disabled={
              passwordBusy || !currentPassword || !newPassword || newPassword !== confirmPassword
            }
          >
            {passwordBusy ? "Updating…" : "Update password"}
          </button>
        </form>
      </SettingsSection>

      <SettingsSection title="Danger zone" variant="danger">
        <p className="account-field__hint account-field__hint--danger">
          Permanently removes your account, chats, documents, and indexed files.
        </p>
        {showDeleteConfirm ? (
          <form className="account-confirm" onSubmit={onDeleteAccount}>
            <p className="account-confirm__text">Enter your password to confirm deletion.</p>
            <label className="account-field account-field--stacked">
              <span className="account-field__label">Password</span>
              <input
                type="password"
                className="account-field__input account-field__input--full"
                value={deletePassword}
                onChange={(e) => setDeletePassword(e.target.value)}
                autoComplete="current-password"
              />
            </label>
            {deleteError ? <p className="account-field__error">{deleteError}</p> : null}
            <div className="account-confirm__actions">
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                disabled={deleteBusy}
                onClick={() => {
                  setShowDeleteConfirm(false);
                  setDeletePassword("");
                  setDeleteError(null);
                }}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="btn btn--ghost btn--sm btn--danger"
                disabled={deleteBusy || !deletePassword}
              >
                {deleteBusy ? "Deleting…" : "Delete account"}
              </button>
            </div>
          </form>
        ) : (
          <button
            type="button"
            className="btn btn--ghost btn--sm btn--danger account-settings__signout"
            disabled={!backendUp}
            onClick={() => setShowDeleteConfirm(true)}
          >
            Delete account
          </button>
        )}
      </SettingsSection>
    </div>
  );
}
