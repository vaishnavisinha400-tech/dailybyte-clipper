import type { Config } from "tailwindcss"

export const cssVariables = `
  :root {
    --background: 0 0% 100;
    --foreground: 222 47% 11.5;
    --card: 0 0% 100;
    --border: 222 8% 88;
    --input: 222 8% 88;
    --primary: oklch(0.7 0.2 250);
    --primary-foreground: 210 40% 98%;
    --secondary: oklch(0.6 0.15 150);
    --secondary-foreground: 210 40% 98%;
    --muted: oklch(0.55 0.05 30);
    --muted-foreground: 222 47% 15%;
    --destructive: oklch(0.5 0.2 20);
    --destructive-foreground: 210 40% 98%;
    --radius: 0.5rem;
  }

  .dark {
    --background: 222 84% 5;
    --foreground: 210 40% 98%;
    --card: 222 84% 5.5;
    --border: 222 84% 20%;
    --input: 222 84% 20%;
    --primary: oklch(0.7 0.2 250);
    --primary-foreground: 210 40% 98%;
    --secondary: oklch(0.6 0.15 150);
    --secondary-foreground: 210 40% 98%;
    --muted: oklch(0.55 0.05 30);
    --muted-foreground: 210 30% 65%;
    --destructive: oklch(0.5 0.2 20);
    --destructive-foreground: 210 40% 98%;
  }
`;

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
      keyframes: {
        "accordion-down": {
          from: { height: "0" },
          to: { height: "var(--radix-accordion-height)" },
        },
        "accordion-up": {
          from: { height: "var(--radix-accordion-height)" },
          to: { height: "0" },
        },
      },
      animation: {
        "accordion-down": "accordion-down 0.2s ease-out",
        "accordion-up": "accordion-up 0.2s ease-out",
      },
    },
  },
  plugins: [],
} satisfies Config;