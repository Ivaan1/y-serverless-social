// Formato de fechas al estilo del timeline: "ahora", "5 min", "3 h", "14 dic", "14 dic 2025".

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

const shortDate = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short" });
const longDate = new Intl.DateTimeFormat("es-ES", {
  day: "numeric",
  month: "short",
  year: "numeric",
});
const fullDate = new Intl.DateTimeFormat("es-ES", { dateStyle: "long", timeStyle: "short" });
const clock = new Intl.DateTimeFormat("es-ES", { timeStyle: "short" });

export function relativeTime(iso: string, now = new Date()): string {
  const date = new Date(iso);
  const diff = now.getTime() - date.getTime();
  if (diff < MINUTE) return "ahora";
  if (diff < HOUR) return `${Math.floor(diff / MINUTE)} min`;
  if (diff < DAY) return `${Math.floor(diff / HOUR)} h`;
  const fmt = date.getFullYear() === now.getFullYear() ? shortDate : longDate;
  return fmt.format(date).replace(".", "");
}

export function absoluteTime(iso: string): string {
  return fullDate.format(new Date(iso));
}

export function clockTime(iso: string): string {
  return clock.format(new Date(iso));
}
