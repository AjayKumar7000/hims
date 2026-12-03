/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#eef5fb",
          100: "#d6e6f4",
          200: "#aecde9",
          500: "#1f6fb2",
          600: "#175d97",
          700: "#0f4c81",
          800: "#0c3c66",
        },
      },
    },
  },
  plugins: [],
};
