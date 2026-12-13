import { t as translate, useLanguage } from "../lib/i18n";
import { useState } from "react";
import { Link } from "react-router-dom";

import { getJson } from "../api/client";
import { HumanEvaluation } from "../components/HumanEvaluation";
import type { components } from "../api/schema";
import { Note } from "../components/ui";
import { useDocumentTitle } from "../lib/hooks";
import { formatInt } from "../lib/format";
import styles from "./ExplorePage.module.css";

type LiveNeighbors = components["schemas"]["LiveNeighbors"];

export function MethodologyPage() {
  useLanguage();
  useDocumentTitle(translate("Методология и ML"));
  const [tech, setTech] = useState("rust");
  const [result, setResult] = useState<LiveNeighbors>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  async function infer() {
    setPending(true); setError(""); setResult(undefined);
    try { setResult(await getJson<LiveNeighbors>("/ml/neighbors", { tech, limit: 5 })); }
    catch { setError("Модель недоступна или технология отсутствует в её словаре. Проверьте конфигурацию сервера."); }
    finally { setPending(false); }
  }
  return <article className={styles.page}>
    <h1>{translate("Методология и ML")}</h1>
    <p>{translate("Сервис исследует исторические обсуждения Hacker News. Период и объём текущей базы указаны внизу страницы. Частота упоминаний отражает интерес аудитории HN; она не измеряет долю рынка.")}</p>
    <HumanEvaluation />
    <h2>{translate("Как получаются оценки")}</h2>
    <dl>
      <dt>{translate("Распознавание технологий")}</dt><dd>{translate("Словарь и регулярные выражения по заголовкам. Это правила, без обучения.")}</dd>
      <dt>{translate("Семантические соседи")}</dt><dd>{translate("Word2Vec skip-gram обучен на заголовках и отдельно на комментариях. Векторы: 50 измерений, seed 42, 20 эпох. Косинусная близость сравнивает контексты; t-SNE служит только для визуализации. Соседи редких слов менее устойчивы.")}</dd>
      <dt>{translate("Тональность")}</dt><dd>{translate("VADER оценивает весь комментарий и отдельно предложения с названием технологии. Код и цитаты исключаются. Это словарный метод; сарказм и перенос тона остаются источниками ошибок. Порог достаточного объёма не является доказательством точности.")}</dd>
      <dt>{translate("Вовлечённость")}</dt><dd>{translate("Отрицательно-биномиальная регрессия NB2 объясняет число комментариев. IRR — отношение ожидаемых чисел комментариев при учёте признаков модели. Интервалы 95 % относятся к отдельным коэффициентам; q-value учитывает множественные проверки BH. Наблюдаемая связь не устанавливает причинность.")}</dd>
      <dt>{translate("Недельный прогноз")}</dt><dd>{translate("Доля статей с технологией среди всех живых статей с заголовком. Только полные недели UTC. Сравниваются последнее значение, среднее, лаг и Ridge. Метод выбирается на validation, затем фиксируется до test. Признаки — предыдущие доли; семантические соседи в этот прогноз не входят. Короткая история ограничивает выводы.")}</dd>
    </dl>
    <Note>{translate("Человеческая проверка выполнена на подтверждённой части заданий; её результаты приведены выше. Остальные задания и прежние AI-метки в человеческую оценку не включены. Диагностические пары Word2Vec не заменяют проверку релевантности человеком.")}</Note>
    <h2>{translate("Вычисление моделью на сервере")}</h2>
    <p>{translate("Сервер вычислит косинусную близость по векторам Word2Vec непосредственно для этого запроса.")}</p>
    <form className={styles.choices} onSubmit={(event) => { event.preventDefault(); void infer(); }}>
      <label>{translate("Технология")}<select aria-label={translate("Технология")} value={tech} disabled={pending} onChange={(event) => { setTech(event.target.value); setResult(undefined); }}>
        {[["rust", "Rust"], ["python", "Python"], ["postgresql", "PostgreSQL"], ["linux", "Linux"]].map(([key, name]) =>
          <option key={key} value={key}>{name}</option>)}
      </select></label>
      <button type="submit" disabled={pending}>{pending ? translate("Вычисляем…") : translate("Вычислить соседей")}</button>
    </form>
    <div aria-live="polite">
      {error && <Note>{translate(error)}</Note>}
      {result && <><p>{translate("Модель: ")}{result.vector_size}{translate(" измерений, словарь ")}{formatInt(result.vocabulary)}{translate(" слов. Расчёт: ")}{result.elapsed_ms.toFixed(1)}{translate(" мс.")}</p>
        <ol>{result.neighbors.map((n) => <li key={n.key}><Link to={`/tech/${n.key}`}>{n.name}</Link>
          {" — "}{n.similarity.toFixed(3)}{n.reliable ? "" : translate(" · редкое слово, оценка неустойчива")}</li>)}</ol>
        <p>{translate("Употреблений в обучении: ")}{result.neighbors.map((n) => `${n.name}: ${n.occurrences ?? translate("неизвестно")}`).join("; ")}{translate(". Порог 30 — предупреждение об объёме, а не проверка качества.")}</p></>}
    </div>
  </article>;
}
