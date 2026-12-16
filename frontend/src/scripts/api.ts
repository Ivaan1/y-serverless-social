// Cliente de las Lambdas y de la subida directa a S3 con POST prefirmado.

import { configUrl } from "./config";
import { clearSession, getSession, goToLogin, type Usuario } from "./session";

export interface Publicacion {
  id: number;
  /** Solo en el timeline (get-feed); en "Mis publicaciones" el autor es el usuario de la sesión. */
  autor?: { username: string };
  texto: string;
  media_tipo: string | null;
  media_url: string | null;
  creado_en: string;
}

export interface PaginaPublicaciones {
  publicaciones: Publicacion[];
  siguiente_cursor: string | null;
}

export interface UsuarioBuscado {
  username: string;
  siguiendo: boolean;
}

export interface LoginResponse {
  token: string;
  expira_en: string;
  usuario: Usuario;
}

interface UploadTicket {
  url: string;
  campos: Record<string, string>;
  key: string;
  expira_en: string;
}

/** Error de la API con el formato {"error": {"codigo", "mensaje", ...}} del backend. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly codigo: string,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

const NETWORK_ERROR = "No se pudo conectar con el servidor. Inténtalo de nuevo.";

async function toApiError(res: Response): Promise<ApiError> {
  try {
    const data = await res.json();
    const { codigo, mensaje, ...details } = data?.error ?? {};
    if (typeof mensaje === "string") {
      return new ApiError(res.status, String(codigo ?? "error"), mensaje, details);
    }
  } catch {
    // Respuesta sin JSON: se usa el mensaje genérico.
  }
  return new ApiError(res.status, "error", `Error inesperado (${res.status}).`);
}

async function request<T>(
  url: string,
  options: { method: "GET" | "POST" | "DELETE"; body?: unknown; auth?: boolean },
): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.auth) {
    const session = getSession();
    if (!session) goToLogin();
    headers.Authorization = `Bearer ${session.token}`;
  }

  let res: Response;
  try {
    res = await fetch(url, {
      method: options.method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      cache: "no-store",
      credentials: "omit",
    });
  } catch {
    throw new ApiError(0, "red", NETWORK_ERROR);
  }

  if (!res.ok) {
    // Token ausente, caducado o revocado en una ruta privada: se vuelve al login.
    if (options.auth && res.status === 401) goToLogin("expirada");
    throw await toApiError(res);
  }
  return (await res.json()) as T;
}

// --- endpoints --------------------------------------------------------------

export function login(username: string, password: string): Promise<LoginResponse> {
  return request(configUrl("loginUrl"), { method: "POST", body: { username, password } });
}

export async function validateSession(): Promise<Usuario> {
  const data = await request<{ usuario: Usuario }>(configUrl("validateSessionUrl"), {
    method: "GET",
    auth: true,
  });
  return data.usuario;
}

const LOGOUT_TIMEOUT_MS = 5000;

/**
 * Cierra la sesión: revoca el token en el servidor (p3-social-logout), borra
 * sessionStorage y vuelve al login. Si la llamada falla (red, 401, timeout o URL
 * sin configurar), el token se borra igualmente: salir nunca se queda a medias.
 */
export async function logout(): Promise<void> {
  const session = getSession();
  try {
    if (session) {
      await fetch(configUrl("logoutUrl"), {
        method: "POST",
        headers: { Authorization: `Bearer ${session.token}` },
        cache: "no-store",
        credentials: "omit",
        signal: AbortSignal.timeout(LOGOUT_TIMEOUT_MS),
      });
    }
  } catch {
    // Sin revocación en el servidor el token caduca solo (1 h); localmente se borra igual.
  } finally {
    clearSession();
    window.location.replace("/login/");
  }
}

export function register(username: string, password: string): Promise<{ usuario: Usuario }> {
  return request(configUrl("registerUrl"), { method: "POST", body: { username, password } });
}

function getPage(
  key: "getPostsUrl" | "getFeedUrl",
  cursor?: string | null,
): Promise<PaginaPublicaciones> {
  const url = new URL(configUrl(key));
  if (cursor) url.searchParams.set("cursor", cursor);
  return request(url.toString(), { method: "GET", auth: true });
}

/** Mis publicaciones (get-posts). */
export function getPosts(cursor?: string | null): Promise<PaginaPublicaciones> {
  return getPage("getPostsUrl", cursor);
}

/** Timeline: mis publicaciones y las de quienes sigo (get-feed). */
export function getFeed(cursor?: string | null): Promise<PaginaPublicaciones> {
  return getPage("getFeedUrl", cursor);
}

export async function searchUsers(q: string): Promise<UsuarioBuscado[]> {
  const url = new URL(configUrl("searchUsersUrl"));
  url.searchParams.set("q", q);
  const data = await request<{ usuarios: UsuarioBuscado[] }>(url.toString(), {
    method: "GET",
    auth: true,
  });
  return data.usuarios;
}

/** Sigue (``true``) o deja de seguir (``false``) a ``username``. Devuelve el estado final. */
export function setFollowing(username: string, follow: boolean): Promise<UsuarioBuscado> {
  return request(configUrl("followUrl"), {
    method: follow ? "POST" : "DELETE",
    body: { username },
    auth: true,
  });
}

export async function createPost(texto: string, mediaKey?: string): Promise<Publicacion> {
  const body = mediaKey ? { texto, media_key: mediaKey } : { texto };
  const data = await request<{ publicacion: Publicacion }>(configUrl("createPostUrl"), {
    method: "POST",
    body,
    auth: true,
  });
  return data.publicacion;
}

function requestUpload(file: File): Promise<UploadTicket> {
  return request(configUrl("uploadUrlUrl"), {
    method: "POST",
    body: { tipo: file.type, tamano: file.size },
    auth: true,
  });
}

// --- subida a S3 --------------------------------------------------------------

const S3_ERRORS: Record<string, string> = {
  EntityTooLarge: "El archivo supera el tamaño permitido.",
  EntityTooSmall: "El archivo está vacío.",
  AccessDenied: "S3 ha rechazado el archivo (tipo no permitido o permiso caducado).",
};

function s3ErrorMessage(xml: string): string {
  try {
    const doc = new DOMParser().parseFromString(xml, "application/xml");
    const code = doc.querySelector("Code")?.textContent ?? "";
    return S3_ERRORS[code] ?? "No se pudo subir el archivo.";
  } catch {
    return "No se pudo subir el archivo.";
  }
}

/** POST multipart a S3; usa XHR (y no fetch) para poder informar del progreso. */
function postToS3(
  ticket: UploadTicket,
  file: File,
  onProgress?: (fraction: number) => void,
): Promise<void> {
  const form = new FormData();
  for (const [name, value] of Object.entries(ticket.campos)) form.append(name, value);
  form.append("file", file); // Debe ser el último campo: S3 ignora los posteriores.

  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", ticket.url);
    xhr.upload.addEventListener("progress", (e) => {
      if (e.lengthComputable) onProgress?.(e.loaded / e.total);
    });
    xhr.addEventListener("load", () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve();
      else reject(new ApiError(xhr.status, "s3", s3ErrorMessage(xhr.responseText)));
    });
    xhr.addEventListener("error", () => reject(new ApiError(0, "red", NETWORK_ERROR)));
    xhr.send(form);
  });
}

/** Flujo completo de un adjunto: pide el POST prefirmado y sube el archivo. Devuelve la key. */
export async function uploadMedia(
  file: File,
  onProgress?: (fraction: number) => void,
): Promise<string> {
  const ticket = await requestUpload(file);
  await postToS3(ticket, file, onProgress);
  return ticket.key;
}
