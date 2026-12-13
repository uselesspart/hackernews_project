import { useSyncExternalStore } from "react";

import { english } from "./translations";

export type Language = "en" | "ru";
export const LANGUAGE_KEY = "language";
const DEFAULT_LANGUAGE: Language = "en";

export function readLanguage(): Language {
  try {
    const saved = localStorage.getItem(LANGUAGE_KEY);
    return saved === "ru" || saved === "en" ? saved : DEFAULT_LANGUAGE;
  } catch {
    return DEFAULT_LANGUAGE;
  }
}

let language = readLanguage();
const listeners = new Set<() => void>();

export const getLanguage = () => language;
export const getLocale = () => language === "ru" ? "ru-RU" : "en-US";

function updateDocument() {
  document.documentElement.lang = language;
  const description = document.querySelector('meta[name="description"]');
  description?.setAttribute("content", language === "ru"
    ? "Как на Hacker News обсуждают языки, базы данных, ИИ-модели и другие технологии: число статей, тональность комментариев, вовлечённость и связи."
    : "How Hacker News discusses languages, databases, AI models and other technologies: story counts, comment sentiment, engagement and connections.");
}

function changeLanguage(next: Language) {
  language = next;
  updateDocument();
  listeners.forEach((listener) => listener());
}

export function setLanguage(next: Language) {
  try {
    localStorage.setItem(LANGUAGE_KEY, next);
  } catch {
    // The selection still works when browser storage is unavailable.
  }
  changeLanguage(next);
}

function onStorage(event: StorageEvent) {
  if (event.key === LANGUAGE_KEY || event.key === null) changeLanguage(readLanguage());
}

function subscribe(listener: () => void) {
  if (!listeners.size) window.addEventListener("storage", onStorage);
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
    if (!listeners.size) window.removeEventListener("storage", onStorage);
  };
}

export function useLanguage() {
  const current = useSyncExternalStore(subscribe, getLanguage, getLanguage);
  return { language: current, setLanguage };
}

/** Translate a message or tagged template without changing its interpolated content. */
export function t(message: string): string;
export function t(message: TemplateStringsArray, ...values: unknown[]): string;
export function t(message: string | TemplateStringsArray, ...values: unknown[]): string {
  const key = typeof message === "string" ? message
    : message.reduce((result, part, index) => result + (index ? `{${index - 1}}` : "") + part, "");
  const translated = language === "en" ? english[key] ?? key : key;
  return typeof message === "string" ? translated
    : translated.replace(/\{(\d+)\}/g, (_, index: string) => String(values[Number(index)]));
}

updateDocument();
