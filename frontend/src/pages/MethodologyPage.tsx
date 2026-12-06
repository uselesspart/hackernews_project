import { useState } from "react";
import { Link } from "react-router-dom";

import { getJson } from "../api/client";
import { HumanEvaluation } from "../components/HumanEvaluation";
import type { components } from "../api/schema";
import { Note } from "../components/ui";
import { useDocumentTitle } from "../lib/hooks";
import styles from "./ExplorePage.module.css";

type LiveNeighbors = components["schemas"]["LiveNeighbors"];

export function MethodologyPage() {
  useDocumentTitle("Методология и ML");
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
    <h1>Методология и ML</h1>
    <p>Сервис исследует исторические обсуждения Hacker News. Период и объём текущей базы указаны внизу страницы.
      Частота упоминаний отражает интерес аудитории HN; она не измеряет долю рынка.</p>
    <HumanEvaluation />
    <h2>Как получаются оценки</h2>
    <dl>
      <dt>Распознавание технологий</dt><dd>Словарь и регулярные выражения по заголовкам. Это правила, без обучения.</dd>
      <dt>Семантические соседи</dt><dd>Word2Vec skip-gram обучен на заголовках и отдельно на комментариях.
        Векторы: 50 измерений, seed 42, 20 эпох. Косинусная близость сравнивает контексты;
        t-SNE служит только для визуализации. Соседи редких слов менее устойчивы.</dd>
      <dt>Тональность</dt><dd>VADER оценивает весь комментарий и отдельно предложения с названием технологии.
        Код и цитаты исключаются. Это словарный метод; сарказм и перенос тона остаются источниками ошибок.
        Порог достаточного объёма не является доказательством точности.</dd>
      <dt>Вовлечённость</dt><dd>Отрицательно-биномиальная регрессия NB2 объясняет число комментариев.
        IRR — отношение ожидаемых чисел комментариев при учёте признаков модели.
        Интервалы 95 % относятся к отдельным коэффициентам; q-value учитывает множественные проверки BH.
        Наблюдаемая связь не устанавливает причинность.</dd>
      <dt>Недельный прогноз</dt><dd>Доля статей с технологией среди всех живых статей с заголовком.
        Только полные недели UTC. Сравниваются последнее значение, среднее, лаг и Ridge.
        Метод выбирается на validation, затем фиксируется до test. Признаки — предыдущие доли;
        семантические соседи в этот прогноз не входят. Короткая история ограничивает выводы.</dd>
    </dl>
    <Note>Человеческая проверка выполнена на подтверждённой части заданий; её результаты приведены выше.
      Остальные задания и прежние AI-метки в человеческую оценку не включены.
      Диагностические пары Word2Vec не заменяют проверку релевантности человеком.</Note>
    <h2>Вычисление моделью на сервере</h2>
    <p>Сервер вычислит косинусную близость по векторам Word2Vec непосредственно для этого запроса.</p>
    <form className={styles.choices} onSubmit={(event) => { event.preventDefault(); void infer(); }}>
      <label>Технология<select aria-label="Технология" value={tech} disabled={pending} onChange={(event) => { setTech(event.target.value); setResult(undefined); }}>
        {[["rust", "Rust"], ["python", "Python"], ["postgresql", "PostgreSQL"], ["linux", "Linux"]].map(([key, name]) =>
          <option key={key} value={key}>{name}</option>)}
      </select></label>
      <button type="submit" disabled={pending}>{pending ? "Вычисляем…" : "Вычислить соседей"}</button>
    </form>
    <div aria-live="polite">
      {error && <Note>{error}</Note>}
      {result && <><p>Модель: {result.vector_size} измерений, словарь {result.vocabulary.toLocaleString("ru-RU")} слов.
        Расчёт: {result.elapsed_ms.toFixed(1)} мс.</p>
        <ol>{result.neighbors.map((n) => <li key={n.key}><Link to={`/tech/${n.key}`}>{n.name}</Link>
          {" — "}{n.similarity.toFixed(3)}{n.reliable ? "" : " · редкое слово, оценка неустойчива"}</li>)}</ol>
        <p>Употреблений в обучении: {result.neighbors.map((n) => `${n.name}: ${n.occurrences ?? "неизвестно"}`).join("; ")}.
          Порог 30 — предупреждение об объёме, а не проверка качества.</p></>}
    </div>
    <p><a href="https://github.com/uselesspart/hackernews_project">Репозиторий проекта</a></p>
  </article>;
}
