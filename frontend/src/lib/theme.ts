export type ThemeMode = "system" | "light" | "dark";

export function resolveEffectiveTheme(mode: ThemeMode): "light" | "dark" {
  if (mode === "system") {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  return mode;
}

export function applyThemeMode(mode: ThemeMode): "light" | "dark" {
  const effective = resolveEffectiveTheme(mode);
  document.documentElement.dataset.theme = effective;
  return effective;
}
