"""
Тональность комментариев HN для предрасчёта: разбор комментария на прозу, цитаты и код,
аспектный тон (только предложения, где упомянута технология) и выбор примеров.

Цитаты («> ...») — чужие слова: их тон принадлежит другому автору и часто противоположен
ответу. Код не несёт тона, но VADER находит в нём «оценочные» токены. Поэтому оценивается
только собственная проза комментария.
"""
import heapq
import re
from bisect import bisect_right
from dataclasses import dataclass, field
from re import Pattern

from analytics.sentiment_summary import label_from_score
from utils.clean_text import clean_text

EXAMPLE_MAX_CHARS = 600
# Сколько текста до упоминания оставить в выдержке, если упоминание дальше EXAMPLE_MAX_CHARS
EXCERPT_LEAD_CHARS = 120

_PRE = re.compile(r"<pre>.*?(?:</pre>|$)", re.IGNORECASE | re.DOTALL)
_PARAGRAPH = re.compile(r"<p>", re.IGNORECASE)
# Конец предложения: знак препинания, пробел и начало следующего (заглавная, цифра или кавычка)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")


@dataclass(frozen=True)
class CommentParts:
    paragraphs: tuple[str, ...]  # собственная проза автора, очищенная от HTML
    has_quote: bool
    has_code: bool

    @property
    def prose(self) -> str:
        return " ".join(self.paragraphs)


def split_comment(raw: str | None) -> CommentParts:
    """Проза без цитат и блоков кода; HTML entities decode only after removing real tags.

    Older databases contain predecoded text; both representations are accepted.
    """
    if not raw:
        return CommentParts((), False, False)
    without_code, n_code = _PRE.subn("<p>", raw)
    paragraphs = [p for p in (clean_text(chunk) for chunk in _PARAGRAPH.split(without_code)) if p]
    prose = tuple(p for p in paragraphs if not p.startswith(">"))
    return CommentParts(prose, has_quote=len(prose) < len(paragraphs), has_code=n_code > 0)


def sentences(paragraph: str) -> list[str]:
    return [s for s in _SENTENCE_END.split(paragraph) if s]


def mention_text(parts: CommentParts, pattern: Pattern) -> str | None:
    """Предложения с упоминанием технологии одной строкой; None — технология не упомянута."""
    found = [s for p in parts.paragraphs if pattern.search(p) for s in sentences(p) if pattern.search(s)]
    return " ".join(found) if found else None


def mention_window_score(parts: CommentParts, pattern: Pattern | None, vader, window: int = 12) -> float:
    """VADER near actual dictionary matches, including aliases; absent target means abstention."""
    if pattern is None:
        return float('nan')
    text = parts.prose
    tokens = list(re.finditer(r'\S+', text))
    ends = [token.end() for token in tokens]
    scores = []
    for match in pattern.finditer(text):
        left = max(0, bisect_right(ends, match.start()) - window)
        right = min(len(tokens) - 1, bisect_right(ends, match.end() - 1) + window)
        if tokens:
            scores.append(vader.polarity_scores(text[tokens[left].start():tokens[right].end()])['compound'])
    return sum(scores) / len(scores) if scores else float('nan')


def excerpt(text: str, pattern: Pattern | None = None, max_chars: int = EXAMPLE_MAX_CHARS) -> str:
    """
    Не длиннее max_chars. Если упоминание технологии не попадает в начало, выдержка начинается
    с его предложения и помечается «… », чтобы цитата под заголовком «о Rust» была о Rust.
    """
    m = pattern.search(text) if pattern else None
    if m is None or m.end() <= max_chars:
        return text[:max_chars]
    start = text.rfind(". ", 0, m.start()) + 2 if ". " in text[:m.start()] else 0
    if m.start() - start > EXCERPT_LEAD_CHARS:
        # Длинное предложение: начинаем незадолго до упоминания, с границы слова
        start = text.find(" ", m.start() - EXCERPT_LEAD_CHARS) + 1
    return "… " + text[start:start + max_chars - 2]


class _TopK:
    """k элементов с наибольшим ключом; при равенстве — с меньшим id (воспроизводимо)."""

    def __init__(self, k: int):
        self.k = k
        self._heap: list[tuple[float, int, str]] = []

    def push(self, key: float, item_id: int, text: str) -> None:
        entry = (key, -item_id, text)
        if len(self._heap) < self.k:
            heapq.heappush(self._heap, entry)
        elif entry > self._heap[0]:
            heapq.heapreplace(self._heap, entry)

    def items(self) -> list[tuple[int, float, str]]:
        return [(-neg_id, key, text) for key, neg_id, text in sorted(self._heap, reverse=True)]


@dataclass
class ScoreTotals:
    """Constant-space serving statistics; offline distributions have a separate API."""
    threshold: float
    count: int = 0
    total: float = 0.0
    positive: int = 0
    negative: int = 0

    def __len__(self):
        return self.count

    def add(self, score: float) -> None:
        self.count += 1
        self.total += score
        sign = label_from_score(score, self.threshold)
        self.positive += sign == 1
        self.negative += sign == -1

    def summary(self) -> dict | None:
        if not self.count:
            return None
        neutral = self.count - self.positive - self.negative
        return {'n_total': self.count, 'n_pos': self.positive, 'n_neg': self.negative,
                'n_neu': neutral, 'sentiment_index': round(self.total / self.count, 6),
                'pos_share': round(self.positive / self.count, 6),
                'neg_share': round(self.negative / self.count, 6),
                'neu_share': round(neutral / self.count, 6)}


@dataclass
class TechSentiment:
    """Накопитель тональности одной технологии: весь комментарий и аспект (предложения с упоминанием)."""
    n_examples: int
    threshold: float
    whole: ScoreTotals = field(init=False)
    aspect: ScoreTotals = field(init=False)
    aspect_threshold: float | None = None

    def __post_init__(self):
        self.whole = ScoreTotals(self.threshold)
        self.aspect = ScoreTotals(self.aspect_threshold if self.aspect_threshold is not None else self.threshold)
        k = self.n_examples
        # До k общих примеров могут совпасть с аспектными противоположного знака.
        # Запас позволяет после удаления совпадений всё равно показать k других реплик.
        self._examples = {(scope, sign): _TopK(k if scope == "aspect" else 2 * k)
                          for scope in ("aspect", "whole") for sign in (1, -1)}

    def add(self, comment_id: int, parts: CommentParts, whole_score: float,
            aspect_score: float | None, pattern: Pattern | None) -> None:
        self.whole.add(whole_score)
        if aspect_score is not None:
            self.aspect.add(aspect_score)
        # Примеры — только комментарии без цитат и кода: цитата показывала бы чужие слова
        if parts.has_quote or parts.has_code or self.n_examples == 0:
            return
        for scope, score in (("whole", whole_score), ("aspect", aspect_score)):
            if score is None:
                continue
            threshold = (self.aspect_threshold
                         if scope == "aspect" and self.aspect_threshold is not None else self.threshold)
            sign = label_from_score(score, threshold)
            if sign:
                text = excerpt(parts.prose, pattern if scope == "aspect" else None)
                self._examples[(scope, sign)].push(score * sign, comment_id, text)

    def summary(self, scope: str) -> dict | None:
        scores = self.whole if scope == "whole" else self.aspect
        return scores.summary()

    def examples(self) -> list[dict]:
        """
        По каждому знаку — примеры из реплик с упоминанием технологии, а если таких нет —
        из комментариев целиком. mentions говорит фронтенду, о чём подпись: «о Rust» или «в обсуждениях».
        Комментарий показывается один раз: аспектная оценка имеет приоритет, даже если общий тон противоположен.
        """
        aspect = {sign: self._examples[("aspect", sign)].items() for sign in (1, -1)}
        aspect_ids = {cid for items in aspect.values() for cid, _, _ in items}
        out = []
        for sign in (1, -1):
            mentions = bool(aspect[sign])
            items = aspect[sign] if mentions else [
                item for item in self._examples[("whole", sign)].items() if item[0] not in aspect_ids
            ][:self.n_examples]
            out.extend(
                {"comment_id": cid, "label": sign, "score": key * sign, "text": text, "mentions": mentions}
                for cid, key, text in items
            )
        return out
