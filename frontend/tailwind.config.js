/** @type {import('tailwindcss').Config} */
const SHADES = [50, 100, 200, 300, 400, 500, 600, 700, 800, 900];
/** Palette backed by CSS variables (see index.css) so light/dark mode is a single class on <html>. */
const scale = (name) => Object.fromEntries(SHADES.map((s) => [s, `rgb(var(--c-${name}-${s}) / <alpha-value>)`]));

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        white: "rgb(var(--c-white) / <alpha-value>)",
        paper: "rgb(var(--c-paper) / <alpha-value>)",
        ...Object.fromEntries(["sage", "ink", "rose", "amber", "sky", "violet"].map((p) => [p, scale(p)])),
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', '"IBM Plex Sans Thai"', "system-ui", "sans-serif"],
      },
      boxShadow: {
        glass: "0 1px 2px rgba(47,79,79,0.04), 0 8px 24px -12px rgba(47,79,79,0.10)",
        lift: "0 2px 4px rgba(47,79,79,0.05), 0 16px 40px -16px rgba(47,79,79,0.18)",
      },
      borderRadius: { "4xl": "2rem" },
    },
  },
  plugins: [],
};
