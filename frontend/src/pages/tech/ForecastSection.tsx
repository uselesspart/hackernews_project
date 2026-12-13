import { getLocale, t as translate, useLanguage } from "../../lib/i18n";
import { useTechForecast } from "../../api/queries";
import type { Forecast } from "../../api/types";
import { Note, Section } from "../../components/ui";
import { formatDate, formatInt, formatPeriod, plural } from "../../lib/format";
import styles from "./ForecastSection.module.css";

const percent = (value: number) => value > 0 && value < .0001 ? translate("меньше 0,01 %") :
  new Intl.NumberFormat(getLocale(), { style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value);
const number = (value: number, precision = 1) => new Intl.NumberFormat(getLocale(), { maximumFractionDigits: precision }).format(value);
const errorPerThousand = (value: number) => value > 0 && value < .00005 ? translate("меньше 0,1") : number(value * 1000);
const daysFrom = (value: string, days: number) => new Date(Date.parse(value) + days * 86_400_000).toISOString();
const modelName = (model: string | null | undefined) => model?.startsWith("ridge") ? translate("линейная регрессия Ridge") :
  model === "last" ? translate("доля последней недели") : model === "mean4" ? translate("среднее за четыре недели") :
  model === "lag4" ? translate("доля четыре недели назад") : null;

export function ForecastSection({ techKey, techName }: { techKey: string; techName?: string }) {
  useLanguage();
  const query = useTechForecast(techKey);
  return (
    <Section id="forecast" title={translate("Прогноз интереса")} lead={translate("Какую долю статей Hacker News может занять технология на следующей неделе.")}>
      {query.isError ? <Note>{translate("Не удалось загрузить прогноз.")}</Note> : query.isPending ?
        <p role="status">{translate("Загружаем прогноз…")}</p> : <ForecastResult forecast={query.data} techName={techName} />}
    </Section>
  );
}

export function ForecastResult({ forecast: f, techName }: { forecast: Forecast; techName?: string }) {
  useLanguage();
  if (f.status === "not_computed") return <Note>{translate("Прогноз ещё не рассчитан.")}</Note>;
  if (f.status !== "available" || f.share == null || !f.target_week || !f.data_through) {
    return <Note tone="lowdata">{translate("Пока недостаточно истории для прогноза. Нужно не меньше 16 полных недель и 30 упоминаний в обучающей части. Сейчас: ")}{f.weeks} {plural(f.weeks, [translate("неделя"), translate("недели"), translate("недель")])}{translate(" и ")}{formatInt(f.mentions)}{translate(" упоминаний за весь период.")}</Note>;
  }
  const archived = Date.parse(f.target_week) + 7 * 86_400_000 < Date.now();
  const perThousand = f.share > 0 && f.share < .001 ? translate("меньше одной из 1 000 статей") :
    translate`около ${formatInt(Math.round(f.share * 1000))} из 1 000 статей`;
  const hasErrors = f.test_mae != null && f.baseline_mae != null;
  const improvement = hasErrors && f.baseline_mae! > 0 ? (1 - f.test_mae! / f.baseline_mae!) * 100 : null;
  const equalErrors = hasErrors && Math.abs(f.test_mae! - f.baseline_mae!) < 1e-12;
  const hasRange = f.uncertainty?.status === "experimental" && f.uncertainty.low != null && f.uncertainty.high != null;
  const method = modelName(f.model);
  return (
    <div className={styles.result}>
      <p className={styles.period}>{translate("Неделя ")}{formatPeriod(f.target_week, daysFrom(f.target_week, 6))}</p>
      {archived && <Note>{translate("Исторический прогноз по данным на ")}{formatDate(f.data_through)}{translate(". Он не описывает текущий интерес.")}</Note>}
      <p className={styles.answer}>{translate("Прогноз для ")}{techName ?? translate("этой технологии")}: <strong>{perThousand}</strong>.</p>
      <p className={styles.explanation}>{translate("Это доля упоминаний в заголовках, а не число пользователей или оценка качества технологии.")}</p>
      <dl className={styles.comparison}>
        {f.last_share != null && <div><dt>{translate("Последняя полная неделя")}</dt><dd>{percent(f.last_share)}</dd>
          <dd className={styles.date}>{formatPeriod(daysFrom(f.data_through, -6), f.data_through)}</dd></div>}
        <div><dt>{translate("Прогноз на следующую неделю")}</dt><dd>{percent(f.share)}</dd>
          <dd className={styles.date}>{formatPeriod(f.target_week, daysFrom(f.target_week, 6))}</dd></div>
      </dl>
      {f.model === "last" && <p>{translate("Выбран простой способ: повторить долю прошлой недели. Поэтому прогноз совпадает с последним наблюдением.")}</p>}
      {hasErrors && <div className={styles.quality}>
        <h3>{translate("Как прогноз показал себя на проверке")}</h3>
        <p>{translate("Сравнили с простым вариантом «как на прошлой неделе» на ")}{f.test_weeks} {plural(f.test_weeks, [translate("неделе"), translate("неделях"), translate("неделях")])}{translate(", которые не использовали для выбора метода.")}</p>
        <div className={styles.tableWrap}><table>
          <caption>{translate("Средняя ошибка в пересчёте на 1 000 статей — меньше лучше")}</caption>
          <thead><tr><th scope="col">{translate("Способ")}</th><th scope="col">{translate("Ошибка, статей из 1 000")}</th></tr></thead>
          <tbody><tr><th scope="row">{translate("Выбранный прогноз")}</th><td>{errorPerThousand(f.test_mae!)}</td></tr>
            <tr><th scope="row">{translate("Как на прошлой неделе")}</th><td>{errorPerThousand(f.baseline_mae!)}</td></tr></tbody>
        </table></div>
        <p>{equalErrors ? translate("На этом тесте оба способа дали одинаковую ошибку.") :
          improvement != null && improvement > 0 ? translate`На этом тесте ошибка выбранного прогноза примерно на ${number(improvement)} % меньше.` :
            translate("На этом тесте выбранный прогноз не оказался точнее простого варианта.")}</p>
      </div>}
      <Note>{translate("Это предварительная оценка")}{f.test_weeks ? translate`: проверка охватывает только ${f.test_weeks} ${plural(f.test_weeks, [translate("неделю"), translate("недели"), translate("недель")])}` : translate(" на короткой истории")}.
        {!hasRange && translate(" Истории пока недостаточно, чтобы построить надёжный диапазон прогноза.")}</Note>
      {hasRange && <p>{translate("Экспериментальный диапазон: ")}{percent(f.uncertainty!.low!)}–{percent(f.uncertainty!.high!)}{translate(". Его покрытие на независимом периоде ещё не проверено.")}</p>}
      <details className={styles.details}>
        <summary>{translate("Как рассчитан прогноз")}</summary>
        <p>{translate("Данные по ")}{formatDate(f.data_through)}{method ? translate`. Метод: ${method}` : ""}{translate(". Способ выбрали по ошибке на предыдущих неделях, затем проверили на последующих. Модель использует прошлые доли упоминаний и оценивает одну неделю вперёд.")}</p>
        {hasErrors && <p>{translate("Средняя абсолютная ошибка (MAE): ")}{number(100 * f.test_mae!, 3)}{translate(" процентного пункта у выбранного прогноза и ")}{number(100 * f.baseline_mae!, 3)}{translate(" у простого варианта.")}</p>}
        <p>{translate("Для калибровки диапазона 90 % нужно минимум 9 прошлых ошибок после выбора метода. Даже при достаточном объёме временная зависимость не позволяет гарантировать покрытие.")}</p>
      </details>
    </div>
  );
}
