import type { ReactNode } from "react";

interface Props {
  title: string;
  variant?: "default" | "danger";
  children: ReactNode;
}

export function SettingsSection({ title, variant = "default", children }: Props) {
  return (
    <section
      className={`settings-section${variant === "danger" ? " settings-section--danger" : ""}`}
    >
      <h3 className="settings-section__title">{title}</h3>
      <div className="settings-section__body">{children}</div>
    </section>
  );
}
