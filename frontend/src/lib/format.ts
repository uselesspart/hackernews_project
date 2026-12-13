import { getLanguage, t } from "./i18n";

function createFormatters(locale: string) {
  const intFmt = new Intl.NumberFormat(locale);
  const decFmt = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });
  const pctFmt = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 });
  const pctFineFmt = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 });
  const signedFmt = new Intl.NumberFormat(locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
    signDisplay: "exceptZero",
  });
  const pluralRules = new Intl.PluralRules(locale);

  // Даты API хранятся в UTC: сохраняем день независимо от часового пояса браузера.
  const dateFmt = new Intl.DateTimeFormat(locale, { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  const shortDateFmt = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const monthFmt = new Intl.DateTimeFormat(locale, { month: "short", year: "numeric", timeZone: "UTC" });
  const dayMonthFmt = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", timeZone: "UTC" });
  return { intFmt, decFmt, pctFmt, pctFineFmt, signedFmt, dateFmt, shortDateFmt, monthFmt, dayMonthFmt, pluralRules };
}

const formats = { ru: createFormatters("ru-RU"), en: createFormatters("en-US") };
const current = () => formats[getLanguage()];

export const formatInt = (n: number) => current().intFmt.format(n);
export const formatDecimal = (n: number) => current().decFmt.format(n);
export const formatSigned = (n: number) => current().signedFmt.format(n);

/** Доля 0..1 → «9 %»; мелкие доли — с десятыми, чтобы не превращаться в «0 %». */
export function formatShare(share: number): string {
  return share > 0 && share < 0.095 ? current().pctFineFmt.format(share) : current().pctFmt.format(share);
}

/** Склонение: plural(5, ["статья", "статьи", "статей"]) → «статей». */
export function plural(n: number, forms: readonly [one: string, few: string, many: string]): string {
  if (getLanguage() === "en") return t(n === 1 ? forms[0] : forms[2]);
  if (!Number.isInteger(n)) return forms[1];
  const rule = current().pluralRules.select(n);
  return rule === "one" ? forms[0] : rule === "few" ? forms[1] : forms[2];
}

export const countLabel = (n: number, forms: readonly [string, string, string]) => `${formatInt(n)} ${plural(n, forms)}`;

export const STORIES = ["статья", "статьи", "статей"] as const;
export const COMMENTS = ["комментарий", "комментария", "комментариев"] as const;
export const REMARKS = ["реплика", "реплики", "реплик"] as const;
/** Предложный падеж: «в 1 комментарии», «в 13 комментариях». */
export const COMMENTS_IN = ["комментарии", "комментариях", "комментариях"] as const;
export const DAYS = ["день", "дня", "дней"] as const;

export function parseApiDate(value: string): Date {
  return new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`);
}

export const formatDate = (value: string) => current().dateFmt.format(parseApiDate(value));
export const formatShortDate = (value: string) => current().shortDateFmt.format(parseApiDate(value));
export const formatMonth = (value: string) => current().monthFmt.format(parseApiDate(value));
export const formatDayMonth = (value: string) => current().dayMonthFmt.format(parseApiDate(value));

/** Точка в конце предложения, если строка уже не кончается на «г.» и т. п. */
export const endSentence = (s: string) => (s.endsWith(".") ? s : `${s}.`);

/** «11–13 апреля 2024 г.» */
export function formatPeriod(start: string, end: string): string {
  return current().dateFmt.formatRange(parseApiDate(start), parseApiDate(end));
}

export function spanDays(start: string, end: string): number {
  return (parseApiDate(end).getTime() - parseApiDate(start).getTime()) / 86_400_000;
}

/** IRR → «в 1,8 раза» / «в 3 раза» / «в 5 раз». */
export function timesLabel(ratio: number): string {
  const rounded = Math.round(ratio * 10) / 10;
  if (getLanguage() === "en") return current().decFmt.format(rounded);
  const word = Number.isInteger(rounded) ? plural(rounded, ["раз", "раза", "раз"]) : "раза";
  return `в ${current().decFmt.format(rounded)} ${word}`;
}

export function hostOf(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return null;
  }
}
