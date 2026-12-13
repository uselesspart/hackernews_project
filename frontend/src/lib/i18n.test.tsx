import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { mockApi, renderRoute } from "../test/render";
import { COMMENTS, countLabel, DAYS, formatDate, formatDecimal, STORIES } from "./format";
import { getLanguage, readLanguage, setLanguage, t } from "./i18n";

describe("interface language", () => {
  it("switches the current page, search and document title, and remembers the selection", async () => {
    mockApi();
    renderRoute("/");
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "English" }));

    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("How Hacker News");
    expect(screen.getByRole("combobox", { name: "Find a technology" })).toBeVisible();
    expect(document.documentElement.lang).toBe("en");
    expect(document.title).toBe("Technologies on Hacker News");
    expect(localStorage.getItem("language")).toBe("en");
    expect(readLanguage()).toBe("en");
    expect(screen.getByRole("button", { name: "English" })).toHaveAttribute("aria-pressed", "true");

    await user.click(screen.getByRole("button", { name: "Русский" }));
    expect(screen.getByRole("combobox", { name: "Найти технологию" })).toBeVisible();
    expect(document.documentElement.lang).toBe("ru");
    expect(document.title).toBe("Технологии на Hacker News");
    expect(readLanguage()).toBe("ru");
  });

  it("preserves search input, story order and the route while translating a profile", async () => {
    mockApi();
    const { router } = renderRoute("/tech/rust");
    const user = userEvent.setup();
    await screen.findByRole("heading", { level: 1, name: "Rust" });
    await user.click(screen.getByRole("radio", { name: "Сначала новые" }));
    await user.type(screen.getByRole("combobox"), "golang");
    await user.click(screen.getByRole("button", { name: "English" }));

    expect(screen.getByRole("combobox", { name: "Find a technology" })).toHaveValue("golang");
    expect(screen.getByRole("radio", { name: "Newest first" })).toBeChecked();
    expect(router.state.location.pathname).toBe("/tech/rust");
    expect(document.title).toBe("Rust — technologies on Hacker News");
    expect(screen.getByText("Programming language")).toBeVisible();
    expect(screen.getByRole("heading", { name: "Interest forecast" })).toBeVisible();
  });

  it("uses English number, date and plural rules, including 21 stories", () => {
    setLanguage("en");
    expect([0, 1, 2, 21].map((n) => countLabel(n, STORIES))).toEqual([
      "0 stories", "1 story", "2 stories", "21 stories",
    ]);
    expect(countLabel(1, COMMENTS)).toBe("1 comment");
    expect(countLabel(2, DAYS)).toBe("2 days");
    expect(formatDecimal(1234.5)).toBe("1,234.5");
    expect(formatDate("2024-04-11T00:00:00")).toBe("April 11, 2024");
    setLanguage("ru");
    expect(countLabel(21, STORIES)).toBe("21 статья");
    expect(formatDecimal(1.5)).toBe("1,5");
  });

  it("keeps interpolated names intact and can reorder template values", () => {
    setLanguage("en");
    const name = "Rust {0}";
    expect(t`Когда говорят о ${name}`).toBe("When discussing Rust {0}");
    expect(t`, из них ${"Rust"} прямо называют в ${"2 comments"}`)
      .toBe("; of these, 2 comments explicitly name Rust");
  });

  it("uses English for missing or unsupported saved values and works without storage", () => {
    localStorage.removeItem("language");
    expect(readLanguage()).toBe("en");
    localStorage.setItem("language", "fr");
    expect(readLanguage()).toBe("en");
    const get = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("Unavailable"); });
    const set = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("Unavailable"); });
    try {
      expect(readLanguage()).toBe("en");
      expect(() => setLanguage("ru")).not.toThrow();
      expect(getLanguage()).toBe("ru");
      expect(document.documentElement.lang).toBe("ru");
    } finally {
      get.mockRestore();
      set.mockRestore();
    }
  });

  it("updates a mounted page when another tab changes the saved language", async () => {
    mockApi();
    renderRoute("/");
    act(() => {
      localStorage.setItem("language", "en");
      window.dispatchEvent(new StorageEvent("storage", { key: "language", newValue: "en" }));
    });
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Find a technology" })).toBeVisible());
    expect(document.documentElement.lang).toBe("en");
  });
});
