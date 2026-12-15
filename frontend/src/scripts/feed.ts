// Listados de publicaciones: render seguro (textContent) y paginación por cursor.

import type { PaginaPublicaciones, Publicacion } from "./api";
import { isSafeMediaUrl } from "./media";
import { absoluteTime, relativeTime } from "./format";
import type { Usuario } from "./session";

/**
 * Opciones de render. ``actions`` es el punto de extensión para la futura barra de
 * acciones (me gusta, respuestas…): hoy no se usa, así que no se pinta nada.
 */
export interface RenderOptions {
  actions?: (post: Publicacion) => HTMLElement;
}

export function fillAvatar(root: ParentNode, username: string): void {
  for (const el of root.querySelectorAll<HTMLElement>("[data-avatar]")) {
    el.textContent = username.charAt(0);
  }
}

function field<T extends HTMLElement>(root: ParentNode, name: string): T {
  return root.querySelector<T>(`[data-field="${name}"]`)!;
}

function renderMedia(container: HTMLElement, post: Publicacion): void {
  if (!isSafeMediaUrl(post.media_url) || !post.media_tipo) return;

  let el: HTMLImageElement | HTMLVideoElement;
  if (post.media_tipo.startsWith("video/")) {
    const video = document.createElement("video");
    video.controls = true;
    video.preload = "metadata";
    video.playsInline = true;
    el = video;
  } else {
    const img = document.createElement("img");
    img.alt = "Imagen adjunta";
    img.loading = "lazy";
    img.decoding = "async";
    el = img;
  }
  // La URL prefirmada caduca a los 5 min: si falla la carga, se ofrece recargar.
  el.addEventListener("error", () => {
    const msg = document.createElement("p");
    msg.className = "post-media-expired";
    msg.textContent = "El enlace del adjunto ha caducado. Recarga la página para verlo.";
    container.replaceChildren(msg);
  });
  el.src = post.media_url;
  container.append(el);
  container.hidden = false;
}

export function renderPost(
  template: HTMLTemplateElement,
  post: Publicacion,
  usuario: Usuario,
  options: RenderOptions = {},
): HTMLElement {
  const fragment = template.content.cloneNode(true) as DocumentFragment;
  const article = fragment.querySelector<HTMLElement>("article")!;

  // get-feed indica el autor; en get-posts todas son del usuario de la sesión.
  const autor = post.autor?.username ?? usuario.username;
  fillAvatar(article, autor);
  field(article, "name").textContent = autor;
  field(article, "handle").textContent = `@${autor}`;

  const time = field<HTMLTimeElement>(article, "time");
  time.dateTime = post.creado_en;
  time.textContent = relativeTime(post.creado_en);
  time.title = absoluteTime(post.creado_en);

  field(article, "text").textContent = post.texto;
  renderMedia(field(article, "media"), post);

  if (options.actions) {
    article.querySelector(".post-body")!.append(options.actions(post));
  }
  return article;
}

// --- controlador del listado ------------------------------------------------

/** Origen de las publicaciones de una pestaña (get-posts o get-feed) y su estado vacío. */
export interface FeedSource {
  load: (cursor: string | null) => Promise<PaginaPublicaciones>;
  emptyTitle: string;
  emptyText: string;
}

export interface FeedElements {
  list: HTMLElement;
  template: HTMLTemplateElement;
  status: HTMLElement;
  empty: HTMLElement;
  emptyTitle: HTMLElement;
  emptyText: HTMLElement;
  error: HTMLElement;
  errorText: HTMLElement;
  retry: HTMLButtonElement;
  more: HTMLButtonElement;
}

export function createFeed(els: FeedElements, usuario: Usuario, initial: FeedSource) {
  let source = initial;
  let cursor: string | null = null;
  let loading = false;
  // Cada recarga abre una "generación": se descartan las respuestas de una anterior
  // (p. ej. al cambiar de pestaña mientras la otra aún estaba cargando).
  let generation = 0;

  function setState(state: "loading" | "ready" | "error"): void {
    els.status.hidden = state !== "loading";
    els.error.hidden = state !== "error";
    if (state !== "ready") els.empty.hidden = true;
  }

  async function load(reset: boolean): Promise<void> {
    if (loading && !reset) return;
    const gen = reset ? ++generation : generation;
    loading = true;
    els.more.disabled = true;
    if (reset) {
      cursor = null;
      setState("loading");
    } else {
      els.more.textContent = "Cargando…";
    }

    try {
      const page = await source.load(cursor);
      if (gen !== generation) return;
      const nodes = page.publicaciones.map((p) => renderPost(els.template, p, usuario));
      if (reset) els.list.replaceChildren(...nodes);
      else els.list.append(...nodes);

      cursor = page.siguiente_cursor;
      els.emptyTitle.textContent = source.emptyTitle;
      els.emptyText.textContent = source.emptyText;
      els.empty.hidden = els.list.childElementCount > 0;
      els.more.hidden = cursor === null;
      setState("ready");
    } catch (err) {
      if (gen !== generation) return;
      els.errorText.textContent =
        err instanceof Error ? err.message : "No se pudieron cargar las publicaciones.";
      setState("error");
    } finally {
      if (gen === generation) {
        loading = false;
        els.more.disabled = false;
        els.more.textContent = "Mostrar más";
      }
    }
  }

  els.more.addEventListener("click", () => void load(false));
  els.retry.addEventListener("click", () => void load(els.list.childElementCount === 0));

  return {
    reload: () => load(true),
    /** Cambia de pestaña: vacía el listado y carga la primera página de ``next``. */
    setSource(next: FeedSource): Promise<void> {
      source = next;
      els.list.replaceChildren();
      els.more.hidden = true;
      return load(true);
    },
  };
}
