/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // "Ledger" palette — cool, structural, fintech-ops rather than
        // marketing-warm. Named per role so components never hardcode hex.
        ink: "#0F172A",
        paper: "#F7F8FA",
        line: "#E2E5EA",
        muted: "#64748B",
        ledger: {
          DEFAULT: "#2F5D8A", // primary accent — actions, links, active states
          light: "#EAF1F8",
        },
        safe: { DEFAULT: "#0E7C66", light: "#E4F5F1" }, // ALLOW / SUCCESS / recovered
        caution: { DEFAULT: "#B8860B", light: "#FBF3DF" }, // ESCALATE / MEDIUM risk
        risk: { DEFAULT: "#B23B2E", light: "#FBEAE8" }, // BLOCK / HIGH risk / FAILED
      },
      fontFamily: {
        sans: ["'IBM Plex Sans'", "system-ui", "sans-serif"],
        mono: ["'IBM Plex Mono'", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
};
