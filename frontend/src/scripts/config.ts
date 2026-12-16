// Lectura tipada de public/config.js (window.Y_CONFIG).

export interface YConfig {
  loginUrl: string;
  validateSessionUrl: string;
  uploadUrlUrl: string;
  createPostUrl: string;
  getPostsUrl: string;
  logoutUrl: string;
  registerUrl: string;
  searchUsersUrl: string;
  followUrl: string;
  getFeedUrl: string;
}

declare global {
  interface Window {
    Y_CONFIG?: Partial<YConfig>;
  }
}

/**
 * URL de una función, o un error claro si falta o sigue con el placeholder.
 * Se valida solo la URL que se usa: una función aún sin desplegar no rompe las demás páginas.
 */
export function configUrl(key: keyof YConfig): string {
  const config = window.Y_CONFIG;
  if (!config) {
    throw new Error("Falta config.js con las URLs de las funciones.");
  }
  const value = config[key];
  if (typeof value !== "string" || !value.startsWith("https://") || value.includes("<")) {
    throw new Error(`config.js: la URL "${key}" no está configurada.`);
  }
  return value;
}
