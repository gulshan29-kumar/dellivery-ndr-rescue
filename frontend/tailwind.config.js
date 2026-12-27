/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["DM Sans", "Segoe UI", "ui-sans-serif", "system-ui", "sans-serif"],
        serif: ["Instrument Serif", "Georgia", "Cambria", "serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      colors: {
        paper: "#F6F4EF",
        ivory: "#FCFBF8",
        linen: "#ECE8DF",
        rule: "#E0DBD0",
        ink: {
          DEFAULT: "#171614",
          soft: "#49453E",
          muted: "#746E64",
          faint: "#9D9589",
        },
        signal: {
          DEFAULT: "#D94E28",
          dark: "#B93D1B",
          soft: "#FBECE7",
        },
        pine: {
          DEFAULT: "#1E5C45",
          dark: "#154433",
          soft: "#E7F1EC",
        },
        ochre: {
          DEFAULT: "#B87B14",
          soft: "#F9F0DE",
        },
        cobalt: {
          DEFAULT: "#2B3A67",
          soft: "#EAEFF8",
        },
      },
      boxShadow: {
        paper: "0 1px 0 rgba(23, 22, 20, .04), 0 12px 32px -12px rgba(23, 22, 20, .09)",
        lift: "0 1px 2px rgba(23, 22, 20, .05), 0 6px 18px -6px rgba(23, 22, 20, .08)",
        modal: "0 24px 64px -16px rgba(20, 19, 17, .28)",
      },
    },
  },
  plugins: [],
};
