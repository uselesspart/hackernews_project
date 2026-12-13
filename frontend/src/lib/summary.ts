import { t as translate } from "./i18n";
import type { DatasetMeta, IrrBrief, Sentiment, TechProfile } from "../api/types";
import { countLabel, formatInt, formatShare, STORIES, timesLabel } from "./format";

/**
 * Вывод словами над цифрами: что запомнится, определяют заголовок и подпись,
 * а не сам график (Borkin и др. 2016). Ненадёжные метрики в вывод не попадают.
 */
export function buildLead(profile: TechProfile, meta: DatasetMeta | undefined): string[] {
  const { stats, sentiment, irr, name } = profile;
  if (stats.stories === 0) return [];

  const lead: string[] = [];
  const of = meta ? translate` из ${formatInt(meta.stories)}` : "";
  lead.push(
    stats.rank
      ? translate`${stats.rank}-е место по числу статей: ${countLabel(stats.stories, STORIES)}${of} в выборке.`
      : translate`${countLabel(stats.stories, STORIES)}${of} в выборке.`,
  );

  const tone = toneSentence(sentiment, name);
  if (tone) lead.push(tone);

  const engagement = irrSentence(irr, name);
  if (engagement) lead.push(engagement);
  return lead;
}

/**
 * Тон о самой технологии отвечает на вопрос страницы точнее, чем тон всего обсуждения,
 * поэтому он в приоритете; в формулировке всегда сказано, о чём именно доли.
 */
export function toneSentence(sentiment: Sentiment, name: string): string | null {
  const { aspect } = sentiment;
  if (aspect.reliable && aspect.pos_share != null && aspect.neg_share != null) {
    return compareShares(aspect.pos_share, aspect.neg_share, translate`Когда говорят о ${name},`, translate("реплик"));
  }
  if (sentiment.reliable && sentiment.pos_share != null && sentiment.neg_share != null) {
    return compareShares(sentiment.pos_share, sentiment.neg_share, translate`В обсуждениях статей о ${name}`, translate("комментариев"));
  }
  if (sentiment.n > 0) return translate`Для оценки тона пока мало комментариев: ${formatInt(sentiment.n)}.`;
  return null;
}

function compareShares(pos: number, neg: number, scope: string, unit: string): string {
  const p = formatShare(pos);
  const n = formatShare(neg);
  if (pos > neg) return translate`${scope} позитивных ${unit} больше, чем негативных: ${p} против ${n}.`;
  if (pos < neg) return translate`${scope} негативных ${unit} больше, чем позитивных: ${n} против ${p}.`;
  return translate`${scope} позитивных и негативных ${unit} поровну: по ${p}.`;
}

export function irrSentence(irr: IrrBrief, name: string): string | null {
  if (!irr.reliable || irr.value == null) return null;
  if (!irr.significant) return translate`Убедительной связи упоминания ${name} с числом комментариев не обнаружено: 95 % интервал включает 1.`;
  return irr.value >= 1
    ? translate`С упоминанием ${name} связано ${timesLabel(irr.value)} большее ожидаемое число комментариев при прочих равных признаках модели.`
    : translate`С упоминанием ${name} связано ${timesLabel(1 / irr.value)} меньшее ожидаемое число комментариев при прочих равных признаках модели.`;
}
