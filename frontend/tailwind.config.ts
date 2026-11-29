import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // theme-driven: RGB channel vars swap per data-theme on <html>
        void: "rgb(var(--void-rgb) / <alpha-value>)",
        obsidian: "rgb(var(--obsidian-rgb) / <alpha-value>)",
        panel: "var(--panel)",
        hairline: "var(--hairline)",
        accent: {
          DEFAULT: "#7c6cf8",
          soft: "#9d8fff",
          cyan: "#22d3ee",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["'JetBrains Mono'", "ui-monospace", "monospace"],
      },
      boxShadow: {
        glow: "0 0 40px -8px rgba(124,108,248,0.45)",
        "glow-sm": "0 0 20px -6px rgba(124,108,248,0.5)",
        "glow-cyan": "0 0 30px -8px rgba(34,211,238,0.4)",
      },
      backgroundImage: {
        "grid-fade":
          "linear-gradient(rgba(255,255,255,0.035) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.035) 1px, transparent 1px)",
        "radial-fade":
          "radial-gradient(ellipse 80% 50% at 50% -20%, rgba(124,108,248,0.18), transparent)",
      },
      backgroundSize: {
        grid: "48px 48px",
      },
      keyframes: {
        "pulse-dot": {
          "0%,100%": { opacity: "1" },
          "50%": { opacity: "0.35" },
        },
        shimmer: {
          "0%": { backgroundPosition: "-200% 0" },
          "100%": { backgroundPosition: "200% 0" },
        },
      },
      animation: {
        "pulse-dot": "pulse-dot 1.6s ease-in-out infinite",
        shimmer: "shimmer 2.4s linear infinite",
      },
    },
  },
  plugins: [],
};

export default config;
