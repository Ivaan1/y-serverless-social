// Compositor: valida en cliente (solo UX) y publica con upload-url → S3 → create-post.

import { createPost, uploadMedia } from "./api";
import { checkFile, MAX_POST_LENGTH } from "./media";

const WARN_AT = MAX_POST_LENGTH - 20;

interface ComposerOptions {
  onPublished: () => void | Promise<void>;
}

/** Longitud tal y como la cuenta el backend (puntos de código, sin espacios en los extremos). */
function postLength(text: string): number {
  return [...text.trim()].length;
}

export function initComposer({ onPublished }: ComposerOptions): void {
  const $ = <T extends HTMLElement>(sel: string) => document.querySelector<T>(sel)!;
  const form = $<HTMLFormElement>("#composer");
  const text = $<HTMLTextAreaElement>("#composer-text");
  const fileInput = $<HTMLInputElement>("#composer-file");
  const attach = $<HTMLButtonElement>("#composer-attach");
  const preview = $<HTMLDivElement>("#composer-preview");
  const remove = $<HTMLButtonElement>("#composer-remove");
  const progress = $<HTMLDivElement>("#composer-progress");
  const bar = progress.querySelector<HTMLDivElement>(".progress-bar")!;
  const errorBox = $<HTMLParagraphElement>("#composer-error");
  const counter = $<HTMLSpanElement>("#composer-counter");
  const submit = $<HTMLButtonElement>("#composer-submit");

  let file: File | null = null;
  let previewUrl: string | null = null;
  let busy = false;

  function showError(message: string): void {
    errorBox.textContent = message;
  }

  function autosize(): void {
    text.style.height = "auto";
    text.style.height = `${text.scrollHeight}px`;
  }

  function refresh(): void {
    const len = postLength(text.value);
    const remaining = MAX_POST_LENGTH - len;
    counter.textContent = len >= WARN_AT ? String(remaining) : "";
    counter.dataset.state = remaining < 0 ? "over" : len >= WARN_AT ? "warn" : "";
    submit.disabled = busy || len === 0 || remaining < 0;
    attach.disabled = busy;
    remove.disabled = busy;
    text.readOnly = busy;
  }

  function clearFile(): void {
    file = null;
    fileInput.value = "";
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
    preview.querySelector("img, video")?.remove();
    preview.hidden = true;
  }

  function setFile(selected: File): void {
    const problem = checkFile(selected);
    if (problem) {
      fileInput.value = "";
      showError(problem);
      return;
    }
    clearFile();
    showError("");
    file = selected;
    previewUrl = URL.createObjectURL(selected);

    const media = selected.type.startsWith("video/")
      ? Object.assign(document.createElement("video"), { controls: true, muted: true })
      : Object.assign(document.createElement("img"), { alt: "Vista previa del adjunto" });
    media.src = previewUrl;
    preview.append(media);
    preview.hidden = false;
  }

  function setProgress(fraction: number | null): void {
    progress.hidden = fraction === null;
    bar.style.transform = `scaleX(${fraction ?? 0})`;
  }

  text.addEventListener("input", () => {
    autosize();
    refresh();
  });
  attach.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => {
    const selected = fileInput.files?.[0];
    if (selected) setFile(selected);
  });
  remove.addEventListener("click", () => {
    clearFile();
    text.focus();
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    showError("");
    busy = true;
    refresh();

    try {
      let mediaKey: string | undefined;
      if (file) {
        submit.textContent = "Subiendo…";
        setProgress(0);
        mediaKey = await uploadMedia(file, setProgress);
      }
      submit.textContent = "Publicando…";
      await createPost(text.value.trim(), mediaKey);

      text.value = "";
      clearFile();
      autosize();
      await onPublished();
    } catch (err) {
      showError(err instanceof Error ? err.message : "No se pudo publicar.");
    } finally {
      busy = false;
      submit.textContent = "Publicar";
      setProgress(null);
      refresh();
    }
  });

  refresh();
}
