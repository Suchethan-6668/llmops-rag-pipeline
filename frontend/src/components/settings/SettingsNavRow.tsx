interface Props {
  label: string;
  hint: string;
  onClick: () => void;
}

export function SettingsNavRow({ label, hint, onClick }: Props) {
  return (
    <button type="button" className="settings-nav-row" onClick={onClick}>
      <span className="settings-nav-row__content">
        <span className="settings-nav-row__title">
          <span className="settings-nav-row__sub">{label}</span>
          <span className="settings-nav-row__chevron" aria-hidden="true">
            ›
          </span>
        </span>
        <span className="settings-nav-row__hint">{hint}</span>
      </span>
    </button>
  );
}
