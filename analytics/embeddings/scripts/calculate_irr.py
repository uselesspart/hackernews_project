import argparse
import gc
import json
from collections import Counter
from itertools import combinations

import numpy as np
import pandas as pd
import statsmodels.api as sm
from gensim.models import Word2Vec
from statsmodels.stats.multitest import multipletests

from analytics.embeddings.patterns import COMPILED_PATTERNS
from utils.cli import cli_main
from utils.groups import categories as RAW_CATEGORIES
from utils.groups import normalize_categories
from utils.vectors import cosine

MAX_TECHS_PER_TITLE = 3
MIN_FREQ = 5
TOP_N = 50
# Выше — признак почти линейно выражается через остальные: коэффициенты уходят в 1e+100 и обратно
MAX_VIF = 10.0


def build_group_maps(w2v: Word2Vec, raw_categories: dict):
    """
    Возвращает:
      - group_to_tokens: dict[group -> list[str]] (только токены, присутствующие в модели)
      - token_to_groups: dict[token -> list[group]]
      - group_vecs: dict[group -> np.ndarray] средний вектор группы
    """
    kv = w2v.wv
    group_to_tokens = {
        g: present
        for g, toks in normalize_categories(raw_categories).items()
        if (present := [t for t in toks if t in kv.key_to_index])
    }
    group_vecs = {g: np.stack([kv.get_vector(t) for t in toks]).mean(axis=0)
                  for g, toks in group_to_tokens.items()}
    token_to_groups: dict[str, list[str]] = {}
    for g, toks in group_to_tokens.items():
        for t in toks:
            token_to_groups.setdefault(t, []).append(g)
    return group_to_tokens, token_to_groups, group_vecs


def extract_tech_regex(text: str) -> list[str]:
    """Технологии заголовка в порядке первого упоминания, не более MAX_TECHS_PER_TITLE."""
    if not isinstance(text, str) or not text:
        return []
    # Стабильная сортировка по позиции: при равных позициях сохраняется порядок PATTERNS
    hits = sorted(((m.start(), tech) for tech, pat in COMPILED_PATTERNS.items() if (m := pat.search(text))),
                  key=lambda hit: hit[0])
    return list(dict.fromkeys(tech for _, tech in hits))[:MAX_TECHS_PER_TITLE]


def technology_labels(titles: pd.Series, progress=None) -> pd.Series:
    if progress is None:
        return titles.apply(extract_tech_regex)
    labels = []
    for start in range(0, len(titles), 1000):
        chunk = titles.iloc[start:start + 1000]
        labels.extend(chunk.map(extract_tech_regex))
        progress({"phase": "irr_features", "processed": len(labels), "total": len(titles),
                  "current": str(chunk.iloc[-1])[:160]})
    return pd.Series(labels, index=titles.index, dtype=object)


class PairSimilarity:
    """
    min/mean/max косинусной близости между технологиями заголовка.
    Технологий ~100, поэтому близость каждой пары считается один раз и кэшируется,
    а не пересчитывается для каждого из сотен тысяч заголовков.
    """

    def __init__(self, vec_map: dict[str, np.ndarray]):
        self.vec_map = {k: v for k, v in vec_map.items() if np.all(np.isfinite(v))}
        self._cache: dict[tuple[str, str], float] = {}

    def _sim(self, a: str, b: str) -> float:
        key = (a, b)
        if key not in self._cache:
            self._cache[key] = cosine(self.vec_map[a], self.vec_map[b])
        return self._cache[key]

    def stats(self, xs: list[str]) -> tuple[float, float, float]:
        present = [x for x in xs if x in self.vec_map]
        sims = [self._sim(a, b) for i, a in enumerate(present) for b in present[i + 1:]]
        sims = [s for s in sims if np.isfinite(s)]
        if not sims:
            return (0.0, 0.0, 0.0)
        return (float(min(sims)), float(np.mean(sims)), float(max(sims)))


def token_vec_map(w2v: Word2Vec, tokens) -> dict[str, np.ndarray]:
    kv = w2v.wv
    return {t: kv[t] for t in tokens if t in kv}


def indicator_features(tech_lists: pd.Series, top_tech: list[str],
                       top_pairs: list[tuple[str, str]]) -> dict[str, pd.Series]:
    """has_<tech> и has_pair_<a>__<b> одним проходом вместо apply на каждый признак."""
    # Пары могут включать технологии за пределами топа — им тоже нужны индикаторы
    needed = list(dict.fromkeys([*top_tech, *(t for pair in top_pairs for t in pair)]))
    exploded = tech_lists.explode().dropna()
    exploded = exploded[exploded.isin(needed)]
    dummies = pd.crosstab(exploded.index, exploded).clip(upper=1)
    dummies = dummies.reindex(index=tech_lists.index, columns=needed, fill_value=0).astype(np.int8)

    features = {f'has_{t}': dummies[t] for t in top_tech}
    for a, b in top_pairs:
        features[f'has_pair_{a}__{b}'] = (dummies[a] & dummies[b]).astype(np.int8)
    return features


def linearly_dependent_columns(X: pd.DataFrame) -> list[str]:
    """
    Жадно отбирает столбцы слева направо и возвращает те, что линейно выражаются
    через уже отобранные (как NA-коэффициенты в R). Работает по X'X (p x p), так что дёшево.
    """
    xtx = X.T.to_numpy() @ X.to_numpy()
    kept: list[int] = []
    dependent: list[str] = []
    for j, name in enumerate(X.columns):
        idx = [*kept, j]
        if np.linalg.matrix_rank(xtx[np.ix_(idx, idx)]) == len(idx):
            kept.append(j)
        else:
            dependent.append(name)
    return dependent


def is_tech_feature(name: str) -> bool:
    return name.startswith("has_") and not name.startswith("has_pair_")


def variance_inflation(X: pd.DataFrame) -> pd.Series:
    """VIF каждого столбца: диагональ обратной корреляционной матрицы (считается по X'X, p x p)."""
    values = X.to_numpy(dtype=np.float64)
    n = len(values)
    mean = values.mean(axis=0)
    cov = (values.T @ values - n * np.outer(mean, mean)) / max(n - 1, 1)
    sd = np.sqrt(np.clip(np.diag(cov), 1e-300, None))
    corr = cov / np.outer(sd, sd)
    try:
        inv = np.linalg.inv(corr)
    except np.linalg.LinAlgError:
        inv = np.linalg.pinv(corr)
    return pd.Series(np.abs(np.diag(inv)), index=X.columns)


def high_vif_columns(X: pd.DataFrame, max_vif: float) -> list[str]:
    """
    По одному убирает признак с наибольшим VIF выше max_vif, пока такие есть.
    Сначала — пары, контроли и sim_*: ради IRR технологий (has_*) модель и строится.
    """
    cols, dropped = list(X.columns), []
    while len(cols) >= 2:
        vif = variance_inflation(X[cols])
        over = vif[vif > max_vif]
        if over.empty:
            break
        worst = max(over.index, key=lambda c: (not is_tech_feature(c), over[c]))
        dropped.append(worst)
        cols.remove(worst)
    return dropped


class _MemoryBoundGLM(sm.GLM):
    """Release cyclic WLS temporaries at the iteration boundary in statsmodels 0.14."""

    def __init__(self, *args, progress=None, phase="irr_fit", **kwargs):
        self.progress, self.phase = progress, phase
        super().__init__(*args, **kwargs)

    def _update_history(self, tmp_result, mu, history):
        history = super()._update_history(tmp_result, mu, history)
        # _MinimalWLS returns self-referencing Bunch instances. Explicit collection
        # removes previous iterations even after promotion to older generations.
        gc.collect()
        if self.progress:
            self.progress({"phase": self.phase, "iteration": len(history["deviance"]) - 2,
                           "processed": None, "total": None, "features": self.exog.shape[1]})
        return history


def _fit_glm(model, **kwargs):
    try:
        gc.collect()
        return model.fit(**kwargs)
    finally:
        gc.collect()


def fit_count_model(X: pd.DataFrame, y: np.ndarray, family: str, max_vif: float | None = None, progress=None):
    """
    GLM для числа комментариев. По умолчанию — отрицательная биномиальная (NB2):
    число комментариев сильно сверхдисперсно, и у Пуассона ошибки занижены.
    max_vif — порог мультиколлинеарности; None — не проверять.
    """
    X = sm.add_constant(X, has_constant="add")
    dependent = linearly_dependent_columns(X)
    if dependent:
        print(f"Warning: матрица признаков вырождена, исключены линейно зависимые признаки: "
              f"{', '.join(dependent)}")
        X = X.drop(columns=dependent)
    if max_vif:
        collinear = high_vif_columns(X.drop(columns="const"), max_vif)
        if collinear:
            print(f"Warning: исключены почти коллинеарные признаки (VIF > {max_vif:g}): {', '.join(collinear)}")
            X = X.drop(columns=collinear)
    poisson = _MemoryBoundGLM(y, X, family=sm.families.Poisson(), progress=progress, phase="irr_poisson")
    if family == "poisson":
        # Робастные (sandwich) ошибки не требуют предположения var = mean
        return _fit_glm(poisson, cov_type="HC0"), None

    mu = _fit_glm(poisson).mu
    # Оценка alpha по Cameron & Trivedi: ((y - mu)^2 - y) / mu = alpha * mu + e (МНК без константы)
    alpha = max(float(np.sum((y - mu) ** 2 - y) / np.sum(mu ** 2)), 1e-8)
    model = _MemoryBoundGLM(y, X, family=sm.families.NegativeBinomial(alpha=alpha),
                            progress=progress, phase="irr_negbin")
    return _fit_glm(model), alpha


def load_titles(path: str, max_rows: int, sample: int | None) -> pd.DataFrame:
    # url есть в выгрузках export_stories_meta новых версий; без неё контроль has_url не строится
    df = pd.read_csv(path, usecols=lambda c: c in {'title', 'descendants', 'url', 'time'})
    print(f"Загружено строк: {len(df)}")
    df = df[df['descendants'] >= 0]
    print(f"С известным числом комментариев: {len(df)}")
    if len(df) > max_rows:
        print(f"Случайная выборка {max_rows} строк из {len(df)} (--max-rows)")
        df = df.sample(n=max_rows, random_state=42)
    if sample:
        df = df.sample(n=min(sample, len(df)), random_state=42)
    # После фильтрации/выборки индекс идёт с пропусками; признаки ниже собираются как
    # по меткам (Series), так и по позиции (списки), поэтому индекс должен быть позиционным.
    return df.reset_index(drop=True)


def to_groups(tech_lists: pd.Series, w2v: Word2Vec):
    """Заменяет технологии их группами из utils.groups; возвращает (списки групп, векторы групп)."""
    _, token_to_groups, group_vecs = build_group_maps(w2v, RAW_CATEGORIES)

    def map_tokens(xs: list[str]) -> list[str]:
        groups = (g for t in xs for g in token_to_groups.get(t, []) if g in group_vecs)
        return list(dict.fromkeys(groups))

    return tech_lists.apply(map_tokens), group_vecs


def top_labels(tech_lists: pd.Series,
               top_n: int | None = TOP_N, min_freq: int = MIN_FREQ
               ) -> tuple[pd.Series, list[str], list[tuple[str, str]]]:
    """Технологии не реже MIN_FREQ (не больше top_n; None — все) и частые пары."""
    labels = [t for xs in tech_lists for t in xs]
    if not labels:
        raise ValueError("Не удалось извлечь ни одной технологии/группы из заголовков.")
    freq = pd.Series(labels).value_counts()  # равные частоты — в порядке первого появления
    top_tech = freq[freq >= min_freq].index.tolist()[:top_n]
    pair_freq = Counter(pair for xs in tech_lists for pair in combinations(sorted(xs), 2))
    top_pairs = [p for p, c in pd.Series(dict(pair_freq), dtype=int).sort_values(ascending=False).items()
                 if c >= min_freq][:TOP_N]
    return freq, top_tech, top_pairs


def control_features(df: pd.DataFrame) -> dict[str, pd.Series]:
    """
    Формат статьи, а не тема: без этих признаков IRR технологии смешивается с тем, что о ней
    чаще пишут Show HN или Ask HN без ссылки, а такие статьи обсуждают иначе.
    """
    title = df['title'].fillna("").astype(str)
    features = {
        'title_words': title.str.split().str.len().astype(np.float64),
        'show_hn': title.str.match(r"(?i)show\s+hn\b").astype(np.int8),
        'ask_hn': title.str.match(r"(?i)ask\s+hn\b").astype(np.int8),
    }
    if 'url' in df:
        features['has_url'] = (df['url'].fillna("").astype(str).str.len() > 0).astype(np.int8)
    return features


def calendar_features(df: pd.DataFrame) -> dict[str, pd.Series]:
    if 'time' not in df:
        raise ValueError('Calendar controls require publication time')
    times = pd.to_datetime(df['time'], utc=True, errors='coerce')
    if times.isna().any():
        raise ValueError('Calendar controls require valid publication times for every story')
    features = {}
    for prefix, values in (('month', times.dt.strftime('%Y-%m')), ('weekday', times.dt.weekday)):
        dummies = pd.get_dummies(values, prefix=prefix, drop_first=True, dtype=float)
        features.update({name: dummies[name] for name in dummies})
    angle = 2 * np.pi * times.dt.hour / 24
    features.update(hour_sin=np.sin(angle), hour_cos=np.cos(angle))
    return features


def adjust_technology_pvalues(table, techs=None):
    """BH family is the fitted technology coefficients, excluding controls and interactions."""
    table['qval_bh'] = np.nan
    family = {f'has_{key}' for key in (COMPILED_PATTERNS if techs is None else techs)}
    mask = table.feature.isin(family) & np.isfinite(table.pval)
    if mask.any():
        table.loc[mask, 'qval_bh'] = multipletests(table.loc[mask, 'pval'], method='fdr_bh')[1]
    return table


def build_features(tech_lists: pd.Series, top_tech, top_pairs, vec_map,
                   controls: dict[str, pd.Series] | None = None) -> pd.DataFrame:
    features = indicator_features(tech_lists, top_tech, top_pairs)
    controls = controls or {}
    features.update(controls)

    pair_sim = PairSimilarity(vec_map)
    sims = pd.DataFrame([pair_sim.stats(xs) for xs in tech_lists], columns=['sim_min', 'sim_mean', 'sim_max'])
    sims = sims.replace([np.inf, -np.inf], 0.0).fillna(0.0)
    features['sim_min'] = sims['sim_min'].astype(np.float32)
    features['sim_mean'] = sims['sim_mean'].astype(np.float32)

    # Общее число технологий = сумма has_* + технологии вне топа. С has_* в модели
    # полный techs_count был бы (почти) линейно зависим от них и делал бы
    # матрицу вырожденной, поэтому контролируем только технологии вне топа.
    top_set = set(top_tech)
    features['other_techs_count'] = tech_lists.apply(lambda xs: sum(t not in top_set for t in xs)).astype(np.int8)

    # Технологии — первыми: linearly_dependent_columns оставляет столбцы слева направо,
    # и при вырожденности должен уйти контроль, а не IRR технологии
    columns = [*(f'has_{t}' for t in top_tech), *controls, 'other_techs_count', 'sim_min', 'sim_mean',
               *(f'has_pair_{a}__{b}' for a, b in top_pairs)]
    X = pd.DataFrame(features)[columns].astype(np.float64)
    return X.replace([np.inf, -np.inf], 0.0).fillna(0.0)


def irr_table(result) -> pd.DataFrame:
    ci = result.conf_int(alpha=0.05)
    coef_df = pd.DataFrame({
        'feature': result.params.index,
        'coef': result.params.values,
        'se': result.bse.values,
        'pval': result.pvalues.values,
        'conf_low': ci[0].values,
        'conf_high': ci[1].values,
    })
    coef_df['IRR'] = np.exp(coef_df['coef'])
    coef_df['IRR_low'] = np.exp(coef_df['conf_low'])
    coef_df['IRR_high'] = np.exp(coef_df['conf_high'])
    return coef_df


def parse_args():
    p = argparse.ArgumentParser(
        prog="calculate_irr",
        description="IRR технологий: связь упоминания с ожидаемым числом комментариев при прочих равных"
    )
    p.add_argument("-m", "--model", help="Модель Word2Vec (.model); без неё — только индикаторы и контроли")
    p.add_argument("-i", "--input", required=True, help="CSV с метаданными статей (export_stories_meta)")
    p.add_argument("-o", "--output", required=True, help="Путь к выходному CSV с коэффициентами")
    p.add_argument("--sample", type=int, default=None, help="Случайная выборка N строк (для отладки)")
    p.add_argument("--max-rows", type=int, default=500000, help="Максимум строк (по умолчанию 500000)")
    p.add_argument("--family", choices=["negbin", "poisson"], default="negbin",
                   help="Семейство GLM: negbin (по умолчанию) или poisson с робастными ошибками")
    p.add_argument("--groups", action="store_true",
                   help="Агрегировать технологии в группы из utils.groups.categories")
    p.add_argument("--top-n", type=int, default=TOP_N,
                   help=f"Сколько самых частых технологий включать (по умолчанию {TOP_N}; "
                        f"0 — все, что встречаются не реже {MIN_FREQ} раз)")
    p.add_argument("--max-vif", type=float, default=MAX_VIF,
                   help=f"Порог VIF для исключения почти коллинеарных признаков "
                        f"(по умолчанию {MAX_VIF:g}; 0 — не проверять)")
    p.add_argument("--no-controls", action="store_true",
                   help="Без контроля формата статьи (длина заголовка, ссылка, Show/Ask HN)")
    p.add_argument("--no-interactions", action="store_true",
                   help="Без пар технологий: начальная модель главных эффектов")
    p.add_argument("--diagnostics-json", help="Сохранить объём, дисперсию, alpha, сходимость и признаки в JSON")
    p.add_argument("--min-frequency", type=int, default=MIN_FREQ, help="Минимум статей на технологию")
    p.add_argument("--calendar-controls", action="store_true", help="Month, weekday and UTC hour controls")
    return p.parse_args()


def compute_irr(df: pd.DataFrame, w2v: Word2Vec | None = None, family: str = "negbin", groups: bool = False,
                top_n: int | None = TOP_N, controls: bool = True, max_vif: float | None = MAX_VIF,
                interactions: bool = True, min_freq: int = MIN_FREQ, calendar: bool = False,
                progress=None, tech_lists: pd.Series | None = None) -> pd.DataFrame:
    """
    Таблица IRR по DataFrame с колонками title, descendants и (необязательно) url; индекс — позиционный.
    Базовая категория — статьи без технологий из топа, поэтому на вход нужны все статьи,
    а не только статьи с технологиями.
    """
    if min_freq < 1:
        raise ValueError("min_freq must be positive")
    df = df.reset_index(drop=True)
    if df.empty or not np.isfinite(df['descendants']).all() or (df['descendants'] < 0).any():
        raise ValueError("Expected nonempty data with finite nonnegative comment counts")
    print("Извлечение технологий из заголовков...")
    if tech_lists is None:
        tech_lists = technology_labels(df['title'], progress)
    elif len(tech_lists) != len(df):
        raise ValueError("Technology labels must match the input population")
    else:
        tech_lists = tech_lists.reset_index(drop=True)
    if groups:
        if w2v is None:
            raise ValueError("Для --groups нужна --model")
        tech_lists, vec_map = to_groups(tech_lists, w2v)

    freq, top_tech, top_pairs = top_labels(tech_lists, top_n, min_freq)
    if not interactions:
        top_pairs = []
    print(f"В модели: {len(top_tech)} {'групп' if groups else 'технологий'}, {len(top_pairs)} пар")
    if not groups:
        vec_map = token_vec_map(w2v, freq.index) if w2v is not None else {}

    extra_controls = control_features(df) if controls else {}
    if calendar:
        extra_controls.update(calendar_features(df))
    X = build_features(tech_lists, top_tech, top_pairs, vec_map, extra_controls)
    y = df['descendants'].to_numpy(dtype=np.float64)

    # Постоянный признак (например, sim_* когда нет заголовков с 2+ технологиями)
    # неотличим от константы и даёт бессмысленные ошибки
    constant_cols = [c for c in X.columns if X[c].nunique() <= 1]
    if constant_cols:
        print(f"Исключены постоянные признаки: {', '.join(constant_cols)}")
        X = X.drop(columns=constant_cols)

    # Если ни у одной статьи с признаком нет комментариев, оценка уходит в минус бесконечность
    # (IRR около 0 с интервалом до бесконечности) — это не измерение, а отсутствие данных
    silent = [c for c in X.columns if c.startswith("has_") and y[X[c].to_numpy() > 0].sum() == 0]
    if silent:
        print(f"Исключены признаки без единого комментария: {', '.join(silent)}")
        X = X.drop(columns=silent)

    print(f"Строк: {len(X)}, признаков: {X.shape[1]}; "
          f"комментарии: среднее={y.mean():.2f}, дисперсия={y.var():.2f}")
    result, alpha = fit_count_model(X, y, family, max_vif=max_vif, progress=progress)
    if alpha is not None:
        print(f"Оценка сверхдисперсии NB: alpha={alpha:.4f}")
    table = adjust_technology_pvalues(irr_table(result), top_tech)
    table.attrs['diagnostics'] = {
        'family': family, 'n_stories': len(df), 'stories_without_detected_techs': int(tech_lists.map(len).eq(0).sum()),
        'mean_comments': float(y.mean()), 'variance_comments': float(y.var()), 'alpha': alpha,
        'converged': bool(result.converged), 'deviance': float(result.deviance),
        'features': list(result.params.index), 'tech_frequencies': {str(t): int(n) for t, n in freq.items()},
        'controls': controls, 'interactions': interactions, 'embeddings': w2v is not None, 'min_frequency': min_freq,
        'calendar_controls': calendar, 'multiple_testing': 'BH FDR across fitted technology coefficients',
        'interpretation': 'Adjusted observational associations, not causal effects; 95% Wald intervals are conditional '
                          'on the estimated dispersion and feature selection.'}
    return table


@cli_main
def main() -> int:
    args = parse_args()
    df = load_titles(args.input, args.max_rows, args.sample)
    model = Word2Vec.load(args.model) if args.model else None
    coef_df = compute_irr(df, model, args.family, args.groups, top_n=args.top_n or None,
                          controls=not args.no_controls, max_vif=args.max_vif or None,
                          interactions=not args.no_interactions, min_freq=args.min_frequency,
                          calendar=args.calendar_controls)
    coef_df.to_csv(args.output, index=False, encoding='utf-8', float_format='%.8f')
    if args.diagnostics_json:
        with open(args.diagnostics_json, 'w', encoding='utf-8') as f:
            json.dump(coef_df.attrs['diagnostics'], f, ensure_ascii=False, indent=2, allow_nan=False)
    print(f"Готово: коэффициенты сохранены в {args.output}")
    print("\nТоп-10 признаков по IRR:")
    top_features = coef_df[coef_df['feature'] != 'const'].nlargest(10, 'IRR')
    print(top_features[['feature', 'IRR', 'pval']].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
