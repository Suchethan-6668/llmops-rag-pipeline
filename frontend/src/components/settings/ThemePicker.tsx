import type { ThemeMode } from "../../lib/theme";

const OPTIONS: { mode: ThemeMode; label: string }[] = [
  { mode: "system", label: "System" },
  { mode: "light", label: "Light" },
  { mode: "dark", label: "Dark" },
];

interface Props {
  value: ThemeMode;
  onChange: (mode: ThemeMode) => void;
}

export function ThemePicker({ value, onChange }: Props) {
  return (
    <div className="settings-theme-list" role="radiogroup" aria-label="Theme">
      {OPTIONS.map(({ mode, label }) => {
        const selected = value === mode;
        return (
          <button
            key={mode}
            type="button"
            role="radio"
            aria-checked={selected}
            className={`settings-theme-row${selected ? " settings-theme-row--selected" : ""}`}
            onClick={() => onChange(mode)}
          >
            <span className="settings-theme-row__radio" aria-hidden="true" />
            <span className="settings-theme-row__label">{label}</span>
          </button>
        );
      })}
    </div>
  );
}
