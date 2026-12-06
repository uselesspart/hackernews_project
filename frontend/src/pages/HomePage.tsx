import { useState } from "react";
import { Link } from "react-router-dom";

import { useMeta, useTechList } from "../api/queries";
import type { TechSort } from "../api/types";
import { BarList } from "../components/charts";
import { ContextAtlas } from "../components/ContextAtlas";
import { SearchBox } from "../components/SearchBox";
import { Button, ErrorState, Note, Section, Skeleton } from "../components/ui";
import { COMMENTS, countLabel, DAYS, endSentence, formatPeriod, spanDays, STORIES } from "../lib/format";
import { useDelayedFlag, useDocumentTitle } from "../lib/hooks";
import styles from "./HomePage.module.css";

const TOP_N = 10;
// Короче 4 недель динамика и тренды неинформативны (тот же порог, что у блока «Динамика»)
const SHORT_SPAN_DAYS = 28;

export function HomePage() {
  useDocumentTitle(null);
  return (
    <>
      <div className={styles.hero}>
        <div className={styles.intro}>
        <h1 className={styles.title}>Как Hacker News<br />говорит о технологиях</h1>
        <p className={styles.lead}>
          Найдите язык, базу данных, ИИ-модель или инструмент — покажем, сколько о нём пишут, с чем его
          связывают и каким тоном говорят в комментариях.
        </p>
        <div className={styles.search}>
          <SearchBox variant="hero" hotkey />
        </div>
        <p className={styles.paths}><Link to="/explore">Карта и категории →</Link><Link to="/compare">Сравнить технологии →</Link></p>
        <p className={styles.paths}><Link to="/methodology#human-evaluation">Результаты человеческой проверки →</Link></p>
        </div>
        <ContextAtlas />
      </div>
      <DatasetLine />
      <TopTechs />
    </>
  );
}

function DatasetLine() {
  const { data } = useMeta();
  if (!data) return <p className={styles.dataset}>&nbsp;</p>;
  const { stories, comments, period_start: start, period_end: end } = data;
  const days = start && end ? spanDays(start, end) : 0;
  return (
    <div className={styles.datasetWrap}>
      <p className={styles.dataset}>
        {endSentence(
          `В выборке ${countLabel(stories, STORIES)} и ${countLabel(comments, COMMENTS)}` +
            (start && end ? ` за ${formatPeriod(start, end)}` : ""),
        )}
      </p>
      {start && end && days < SHORT_SPAN_DAYS && (
        <Note tone="lowdata">
          Выборка пока короткая — {countLabel(Math.max(1, Math.round(days)), DAYS)}. Цифры предварительные: у
          большинства технологий мало статей, и мы помечаем такие оценки как ненадёжные.
        </Note>
      )}
    </div>
  );
}

function TopTechs() {
  const [sort, setSort] = useState<TechSort>("stories");
  const query = useTechList(sort, 1);
  const [all, setAll] = useState(false);
  const showSkeleton = useDelayedFlag(query.isPending);

  let body;
  if (query.isError) {
    body = (
      <ErrorState level={3} title="Не удалось загрузить список" onRetry={() => void query.refetch()}>
        <p>Сервер с данными не ответил. Проверьте соединение и попробуйте ещё раз.</p>
      </ErrorState>
    );
  } else if (query.isPending) {
    body = showSkeleton ? (
      <div className={styles.skeletons}>
        {Array.from({ length: TOP_N }, (_, i) => (
          <Skeleton key={i} height={28} />
        ))}
      </div>
    ) : null;
  } else if (query.data.length === 0) {
    body = <Note>Данных пока нет: пайплайн ещё не загрузил статьи. Поиск по каталогу технологий работает.</Note>;
  } else {
    const eligible = query.data.filter((t) => sort === "irr" ? t.irr.reliable : sort === "sentiment" ? t.sentiment.reliable : true);
    const techs = all ? eligible : eligible.slice(0, TOP_N);
    body = (
      <>
        <BarList
          label="Рейтинг технологий"
          items={techs.map((t) => ({
            key: t.key,
            label: t.name,
            value: sort === "comments" ? t.comments : sort === "irr" ? t.irr.value ?? 0 :
              sort === "sentiment" ? ((t.sentiment.index ?? 0) + 1) / 2 : t.stories,
            valueText: sort === "irr" ? `×${t.irr.value?.toFixed(2)}${t.irr.significant_adjusted ? " · q < 0,05" : ""}` :
              sort === "sentiment" ? t.sentiment.index?.toFixed(2) : undefined,
            to: `/tech/${t.key}`,
          }))}
        />
        {query.data.length > TOP_N && (
          <div>
            <Button onClick={() => setAll((v) => !v)}>
              {all ? "Свернуть" : `Показать все (${query.data.length})`}
            </Button>
          </div>
        )}
      </>
    );
  }

  return (
    <Section id="top" title="Рейтинги технологий" lead="Сравнение в пределах одной исторической выборки."
      aside={<label className={styles.sort}>Показатель <select aria-label="Показатель" value={sort} onChange={(event) => { setSort(event.target.value as TechSort); setAll(false); }}>
        <option value="stories">Число статей</option><option value="comments">Число комментариев</option>
        <option value="sentiment">Общий тон</option><option value="irr">Вовлечённость IRR</option>
      </select></label>}>
      {sort === "sentiment" && <Note>Индекс от −1 до +1. Длина полосы соответствует (индекс + 1) / 2.
        Показаны оценки минимум по 30 комментариям. Это не рейтинг качества технологий.</Note>}
      {sort === "irr" && <Note>Показаны только доступные оценки регрессии. Связь не является причинной;
        отметка q &lt; 0,05 учитывает множественные проверки.</Note>}
      {body}
    </Section>
  );
}
