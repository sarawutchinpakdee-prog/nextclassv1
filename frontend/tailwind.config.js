/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        sage: {
          50: "#f4f7f4", 100: "#e6ede6", 200: "#cddbcd", 300: "#a9c2aa", 400: "#80a382",
          500: "#5f8763", 600: "#4a6d4e", 700: "#3c5740", 800: "#324735", 900: "#2a3b2d",
        },
        ink: { 900: "#1d2420", 700: "#3d4741", 500: "#6b756f", 400: "#8d968f", 300: "#b6bdb8" },
        paper: "#fafaf7",
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', '"IBM Plex Sans Thai"', "system-ui", "sans-serif"],
      },
      boxShadow: {
        glass: "0 1px 2px rgba(29,36,32,0.04), 0 8px 24px -12px rgba(29,36,32,0.10)",
        lift: "0 2px 4px rgba(29,36,32,0.05), 0 16px 40px -16px rgba(29,36,32,0.18)",
      },
      borderRadius: { "4xl": "2rem" },
    },
  },
  plugins: [],
};
