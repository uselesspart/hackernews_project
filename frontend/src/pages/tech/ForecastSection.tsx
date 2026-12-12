import { useTechForecast } from "../../api/queries";
import type { Forecast } from "../../api/types";
import { Note, Section } from "../../components/ui";
import { formatDate, formatInt, formatPeriod, plural } from "../../lib/format";
import styles from "./ForecastSection.module.css";

const percent = (value: number) => value > 0 && value < .0001 ? "меньше 0,01 %" :
  new Intl.NumberFormat("ru-RU", { style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value);
const number = (value: number, precision = 1) => new Intl.NumberFormat("ru-RU", { maximumFractionDigits: precision }).format(value);
const errorPerThousand = (value: number) => value > 0 && value < .00005 ? "меньше 0,1" : number(value * 1000);
const daysFrom = (value: string, days: number) => new Date(Date.parse(value) + days * 86_400_000).toISOString();
const modelName = (model: string | null | undefined) => model?.startsWith("ridge") ? "линейная регрессия Ridge" :
  model === "last" ? "доля последней недели" : model === "mean4" ? "среднее за четыре недели" :
  model === "lag4" ? "доля четыре недели назад" : null;

export function ForecastSection({ techKey, techName }: { techKey: string; techName?: string }) {
  const query = useTechForecast(techKey);
  return (
    <Section id="forecast" title="Прогноз интереса" lead="Какую долю статей Hacker News может занять технология на следующей неделе.">
      {query.isError ? <Note>Не удалось загрузить прогноз.</Note> : query.isPending ?
        <p role="status">Загружаем прогноз…</p> : <ForecastResult forecast={query.data} techName={techName} />}
    </Section>
  );
}

export function ForecastResult({ forecast: f, techName }: { forecast: Forecast; techName?: string }) {
  if (f.status === "not_computed") return <Note>Прогноз ещё не рассчитан.</Note>;
  if (f.status !== "available" || f.share == null || !f.target_week || !f.data_through) {
    return <Note tone="lowdata">Пока недостаточно истории для прогноза. Нужно не меньше 16 полных недель и 30 упоминаний в обучающей части.
      Сейчас: {f.weeks} {plural(f.weeks, ["неделя", "недели", "недель"])} и {formatInt(f.mentions)} упоминаний за весь период.</Note>;
  }
  const archived = Date.parse(f.target_week) + 7 * 86_400_000 < Date.now();
  const perThousand = f.share > 0 && f.share < .001 ? "меньше одной из 1 000 статей" :
    `около ${formatInt(Math.round(f.share * 1000))} из 1 000 статей`;
  const hasErrors = f.test_mae != null && f.baseline_mae != null;
  const improvement = hasErrors && f.baseline_mae! > 0 ? (1 - f.test_mae! / f.baseline_mae!) * 100 : null;
  const equalErrors = hasErrors && Math.abs(f.test_mae! - f.baseline_mae!) < 1e-12;
  const hasRange = f.uncertainty?.status === "experimental" && f.uncertainty.low != null && f.uncertainty.high != null;
  const method = modelName(f.model);
  return (
    <div className={styles.result}>
      <p className={styles.period}>Неделя {formatPeriod(f.target_week, daysFrom(f.target_week, 6))}</p>
      {archived && <Note>Исторический прогноз по данным на {formatDate(f.data_through)}. Он не описывает текущий интерес.</Note>}
      <p className={styles.answer}>Прогноз для {techName ?? "этой технологии"}: <strong>{perThousand}</strong>.</p>
      <p className={styles.explanation}>Это доля упоминаний в заголовках, а не число пользователей или оценка качества технологии.</p>
      <dl className={styles.comparison}>
        {f.last_share != null && <div><dt>Последняя полная неделя</dt><dd>{percent(f.last_share)}</dd>
          <dd className={styles.date}>{formatPeriod(daysFrom(f.data_through, -6), f.data_through)}</dd></div>}
        <div><dt>Прогноз на следующую неделю</dt><dd>{percent(f.share)}</dd>
          <dd className={styles.date}>{formatPeriod(f.target_week, daysFrom(f.target_week, 6))}</dd></div>
      </dl>
      {f.model === "last" && <p>Выбран простой способ: повторить долю прошлой недели. Поэтому прогноз совпадает с последним наблюдением.</p>}
      {hasErrors && <div className={styles.quality}>
        <h3>Как прогноз показал себя на проверке</h3>
        <p>Сравнили с простым вариантом «как на прошлой неделе» на {f.test_weeks} {plural(f.test_weeks, ["неделе", "неделях", "неделях"])},
          которые не использовали для выбора метода.</p>
        <div className={styles.tableWrap}><table>
          <caption>Средняя ошибка в пересчёте на 1 000 статей — меньше лучше</caption>
          <thead><tr><th scope="col">Способ</th><th scope="col">Ошибка, статей из 1 000</th></tr></thead>
          <tbody><tr><th scope="row">Выбранный прогноз</th><td>{errorPerThousand(f.test_mae!)}</td></tr>
            <tr><th scope="row">Как на прошлой неделе</th><td>{errorPerThousand(f.baseline_mae!)}</td></tr></tbody>
        </table></div>
        <p>{equalErrors ? "На этом тесте оба способа дали одинаковую ошибку." :
          improvement != null && improvement > 0 ? `На этом тесте ошибка выбранного прогноза примерно на ${number(improvement)} % меньше.` :
            "На этом тесте выбранный прогноз не оказался точнее простого варианта."}</p>
      </div>}
      <Note>Это предварительная оценка{f.test_weeks ? `: проверка охватывает только ${f.test_weeks} ${plural(f.test_weeks, ["неделю", "недели", "недель"])}` : " на короткой истории"}.
        {!hasRange && " Истории пока недостаточно, чтобы построить надёжный диапазон прогноза."}</Note>
      {hasRange && <p>Экспериментальный диапазон: {percent(f.uncertainty!.low!)}–{percent(f.uncertainty!.high!)}.
        Его покрытие на независимом периоде ещё не проверено.</p>}
      <details className={styles.details}>
        <summary>Как рассчитан прогноз</summary>
        <p>Данные по {formatDate(f.data_through)}{method ? `. Метод: ${method}` : ""}.
          Способ выбрали по ошибке на предыдущих неделях, затем проверили на последующих.
          Модель использует прошлые доли упоминаний и оценивает одну неделю вперёд.</p>
        {hasErrors && <p>Средняя абсолютная ошибка (MAE): {number(100 * f.test_mae!, 3)} процентного пункта у выбранного прогноза
          и {number(100 * f.baseline_mae!, 3)} у простого варианта.</p>}
        <p>Для калибровки диапазона 90 % нужно минимум 9 прошлых ошибок после выбора метода.
          Даже при достаточном объёме временная зависимость не позволяет гарантировать покрытие.</p>
      </details>
    </div>
  );
}
