/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Segoe UI", "ui-sans-serif", "system-ui", "sans-serif"],
        display: ["Segoe UI", "ui-sans-serif", "system-ui", "sans-serif"],
      },
      colors: {
        ink: "#10172a",
        violet: "#6558e8",
        mint: "#31c48d",
      },
      boxShadow: {
        panel: "0 10px 30px rgba(27, 38, 71, .06)",
      },
    },
  },
  plugins: [],
};
