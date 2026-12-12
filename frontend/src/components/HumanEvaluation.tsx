import { useQuery } from "@tanstack/react-query";

import { getJson } from "../api/client";
import type { components } from "../api/schema";
import { formatShare } from "../lib/format";
import { Note } from "./ui";
import styles from "./HumanEvaluation.module.css";

type Report = components["schemas"]["HumanEvaluation"];

export function HumanEvaluation() {
  const query = useQuery({ queryKey: ["human-evaluation"],
    queryFn: ({ signal }) => getJson<Report>("/evaluation", {}, signal), staleTime: 10 * 60_000 });
  const report = query.data;
  if (query.isPending) return <p role="status">Загружаем результаты человеческой проверки…</p>;
  if (query.isError) return <Note>Не удалось загрузить результаты проверки. <button type="button" onClick={() => void query.refetch()}>Повторить загрузку</button></Note>;
  if (!report || report.status !== "available") return <Note>Результаты человеческой проверки ещё не подключены.</Note>;
  const whole = report.sentiment?.label_comment, aspect = report.sentiment?.label_tech;
  const dictionary = report.dictionary?.titles_holdout;
  const neighbors = report.neighbors;
  const methods = [["vader_calibrated", "VADER после калибровки"], ["vader_original", "VADER до калибровки"],
    ["tfidf_svm", "TF-IDF + SVM"], ["neutral", "Всегда нейтральный"]] as const;
  const interval = whole?.test.vader_calibrated?.macro_f1_ci95 ?? [];
  const [lower, upper] = interval;
  return <section id="human-evaluation" className={styles.section} aria-labelledby="human-evaluation-title">
    <h2 id="human-evaluation-title">Проверка на человеческой разметке</h2>
    <p>Подтверждённые ответы одного разметчика. Неразмеченные задания исключены; AI-ответы в эти результаты не входят.</p>
    <div className={styles.tableWrap}><table>
      <caption>Объём независимой проверки</caption>
      <thead><tr><th scope="col">Набор</th><th scope="col">Завершено</th><th scope="col">Всего заданий</th></tr></thead>
      <tbody>{([["titles_dev", "Рабочие заголовки"], ["titles_holdout", "Контрольные заголовки"],
        ["comments", "Короткие комментарии"], ["neighbors", "Пары технологий"], ["long", "Длинные комментарии"]] as const).map(([key, name]) =>
          <tr key={key}><th scope="row">{name}</th><td>{report.progress?.[key]?.completed ?? 0}</td><td>{report.progress?.[key]?.total ?? 0}</td></tr>)}</tbody>
    </table></div>
    {dictionary && <div className={styles.block}><h3>Распознавание технологий в заголовках</h3>
      <p>Контроль: {dictionary.n} заголовков; версия словаря зафиксирована до проверки.</p>
      <dl className={styles.metrics}>
        <div><dt>Precision</dt><dd>{dictionary.micro.precision.toFixed(3)}</dd></div>
        <div><dt>Recall</dt><dd>{dictionary.micro.recall.toFixed(3)}</dd></div>
        <div><dt>Micro-F1</dt><dd>{dictionary.micro.f1.toFixed(3)}</dd></div>
        <div><dt>Полное совпадение</dt><dd>{formatShare(dictionary.exact_match)}</dd></div>
      </dl>
      <p>Верных упоминаний: {dictionary.micro.tp}; лишних: {dictionary.micro.fp}; пропущенных: {dictionary.micro.fn}.
        Полное совпадение включает заголовки без технологий и не заменяет F1.</p>
    </div>}
    {whole && aspect && <div className={styles.block}><h3>Тональность комментариев</h3>
      <p>Общий тон: {whole.counts.train} train / {whole.counts.validation} validation / {whole.counts.test} test.
        Статьи между частями не пересекаются. Пороги VADER и параметр SVM выбирались по validation.</p>
      <div className={styles.tableWrap}><table>
        <caption>Test macro-F1 по трём классам</caption>
        <thead><tr><th scope="col">Метод</th><th scope="col">Общий тон · {whole.counts.test}</th><th scope="col">Отношение к технологии · {aspect.counts.test}</th></tr></thead>
        <tbody>{methods.map(([key, name]) => <tr key={key}><th scope="row">{name}</th>
          <td>{whole.test[key]?.macro_f1.toFixed(3) ?? "—"}</td><td>{aspect.test[key]?.macro_f1.toFixed(3) ?? "—"}</td></tr>)}</tbody>
      </table></div>
      {lower != null && upper != null && <p>95 % bootstrap-интервал macro-F1 общего тона: {lower.toFixed(3)}–{upper.toFixed(3)};
        пересэмплированы целые статьи. Это предварительная оценка на небольшой части данных.</p>}
      <Note>В тесте общего тона только {whole.classes.test?.["-1"] ?? 0} отрицательных и {whole.classes.test?.["1"] ?? 0} положительных примеров.
        Аспектный VADER не обошёл нейтральный baseline на этом тесте; его результаты в профиле — экспериментальный сигнал.</Note>
      <p>Пороги, выбранные по разметке: общий тон {report.production?.whole_threshold}; аспект {report.production?.aspect_threshold}.
        Сравнение с прежним порогом 0,12 показано отдельно. Test не использовался для выбора рабочих порогов.</p>
    </div>}
    {neighbors && <div className={styles.block}><h3>Проверка предыдущей модели Word2Vec</h3>
      <p>Оценка относится к модели до обновления корпуса. Для новой модели отдельная человеческая проверка ещё не проводилась.</p>
      <p>Проверено {neighbors.reviewed} пар для {neighbors.queries} технологий: релевантных {neighbors.relevant},
        нерелевантных {neighbors.irrelevant}, неясных {neighbors.unknown}.</p>
      <p>Среди определённых ответов релевантны {neighbors.relevant}/{neighbors.judged}
        {neighbors.relevance_on_judged != null ? ` (${formatShare(neighbors.relevance_on_judged)})` : ""}.
        Это оценка размеченных пар, её нельзя переносить на весь каталог.</p>
    </div>}
    <p className={styles.foot}>Срез: {report.computed_at ? new Date(report.computed_at).toLocaleDateString("ru-RU") : "—"}.
      Повторная независимая разметка и согласие между разметчиками пока не оценены.</p>
  </section>;
}
