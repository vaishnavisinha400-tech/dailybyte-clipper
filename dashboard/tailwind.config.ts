import type { Config } from "tailwindcss"

export const oklchColors = {
  background: "oklch(1 0 0)",
  foreground: "oklch(0.145 0 0)",
  muted: "oklch(0.646 0.027 264.361)",
  card: "oklch(1 0 0)",
  cardForeground: "oklch(0.145 0 0)",
  border: "oklch(0.85 0 0)",
  accent: "oklch(0.21 0.2 264.361)",
  primary: "oklch(0.25 0.18 258.361)",
  primaryForeground: "oklch(1 0 0)",
  secondary: "oklch(0.967 0 0)",
  secondaryForeground: "oklch(0 0 0)",
  success: "oklch(0.5 0.2 140)",
  successForeground: "oklch(1 0 0)",
  destructive: "oklch(0.577 0.247 27.325)",
  destructiveForeground: "oklch(0 0 0)",
};

export default {
  darkMode: "class",
  content: [
    "./app/**/*.{js,ts,jsx,tsx}",
    "./pages/**/*.{js,ts,jsx,tsx}",
    "./components/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        serif: ["Georgia", "serif"],
      },
      borderRadius: {
        lg: "var(--radius)",
        md: "calc(var(--radius) - 2px)",
        sm: "calc(var(--radius) - 4px)",
      },
    },
  },
  plugins: [],
} satisfies Config;