import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Load VITE_* variables from the monorepo root .env file.
  envDir: "../..",
  server: {
    host: "127.0.0.1",
    port: 5173,
  },
});
