// Configuración de Astro: build 100 % estático para servirlo con Apache.
import { defineConfig } from "astro/config";

export default defineConfig({
  output: "static",
  // /login/ → login/index.html: Apache lo sirve sin reglas de reescritura.
  build: {
    format: "directory",
    // CSS siempre en ficheros externos: permite una CSP sin 'unsafe-inline'.
    inlineStylesheets: "never",
  },
  vite: {
    build: {
      // Ningún script ni recurso se incrusta en el HTML (misma razón: CSP estricta).
      assetsInlineLimit: 0,
    },
  },
  devToolbar: { enabled: false },
});
