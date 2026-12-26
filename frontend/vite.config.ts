import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The build is served by the FastAPI backend (noesis.web), so it is emitted
// straight into the Python package.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "../src/noesis/static",
    emptyOutDir: true,
    rolldownOptions: {
      output: {
        codeSplitting: {
          minSize: 16_000,
          groups: [
            {
              name: "react-vendor",
              test: /[\\/]node_modules[\\/](react|react-dom|scheduler)[\\/]/,
            },
            {
              name: "markdown-vendor",
              test: /[\\/]node_modules[\\/](react-markdown|remark-|micromark|mdast-|hast-|unist-|unified|vfile|devlop|property-information|html-url-attributes|space-separated-tokens|comma-separated-tokens|decode-named-character-reference|character-entities|ccount|escape-string-regexp|markdown-table|longest-streak|trim-lines|stringify-entities|parse-entities|inline-style-parser|style-to-object|bail|extend|is-plain-obj|trough|zwitch|dequal|estree-util-is-identifier-name)/,
            },
          ],
        },
      },
    },
  },
  server: {
    // `npm run dev` talks to a locally running backend.
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
});
