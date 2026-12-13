import { t as translate, useLanguage } from "../lib/i18n";
import { useQuery } from "@tanstack/react-query";

import { getJson } from "../api/client";
import type { components } from "../api/schema";
import { formatDate, formatShare } from "../lib/format";
import { Note } from "./ui";
import styles from "./HumanEvaluation.module.css";

type Report = components["schemas"]["HumanEvaluation"];

export function HumanEvaluation() {
  useLanguage();
  const query = useQuery({ queryKey: ["human-evaluation"],
    queryFn: ({ signal }) => getJson<Report>("/evaluation", {}, signal), staleTime: 10 * 60_000 });
  const report = query.data;
  if (query.isPending) return <p role="status">{translate("Загружаем результаты человеческой проверки…")}</p>;
  if (query.isError) return <Note>{translate("Не удалось загрузить результаты проверки. ")}<button type="button" onClick={() => void query.refetch()}>{translate("Повторить загрузку")}</button></Note>;
  if (!report || report.status !== "available") return <Note>{translate("Результаты человеческой проверки ещё не подключены.")}</Note>;
  const whole = report.sentiment?.label_comment, aspect = report.sentiment?.label_tech;
  const dictionary = report.dictionary?.titles_holdout;
  const neighbors = report.neighbors;
  const methods = [["vader_calibrated", translate("VADER после калибровки")], ["vader_original", translate("VADER до калибровки")],
    ["tfidf_svm", "TF-IDF + SVM"], ["neutral", translate("Всегда нейтральный")]] as const;
  const interval = whole?.test.vader_calibrated?.macro_f1_ci95 ?? [];
  const [lower, upper] = interval;
  return <section id="human-evaluation" className={styles.section} aria-labelledby="human-evaluation-title">
    <h2 id="human-evaluation-title">{translate("Проверка на человеческой разметке")}</h2>
    <p>{translate("Подтверждённые ответы одного разметчика. Неразмеченные задания исключены; AI-ответы в эти результаты не входят.")}</p>
    <div className={styles.tableWrap}><table>
      <caption>{translate("Объём независимой проверки")}</caption>
      <thead><tr><th scope="col">{translate("Набор")}</th><th scope="col">{translate("Завершено")}</th><th scope="col">{translate("Всего заданий")}</th></tr></thead>
      <tbody>{([["titles_dev", translate("Рабочие заголовки")], ["titles_holdout", translate("Контрольные заголовки")],
        ["comments", translate("Короткие комментарии")], ["neighbors", translate("Пары технологий")], ["long", translate("Длинные комментарии")]] as const).map(([key, name]) =>
          <tr key={key}><th scope="row">{name}</th><td>{report.progress?.[key]?.completed ?? 0}</td><td>{report.progress?.[key]?.total ?? 0}</td></tr>)}</tbody>
    </table></div>
    {dictionary && <div className={styles.block}><h3>{translate("Распознавание технологий в заголовках")}</h3>
      <p>{translate("Контроль: ")}{dictionary.n}{translate(" заголовков; версия словаря зафиксирована до проверки.")}</p>
      <dl className={styles.metrics}>
        <div><dt>Precision</dt><dd>{dictionary.micro.precision.toFixed(3)}</dd></div>
        <div><dt>Recall</dt><dd>{dictionary.micro.recall.toFixed(3)}</dd></div>
        <div><dt>Micro-F1</dt><dd>{dictionary.micro.f1.toFixed(3)}</dd></div>
        <div><dt>{translate("Полное совпадение")}</dt><dd>{formatShare(dictionary.exact_match)}</dd></div>
      </dl>
      <p>{translate("Верных упоминаний: ")}{dictionary.micro.tp}{translate("; лишних: ")}{dictionary.micro.fp}{translate("; пропущенных: ")}{dictionary.micro.fn}{translate(". Полное совпадение включает заголовки без технологий и не заменяет F1.")}</p>
    </div>}
    {whole && aspect && <div className={styles.block}><h3>{translate("Тональность комментариев")}</h3>
      <p>{translate("Общий тон: ")}{whole.counts.train} train / {whole.counts.validation} validation / {whole.counts.test}{translate(" test. Статьи между частями не пересекаются. Пороги VADER и параметр SVM выбирались по validation.")}</p>
      <div className={styles.tableWrap}><table>
        <caption>{translate("Test macro-F1 по трём классам")}</caption>
        <thead><tr><th scope="col">{translate("Метод")}</th><th scope="col">{translate("Общий тон · ")}{whole.counts.test}</th><th scope="col">{translate("Отношение к технологии · ")}{aspect.counts.test}</th></tr></thead>
        <tbody>{methods.map(([key, name]) => <tr key={key}><th scope="row">{name}</th>
          <td>{whole.test[key]?.macro_f1.toFixed(3) ?? "—"}</td><td>{aspect.test[key]?.macro_f1.toFixed(3) ?? "—"}</td></tr>)}</tbody>
      </table></div>
      {lower != null && upper != null && <p>{translate("95 % bootstrap-интервал macro-F1 общего тона: ")}{lower.toFixed(3)}–{upper.toFixed(3)}{translate("; пересэмплированы целые статьи. Это предварительная оценка на небольшой части данных.")}</p>}
      <Note>{translate("В тесте общего тона только ")}{whole.classes.test?.["-1"] ?? 0}{translate(" отрицательных и ")}{whole.classes.test?.["1"] ?? 0}{translate(" положительных примеров. Аспектный VADER не обошёл нейтральный baseline на этом тесте; его результаты в профиле — экспериментальный сигнал.")}</Note>
      <p>{translate("Пороги, выбранные по разметке: общий тон ")}{report.production?.whole_threshold}{translate("; аспект ")}{report.production?.aspect_threshold}{translate(". Сравнение с прежним порогом 0,12 показано отдельно. Test не использовался для выбора рабочих порогов.")}</p>
    </div>}
    {neighbors && <div className={styles.block}><h3>{translate("Проверка предыдущей модели Word2Vec")}</h3>
      <p>{translate("Оценка относится к модели до обновления корпуса. Для новой модели отдельная человеческая проверка ещё не проводилась.")}</p>
      <p>{translate("Проверено ")}{neighbors.reviewed}{translate(" пар для ")}{neighbors.queries}{translate(" технологий: релевантных ")}{neighbors.relevant}{translate(", нерелевантных ")}{neighbors.irrelevant}{translate(", неясных ")}{neighbors.unknown}.</p>
      <p>{translate("Среди определённых ответов релевантны ")}{neighbors.relevant}/{neighbors.judged}
        {neighbors.relevance_on_judged != null ? ` (${formatShare(neighbors.relevance_on_judged)})` : ""}{translate(". Это оценка размеченных пар, её нельзя переносить на весь каталог.")}</p>
    </div>}
    <p className={styles.foot}>{translate("Срез: ")}{report.computed_at ? formatDate(report.computed_at) : "—"}{translate(". Повторная независимая разметка и согласие между разметчиками пока не оценены.")}</p>
  </section>;
}
