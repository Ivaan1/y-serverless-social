// Sesión en sessionStorage: se pierde al cerrar la pestaña y nunca va en la URL.

export interface Usuario {
  id: number;
  username: string;
}

interface StoredSession {
  token: string;
  usuario: Usuario;
}

const KEY = "y.session";

export function saveSession(token: string, usuario: Usuario): void {
  sessionStorage.setItem(KEY, JSON.stringify({ token, usuario } satisfies StoredSession));
}

export function getSession(): StoredSession | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (!raw) return null;
    const data = JSON.parse(raw) as Partial<StoredSession>;
    if (typeof data.token !== "string" || !data.usuario) return null;
    return data as StoredSession;
  } catch {
    return null;
  }
}

export function clearSession(): void {
  sessionStorage.removeItem(KEY);
}

/** Cierra la sesión local y vuelve al login (``motivo`` se muestra allí). */
export function goToLogin(motivo?: "expirada"): never {
  clearSession();
  window.location.replace(motivo ? `/login/?motivo=${motivo}` : "/login/");
  throw new Error("Redirigiendo al login");
}
