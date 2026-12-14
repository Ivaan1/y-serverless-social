// Listado "Mis publicaciones": render seguro (textContent) y paginación por cursor.

import { getPosts, type Publicacion } from "./api";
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

  fillAvatar(article, usuario.username);
  field(article, "name").textContent = usuario.username;
  field(article, "handle").textContent = `@${usuario.username}`;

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

export interface FeedElements {
  list: HTMLElement;
  template: HTMLTemplateElement;
  status: HTMLElement;
  empty: HTMLElement;
  error: HTMLElement;
  errorText: HTMLElement;
  retry: HTMLButtonElement;
  more: HTMLButtonElement;
}

export function createFeed(els: FeedElements, usuario: Usuario) {
  let cursor: string | null = null;
  let loading = false;

  function setState(state: "loading" | "ready" | "error"): void {
    els.status.hidden = state !== "loading";
    els.error.hidden = state !== "error";
  }

  async function load(reset: boolean): Promise<void> {
    if (loading) return;
    loading = true;
    els.more.disabled = true;
    if (reset) {
      cursor = null;
      setState("loading");
    } else {
      els.more.textContent = "Cargando…";
    }

    try {
      const page = await getPosts(cursor);
      const nodes = page.publicaciones.map((p) => renderPost(els.template, p, usuario));
      if (reset) els.list.replaceChildren(...nodes);
      else els.list.append(...nodes);

      cursor = page.siguiente_cursor;
      els.empty.hidden = els.list.childElementCount > 0;
      els.more.hidden = cursor === null;
      setState("ready");
    } catch (err) {
      els.errorText.textContent =
        err instanceof Error ? err.message : "No se pudieron cargar las publicaciones.";
      setState("error");
    } finally {
      loading = false;
      els.more.disabled = false;
      els.more.textContent = "Mostrar más";
    }
  }

  els.more.addEventListener("click", () => void load(false));
  els.retry.addEventListener("click", () => void load(els.list.childElementCount === 0));

  return {
    reload: () => load(true),
  };
}
