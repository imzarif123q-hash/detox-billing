const defaultTheme = require("tailwindcss/defaultTheme");

/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./templates/**/*.html",
    "./{accounts,core,clients,catalog,invoices,payments,reports}/**/*.{py,html}",
    "!./templates/pdf/**",
    "!./templates/email/**",
  ],
  safelist: ["input", "select", "checkbox", "file-input", "color-input"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "Hind Siliguri", ...defaultTheme.fontFamily.sans],
        mono: ["JetBrains Mono", ...defaultTheme.fontFamily.mono],
        bangla: ["Hind Siliguri", "Inter", ...defaultTheme.fontFamily.sans],
      },
      fontSize: {
        xs: ["0.75rem", { lineHeight: "1.05rem" }],
        sm: ["0.8125rem", { lineHeight: "1.25rem" }],
        base: ["0.9375rem", { lineHeight: "1.5rem" }],
      },
      colors: {
        accent: {
          DEFAULT: "rgb(var(--accent-rgb) / <alpha-value>)",
          hover: "var(--accent-hover)",
          soft: "var(--accent-soft)",
          fg: "var(--accent-fg)",
        },
      },
    },
  },
  plugins: [],
};
