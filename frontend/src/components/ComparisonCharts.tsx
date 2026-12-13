import { t as translate, useLanguage } from "../lib/i18n";
import { useQueries } from "@tanstack/react-query";
import { getJson } from "../api/client";
import type { TechProfile, Timeline } from "../api/types";
import { SentimentBar } from "./charts";
import styles from "../pages/ExplorePage.module.css";

const COLORS = ["var(--data-bar)", "var(--accent)", "var(--text-muted)"];

export function ComparisonCharts({ profiles }: { profiles: TechProfile[] }) {
  useLanguage();
  const queries = useQueries({ queries: profiles.map((profile) => ({
    queryKey: ["timeline", profile.key, "week"],
    queryFn: ({ signal }: { signal: AbortSignal }) => getJson<Timeline>(`/techs/${encodeURIComponent(profile.key)}/timeline`, { bucket: "week" }, signal),
    staleTime: 10 * 60_000,
  })) });
  const periods = [...new Set(queries.flatMap((query) => query.data?.points.map((point) => point.period) ?? []))].sort();
  const series = profiles.map((profile, index) => ({ profile,
    counts: new Map(queries[index]?.data?.points.map((point) => [point.period, point.stories]) ?? []),
    color: COLORS[index % COLORS.length],
  }));
  const max = Math.max(1, ...series.flatMap((item) => [...item.counts.values()]));
  const x = (index: number) => 55 + index * 710 / Math.max(1, periods.length - 1);
  const y = (value: number) => 240 - value / max * 200;
  return <>
    <h2>{translate("Динамика на общей шкале")}</h2>
    {queries.some((query) => query.isError) && <p role="status">{translate("Не удалось загрузить часть динамики.")}</p>}
    {queries.some((query) => query.isPending) ? <p>{translate("Загружаем динамику…")}</p> : periods.length > 0 && <>
      <svg className={styles.map} viewBox="0 0 800 290" role="img" aria-label={translate("Число статей по неделям на общей шкале")}>
        {[0, max / 2, max].map((value) => <g key={value}>
          <line x1="55" x2="765" y1={y(value)} y2={y(value)} />
          <text x="5" y={y(value) + 4}>{Math.round(value)}</text>
        </g>)}
        {series.map((item, index) => <polyline key={item.profile.key} fill="none" stroke={item.color} strokeWidth="3"
          strokeDasharray={index === 0 ? undefined : index === 1 ? "9 4" : "3 4"}
          points={periods.map((period, i) => `${x(i)},${y(item.counts.get(period) ?? 0)}`).join(" ")} />)}
        <text x="55" y="280">{periods[0]}</text><text x="670" y="280">{periods[periods.length - 1]}</text>
      </svg>
      <p>{series.map((item, index) => translate`${item.profile.name}: ${index === 0 ? translate("сплошная") : index === 1 ? translate("штриховая") : translate("пунктирная")} линия`).join("; ")}.</p>
      <details className={styles.tableWrap}><summary>{translate("Таблица динамики")}</summary><table>
        <thead><tr><th scope="col">{translate("Неделя UTC")}</th>{profiles.map((p) => <th scope="col" key={p.key}>{p.name}</th>)}</tr></thead>
        <tbody>{periods.map((period) => <tr key={period}><th scope="row">{period}</th>
          {series.map((item) => <td key={item.profile.key}>{item.counts.get(period) ?? 0}</td>)}</tr>)}</tbody>
      </table></details>
      <p>{translate("Крайние недели могут быть неполными. Здесь показаны числа статей; прогноз использует доли только полных недель.")}</p>
    </>}
    <h2>{translate("Распределение общего тона")}</h2>
    {profiles.map((profile) => <div key={profile.key}><h3>{profile.name}</h3>
      {profile.sentiment.reliable && profile.sentiment.pos_share != null && profile.sentiment.neu_share != null && profile.sentiment.neg_share != null
        ? <SentimentBar pos={profile.sentiment.pos_share} neu={profile.sentiment.neu_share} neg={profile.sentiment.neg_share} />
        : <p>{translate("Недостаточно данных.")}</p>}</div>)}
  </>;
}
