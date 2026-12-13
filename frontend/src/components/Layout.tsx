import { t as translate, useLanguage } from "../lib/i18n";
import { useEffect, useRef } from "react";
import { Link, NavLink, Outlet, ScrollRestoration, useLocation } from "react-router-dom";

import { useMeta } from "../api/queries";
import { endSentence, formatDate, formatPeriod } from "../lib/format";
import { useTheme } from "../lib/theme";
import { MonitorIcon, MoonIcon, SunIcon } from "./icons";
import styles from "./Layout.module.css";
import { SearchBox } from "./SearchBox";

export function Layout() {
  useLanguage();
  const location = useLocation();
  const isHome = location.pathname === "/";
  const mainRef = useRef<HTMLElement>(null);
  const prevPath = useRef(location.pathname);

  // После перехода по ссылке фокус и экранный диктор начинают с нового содержимого, а не со ссылки старой страницы.
  // Сравнение с прошлым путём, а не флаг «первый рендер»: StrictMode повторно запускает эффекты при монтировании
  useEffect(() => {
    if (prevPath.current === location.pathname) return;
    prevPath.current = location.pathname;
    mainRef.current?.focus({ preventScroll: true });
  }, [location.pathname]);

  // При прямой ссылке раздел может появиться только после загрузки данных.
  // Якорь имеет приоритет над сохранённой позицией: перед нажатием другой ссылки
  // пользователь мог прокрутить страницу к навигации, и история запомнила именно её.
  useEffect(() => {
    if (!location.hash) return;
    let id: string;
    try { id = decodeURIComponent(location.hash.slice(1)); } catch { return; }
    const existing = document.getElementById(id);
    if (existing) {
      existing.scrollIntoView({ block: "start" });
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
  }, [location.pathname, location.hash, location.key]);

  return (
    <div className={styles.shell}>
      <Link className={styles.skip} to={{ search: location.search, hash: "#main" }}
        onClick={() => mainRef.current?.focus({ preventScroll: true })}>{translate("К содержимому")}</Link>
      <header className={styles.header}>
        <div className={styles.headerInner}>
          <Link to="/" className={styles.brand} aria-label={translate("Технологии на Hacker News — на главную")}>
            <span className={styles.mark} aria-hidden="true">
              HN
            </span>
            <span className={styles.brandText}>{translate("технологии")}</span>
          </Link>
          <nav className={styles.navigation} aria-label={translate("Основная навигация")}>
            <NavLink to="/" end>{translate("Обзор")}</NavLink>
            <NavLink to="/explore">{translate("Карта")}</NavLink>
            <NavLink to="/compare">{translate("Сравнение")}</NavLink>
            <NavLink to="/methodology">{translate("Методология")}</NavLink>
          </nav>
          <div className={styles.headerSearch}>{!isHome && <SearchBox variant="compact" hotkey />}</div>
          <ThemeToggle />
          <LanguageToggle />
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

function LanguageToggle() {
  const { language, setLanguage } = useLanguage();
  return (
    <div className={styles.languageToggle} role="group" aria-label={translate("Язык интерфейса")}>
      <button type="button" lang="en" aria-label="English" aria-pressed={language === "en"}
        onClick={() => setLanguage("en")}>EN</button>
      <button type="button" lang="ru" aria-label="Русский" aria-pressed={language === "ru"}
        onClick={() => setLanguage("ru")}>RU</button>
    </div>
  );
}

function ThemeToggle() {
  useLanguage();
  const THEME_LABEL = { system: translate("как в системе"), light: translate("светлая"), dark: translate("тёмная") } as const;
  const { theme, cycle } = useTheme();
  const Icon = theme === "light" ? SunIcon : theme === "dark" ? MoonIcon : MonitorIcon;
  return (
    <button
      type="button"
      className={styles.iconButton}
      onClick={cycle}
      aria-label={translate`Тема: ${THEME_LABEL[theme]}. Переключить`}
      title={translate`Тема: ${THEME_LABEL[theme]}`}
    >
      <Icon className={styles.icon} />
    </button>
  );
}

function Footer() {
  useLanguage();
  const meta = useMeta().data;
  return (
    <footer className={styles.footer}>
      <div className={styles.footerInner}>
        <p><Link to="/methodology">{translate("Методология и ML")}</Link></p>
        {meta?.period_start && meta.period_end && (
          <p>
            {endSentence(
              translate`Данные: статьи и комментарии Hacker News за ${formatPeriod(meta.period_start, meta.period_end)}` +
                (meta.computed_at ? translate`, пересчитаны ${formatDate(meta.computed_at)}` : ""),
            )}
          </p>
        )}
        <p>{translate("Независимый проект, не связан с Hacker News и Y Combinator. Данные получены через")}{" "}
          <a href="https://github.com/HackerNews/API" rel="noopener noreferrer">{translate("открытый API Hacker News")}</a>
          .
        </p>
      </div>
    </footer>
  );
}
