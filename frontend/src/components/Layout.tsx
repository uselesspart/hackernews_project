import { useEffect, useRef } from "react";
import { Link, NavLink, Outlet, ScrollRestoration, useLocation } from "react-router-dom";

import { useMeta } from "../api/queries";
import { endSentence, formatDate, formatPeriod } from "../lib/format";
import { useTheme } from "../lib/theme";
import { MonitorIcon, MoonIcon, SunIcon } from "./icons";
import styles from "./Layout.module.css";
import { SearchBox } from "./SearchBox";

const THEME_LABEL = { system: "как в системе", light: "светлая", dark: "тёмная" } as const;

export function Layout() {
  const location = useLocation();
  const isHome = location.pathname === "/";
  const mainRef = useRef<HTMLElement>(null);
  const prevPath = useRef(location.pathname);
  const initialLocationKey = useRef(location.key);

  // После перехода по ссылке фокус и экранный диктор начинают с нового содержимого, а не со ссылки старой страницы.
  // Сравнение с прошлым путём, а не флаг «первый рендер»: StrictMode повторно запускает эффекты при монтировании
  useEffect(() => {
    if (prevPath.current === location.pathname) return;
    prevPath.current = location.pathname;
    mainRef.current?.focus({ preventScroll: true });
  }, [location.pathname]);

  // При прямой ссылке раздел может появиться только после загрузки данных.
  // Уже существующие цели и восстановление истории обрабатывает ScrollRestoration.
  useEffect(() => {
    if (!location.hash) return;
    let id: string;
    try { id = decodeURIComponent(location.hash.slice(1)); } catch { return; }
    const existing = document.getElementById(id);
    if (existing) {
      // При перезагрузке history.state может содержать позицию от предыдущего
      // открытия. Входящая ссылка с разделом должна иметь приоритет над ней.
      if (location.key === initialLocationKey.current) existing.scrollIntoView({ block: "start" });
      return;
    }
    const observer = new MutationObserver(() => {
      const target = document.getElementById(id);
      if (target) {
        target.scrollIntoView({ block: "start" });
        observer.disconnect();
      }
    });
    observer.observe(mainRef.current ?? document.body, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [location.pathname, location.hash]);

  return (
    <div className={styles.shell}>
      <Link className={styles.skip} to={{ search: location.search, hash: "#main" }}
        onClick={() => mainRef.current?.focus({ preventScroll: true })}>
        К содержимому
      </Link>
      <header className={styles.header}>
        <div className={styles.headerInner}>
          <Link to="/" className={styles.brand} aria-label="Технологии на Hacker News — на главную">
            <span className={styles.mark} aria-hidden="true">
              HN
            </span>
            <span className={styles.brandText}>технологии</span>
          </Link>
          <nav className={styles.navigation} aria-label="Основная навигация">
            <NavLink to="/" end>Обзор</NavLink>
            <NavLink to="/explore">Карта</NavLink>
            <NavLink to="/compare">Сравнение</NavLink>
            <NavLink to="/methodology">Методология</NavLink>
          </nav>
          <div className={styles.headerSearch}>{!isHome && <SearchBox variant="compact" hotkey />}</div>
          <ThemeToggle />
        </div>
      </header>
      <main id="main" ref={mainRef} tabIndex={-1} className={styles.main}>
        <Outlet />
      </main>
      <Footer />
      <ScrollRestoration />
    </div>
  );
}

function ThemeToggle() {
  const { theme, cycle } = useTheme();
  const Icon = theme === "light" ? SunIcon : theme === "dark" ? MoonIcon : MonitorIcon;
  return (
    <button
      type="button"
      className={styles.iconButton}
      onClick={cycle}
      aria-label={`Тема: ${THEME_LABEL[theme]}. Переключить`}
      title={`Тема: ${THEME_LABEL[theme]}`}
    >
      <Icon className={styles.icon} />
    </button>
  );
}

function Footer() {
  const meta = useMeta().data;
  return (
    <footer className={styles.footer}>
      <div className={styles.footerInner}>
        <p><Link to="/methodology">Методология и ML</Link>{" · "}
          <a href="https://github.com/uselesspart/hackernews_project">Код проекта</a></p>
        {meta?.period_start && meta.period_end && (
          <p>
            {endSentence(
              `Данные: статьи и комментарии Hacker News за ${formatPeriod(meta.period_start, meta.period_end)}` +
                (meta.computed_at ? `, пересчитаны ${formatDate(meta.computed_at)}` : ""),
            )}
          </p>
        )}
        <p>
          Независимый проект, не связан с Hacker News и Y Combinator. Данные получены через{" "}
          <a href="https://github.com/HackerNews/API" rel="noopener noreferrer">
            открытый API Hacker News
          </a>
          .
        </p>
      </div>
    </footer>
  );
}
