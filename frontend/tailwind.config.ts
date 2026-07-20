import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        aegis: {
          bg: "#0b0e14",
          panel: "#131824",
          border: "#232b3d",
          accent: "#8ab4f8",
          gold: "#d4b475",
        },
      },
    },
  },
  plugins: [],
};

export default config;
