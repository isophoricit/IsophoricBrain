import { fileURLToPath } from "node:url";

import { defineConfig } from "vite";

// Builds the scan reader of the measuring screen into the Python package:
// src/isophoricbrain/screen/viewer. The entry keeps the fixed name scan.js;
// the other files are named after their contents. All of them are fetched by
// the page from the same folder, so the paths are relative.
const here = (path) => fileURLToPath(new URL(path, import.meta.url));

export default defineConfig({
  base: "./",
  publicDir: false,
  resolve: {
    alias: {
      // vtk.js, used by cornerstone3D, expects the event class of Node.
      events: here("./shims/events.js"),
    },
  },
  worker: {
    format: "es",
    rollupOptions: {
      output: {
        entryFileNames: "worker-[hash].js",
        chunkFileNames: "part-[hash].js",
        assetFileNames: "asset-[hash][extname]",
      },
    },
  },
  build: {
    outDir: here("../src/isophoricbrain/screen/viewer"),
    emptyOutDir: true,
    target: "es2022",
    assetsDir: "",
    assetsInlineLimit: 0,
    cssCodeSplit: false,
    chunkSizeWarningLimit: 6000,
    rollupOptions: {
      input: here("./src/scan.js"),
      preserveEntrySignatures: "strict",
      output: {
        format: "es",
        entryFileNames: "scan.js",
        chunkFileNames: "part-[hash].js",
        assetFileNames: "asset-[hash][extname]",
      },
    },
  },
});
