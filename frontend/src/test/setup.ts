import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { setLanguage } from "../lib/i18n";

// jsdom has no viewport; React Router's scroll restoration still invokes this method.
window.scrollTo = vi.fn();

afterEach(() => cleanup());

// Existing fixtures and assertions cover the Russian interface explicitly.
beforeEach(() => setLanguage("ru"));

// В Node 18 Request (undici) не принимает AbortSignal из jsdom, а data router React Router
// создаёт Request при каждой навигации. Сигнал навигации в тестах не нужен — убираем его.
const NodeRequest = globalThis.Request;
globalThis.Request = class extends NodeRequest {
  constructor(input: RequestInfo | URL, init?: RequestInit) {
    const { signal: _signal, ...rest } = init ?? {};
    super(input, rest);
  }
} as typeof Request;
