/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Semantic tokens (components should use these).
        surface: {
          DEFAULT: "var(--color-surface)",
          raised: "var(--color-surface-raised)",
          muted: "var(--color-surface-muted)",
          sunken: "var(--color-surface-sunken)",
          inverse: "var(--color-surface-inverse)",
        },
        text: {
          DEFAULT: "var(--color-text)",
          muted: "var(--color-text-muted)",
          subtle: "var(--color-text-subtle)",
          inverse: "var(--color-text-inverse)",
          "on-action": "var(--color-text-on-action)",
          "on-danger": "var(--color-text-on-danger)",
        },
        action: {
          DEFAULT: "var(--color-action)",
          hover: "var(--color-action-hover)",
          soft: "var(--color-action-soft)",
          subtle: "var(--color-action-subtle)",
        },
        danger: {
          DEFAULT: "var(--color-danger)",
          hover: "var(--color-danger-solid)",
          soft: "var(--color-danger-soft)",
          solid: "var(--color-danger-solid)",
        },
        warning: {
          DEFAULT: "var(--color-warning)",
          soft: "var(--color-warning-soft)",
          solid: "var(--color-warning-solid)",
        },
        success: {
          DEFAULT: "var(--color-success)",
          soft: "var(--color-success-soft)",
          solid: "var(--color-success-solid)",
        },
        info: {
          DEFAULT: "var(--color-info)",
          soft: "var(--color-info-soft)",
          solid: "var(--color-info-solid)",
        },
        neutral: {
          DEFAULT: "var(--color-neutral)",
          soft: "var(--color-neutral-soft)",
        },
        border: { DEFAULT: "var(--color-border)", strong: "var(--color-border-strong)", inverse: "var(--color-border-inverse)" },
        focus: "var(--color-focus-ring)",
        overlay: "var(--color-overlay)",
        selection: "var(--color-selection)",
        chrome: {
          DEFAULT: "var(--color-chrome)",
          text: "var(--color-chrome-text)",
          muted: "var(--color-chrome-muted)",
          hover: "var(--color-chrome-hover)",
          active: "var(--color-chrome-active)",
          border: "var(--color-chrome-border)",
        },

        // Legacy aliases keep unmigrated pages working while they move to semantics.
        ink: {
          50: "var(--color-surface-muted)",
          100: "var(--color-surface-sunken)",
          200: "var(--color-border)",
          300: "var(--color-border-strong)",
          400: "var(--color-text-subtle)",
          500: "var(--color-text-muted)",
          600: "var(--color-text-muted)",
          700: "var(--color-text)",
          800: "var(--color-text)",
          900: "var(--color-text)",
          950: "#0b1220",
        },
        accent: { DEFAULT: "#0f766e", dark: "#0b5f59", soft: "#e6f2f0" },
        slate: { 200: "#cbd5e1", 300: "#94a3b8", 400: "#64748b", 500: "#475569", 600: "#334155", 700: "#1e293b", 800: "#0f172a", 900: "#020617" },
        blue: { 50: "#eff6ff", 200: "#bfdbfe", 800: "#1e40af" },
        purple: { 50: "#f5f3ff", 200: "#ddd6fe", 800: "#6d28d9" },
        emerald: { 50: "#ecfdf5", 200: "#a7f3d0", 700: "#047857" },
        amber: { 50: "#fffbeb", 200: "#fde68a", 700: "#b45309" },
        red: { 50: "#fef2f2", 200: "#fecaca", 600: "#dc2626", 700: "#b91c1c" },
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"],
      },
      borderRadius: { xl2: "1rem" },
      width: {
        180: "180px",
        200: "200px",
        220: "220px",
        260: "260px",
        320: "320px",
        420: "420px",
      },
      maxWidth: { content: "90rem", 92: "92rem", 180: "180px", 200: "200px", 220: "220px", 260: "260px", 320: "320px", 420: "420px" },
            minWidth: { 48: "12rem" },
      maxHeight: { 260: "260px", 360: "360px", 420: "420px" },
      boxShadow: {
        card: "var(--shadow-sm)",
        pop: "var(--shadow-md)",
      },
    },
  },
  plugins: [],
};