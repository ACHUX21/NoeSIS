import type { Theme } from "../types";

export interface ThemePreview {
  bg: string;
  border: string;
  accent: string;
  purple: string;
  panel: string;
}

export interface ThemeOption {
  value: Theme;
  /** Short label used inside its family group. */
  label: string;
  /** Full name for the sidebar picker. */
  fullLabel: string;
  preview: ThemePreview;
}

export const THEME_GROUPS: { label: string; themes: ThemeOption[] }[] = [
  {
    label: "Tokyo Night",
    themes: [
      {
        value: "dark",
        label: "Night",
        fullLabel: "Tokyo Night",
        preview: { bg: "#1a1b26", border: "#292e42", accent: "#7aa2f7", purple: "#bb9af7", panel: "#3b4261" },
      },
      {
        value: "storm",
        label: "Storm",
        fullLabel: "Tokyo Night Storm",
        preview: { bg: "#24283b", border: "#3b4261", accent: "#7aa2f7", purple: "#bb9af7", panel: "#545c7e" },
      },
      {
        value: "moon",
        label: "Moon",
        fullLabel: "Tokyo Night Moon",
        preview: { bg: "#222436", border: "#3b4261", accent: "#82aaff", purple: "#c099ff", panel: "#545c7e" },
      },
      {
        value: "light",
        label: "Day",
        fullLabel: "Tokyo Night Day",
        preview: { bg: "#e1e2e7", border: "#c4c8da", accent: "#2e7de9", purple: "#9854f1", panel: "#a8aecb" },
      },
    ],
  },
  {
    label: "Catppuccin",
    themes: [
      {
        value: "catppuccin-latte",
        label: "Latte",
        fullLabel: "Catppuccin Latte",
        preview: { bg: "#eff1f5", border: "#ccd0da", accent: "#1e66f5", purple: "#8839ef", panel: "#bcc0cc" },
      },
      {
        value: "catppuccin-frappe",
        label: "Frappé",
        fullLabel: "Catppuccin Frappé",
        preview: { bg: "#303446", border: "#51576d", accent: "#8caaee", purple: "#ca9ee6", panel: "#626880" },
      },
      {
        value: "catppuccin-macchiato",
        label: "Macchiato",
        fullLabel: "Catppuccin Macchiato",
        preview: { bg: "#24273a", border: "#494d64", accent: "#8aadf4", purple: "#c6a0f6", panel: "#5b6078" },
      },
      {
        value: "catppuccin-mocha",
        label: "Mocha",
        fullLabel: "Catppuccin Mocha",
        preview: { bg: "#1e1e2e", border: "#45475a", accent: "#89b4fa", purple: "#cba6f7", panel: "#585b70" },
      },
    ],
  },
  {
    label: "Rosé Pine",
    themes: [
      {
        value: "rose-pine-dawn",
        label: "Dawn",
        fullLabel: "Rosé Pine Dawn",
        preview: { bg: "#faf4ed", border: "#f2e9e1", accent: "#907aa9", purple: "#d7827e", panel: "#dfdad9" },
      },
      {
        value: "rose-pine",
        label: "Main",
        fullLabel: "Rosé Pine",
        preview: { bg: "#191724", border: "#26233a", accent: "#c4a7e7", purple: "#ebbcba", panel: "#403d52" },
      },
      {
        value: "rose-pine-moon",
        label: "Moon",
        fullLabel: "Rosé Pine Moon",
        preview: { bg: "#232136", border: "#393552", accent: "#c4a7e7", purple: "#ea9a97", panel: "#44415a" },
      },
    ],
  },
];

export const THEME_OPTIONS: ThemeOption[] = THEME_GROUPS.flatMap(
  (group) => group.themes,
);

export const THEME_VALUES: Theme[] = THEME_OPTIONS.map((option) => option.value);

export function themeOption(value: Theme): ThemeOption {
  return THEME_OPTIONS.find((option) => option.value === value) ?? THEME_OPTIONS[0];
}

export function isLightTheme(theme: Theme): boolean {
  return (
    theme === "light" ||
    theme === "catppuccin-latte" ||
    theme === "rose-pine-dawn"
  );
}
