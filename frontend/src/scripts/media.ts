// Reglas de adjuntos en el cliente. Solo son ayuda de UX: la validación real
// la hacen upload-url, la política del POST prefirmado de S3 y create-post.

const MIB = 1024 * 1024;

export const MAX_POST_LENGTH = 1000;

export const MEDIA_LIMITS: Record<string, number> = {
  "image/jpeg": 10 * MIB,
  "image/png": 10 * MIB,
  "image/webp": 10 * MIB,
  "video/mp4": 50 * MIB,
};

export const ACCEPT = Object.keys(MEDIA_LIMITS).join(",");

/** Devuelve el motivo por el que el archivo no se admite, o ``null`` si es válido. */
export function checkFile(file: File): string | null {
  const max = MEDIA_LIMITS[file.type];
  if (max === undefined) return "Solo se admiten imágenes JPEG, PNG o WebP y vídeos MP4.";
  if (file.size === 0) return "El archivo está vacío.";
  if (file.size > max) {
    const tipo = file.type.startsWith("video/") ? "vídeo" : "imagen";
    return `El ${tipo} supera el máximo de ${max / MIB} MiB.`;
  }
  return null;
}

/** Solo se cargan adjuntos servidos por HTTPS (las URLs prefirmadas de S3). */
export function isSafeMediaUrl(url: string | null): url is string {
  if (!url) return false;
  try {
    return new URL(url).protocol === "https:";
  } catch {
    return false;
  }
}
