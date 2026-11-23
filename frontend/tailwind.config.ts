import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        linen: "#FAF8F5",
        stone: "#F3F0EA",
        sand: "#E6E2DA",
        charcoal: "#1C1B19",
        warmgray: "#78736A",
        mocha: "#3D352E",
        terracotta: "#B87D5B",
      },
      fontFamily: {
        serif: ["Georgia", "Noto Serif SC", "Songti SC", "serif"],
        sans: ["-apple-system", "BlinkMacSystemFont", "PingFang SC", "Hiragino Sans GB", "Inter", "sans-serif"],
      },
    },
  },
  plugins: [],
};
export default config;
