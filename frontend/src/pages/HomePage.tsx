import { t as translate, useLanguage } from "../lib/i18n";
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
  useLanguage();
  useDocumentTitle(null);
  return (
    <>
      <div className={styles.hero}>
        <div className={styles.intro}>
        <h1 className={styles.title}>{translate("Как Hacker News")}<br />{translate("говорит о технологиях")}</h1>
        <p className={styles.lead}>{translate("Найдите язык, базу данных, ИИ-модель или инструмент — покажем, сколько о нём пишут, с чем его связывают и каким тоном говорят в комментариях.")}</p>
        <div className={styles.search}>
          <SearchBox variant="hero" hotkey />
        </div>
        <p className={styles.paths}><Link to="/explore">{translate("Карта и категории →")}</Link><Link to="/compare">{translate("Сравнить технологии →")}</Link></p>
        <p className={styles.paths}><Link to="/methodology#human-evaluation">{translate("Результаты человеческой проверки →")}</Link></p>
        </div>
        <ContextAtlas />
      </div>
      <DatasetLine />
      <TopTechs />
    </>
  );
}

function DatasetLine() {
  useLanguage();
  const { data } = useMeta();
  if (!data) return <p className={styles.dataset}>&nbsp;</p>;
  const { stories, comments, period_start: start, period_end: end } = data;
  const days = start && end ? spanDays(start, end) : 0;
  return (
    <div className={styles.datasetWrap}>
      <p className={styles.dataset}>
        {endSentence(
          translate`В выборке ${countLabel(stories, STORIES)} и ${countLabel(comments, COMMENTS)}` +
            (start && end ? translate` за ${formatPeriod(start, end)}` : ""),
        )}
      </p>
      {start && end && days < SHORT_SPAN_DAYS && (
        <Note tone="lowdata">{translate("Выборка пока короткая — ")}{countLabel(Math.max(1, Math.round(days)), DAYS)}{translate(". Цифры предварительные: у большинства технологий мало статей, и мы помечаем такие оценки как ненадёжные.")}</Note>
      )}
    </div>
  );
}

function TopTechs() {
  useLanguage();
  const [sort, setSort] = useState<TechSort>("stories");
  const query = useTechList(sort, 1);
  const [all, setAll] = useState(false);
  const showSkeleton = useDelayedFlag(query.isPending);

  let body;
  if (query.isError) {
    body = (
      <ErrorState level={3} title={translate("Не удалось загрузить список")} onRetry={() => void query.refetch()}>
        <p>{translate("Сервер с данными не ответил. Проверьте соединение и попробуйте ещё раз.")}</p>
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
    body = <Note>{translate("Данных пока нет: пайплайн ещё не загрузил статьи. Поиск по каталогу технологий работает.")}</Note>;
  } else {
    const eligible = query.data.filter((t) => sort === "irr" ? t.irr.reliable : sort === "sentiment" ? t.sentiment.reliable : true);
    const techs = all ? eligible : eligible.slice(0, TOP_N);
    body = (
      <>
        <BarList
          label={translate("Рейтинг технологий")}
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
              {all ? translate("Свернуть") : translate`Показать все (${query.data.length})`}
            </Button>
          </div>
        )}
      </>
    );
  }

  return (
    <Section id="top" title={translate("Рейтинги технологий")} lead={translate("Сравнение в пределах одной исторической выборки.")}
      aside={<label className={styles.sort}>{translate("Показатель ")}<select aria-label={translate("Показатель")} value={sort} onChange={(event) => { setSort(event.target.value as TechSort); setAll(false); }}>
        <option value="stories">{translate("Число статей")}</option><option value="comments">{translate("Число комментариев")}</option>
        <option value="sentiment">{translate("Общий тон")}</option><option value="irr">{translate("Вовлечённость IRR")}</option>
      </select></label>}>
      {sort === "sentiment" && <Note>{translate("Индекс от −1 до +1. Длина полосы соответствует (индекс + 1) / 2. Показаны оценки минимум по 30 комментариям. Это не рейтинг качества технологий.")}</Note>}
      {sort === "irr" && <Note>{translate("Показаны только доступные оценки регрессии. Связь не является причинной; отметка q < 0,05 учитывает множественные проверки.")}</Note>}
      {body}
    </Section>
  );
}
