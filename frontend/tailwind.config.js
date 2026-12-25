/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#fff4ed",
          100: "#ffe6d5",
          500: "#f95c24",
          600: "#e04613",
          700: "#ba330f",
        },
      },
    },
  },
  plugins: [],
};
