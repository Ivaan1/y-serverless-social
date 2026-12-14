// Lectura tipada de public/config.js (window.Y_CONFIG).

export interface YConfig {
  loginUrl: string;
  validateSessionUrl: string;
  uploadUrlUrl: string;
  createPostUrl: string;
  getPostsUrl: string;
}

declare global {
  interface Window {
    Y_CONFIG?: YConfig;
  }
}

const KEYS: (keyof YConfig)[] = [
  "loginUrl",
  "validateSessionUrl",
  "uploadUrlUrl",
  "createPostUrl",
  "getPostsUrl",
];

/** Devuelve la configuración o lanza un error claro si falta o tiene placeholders. */
export function getConfig(): YConfig {
  const config = window.Y_CONFIG;
  if (!config) {
    throw new Error("Falta config.js con las URLs de las funciones.");
  }
  for (const key of KEYS) {
    const value = config[key];
    if (typeof value !== "string" || !value.startsWith("https://") || value.includes("<")) {
      throw new Error(`config.js: la URL "${key}" no está configurada.`);
    }
  }
  return config;
}
