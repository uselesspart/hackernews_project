from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Table
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import JSON


class Base(DeclarativeBase):
    pass


story_tech = Table(
    "story_tech",
    Base.metadata,
    Column("story_id", ForeignKey("story.id"), primary_key=True),
    # Составной PK (story_id, tech_id) не помогает поиску по tech_id — нужен отдельный индекс
    Column("tech_id", ForeignKey("tech.id"), primary_key=True, index=True),
)


class Story(Base):
    __tablename__ = "story"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    author: Mapped[str | None] = mapped_column(String(50))
    descendants: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[int | None] = mapped_column(Integer)
    time: Mapped[datetime | None] = mapped_column(DateTime)
    title: Mapped[str | None] = mapped_column(String)
    url: Mapped[str | None] = mapped_column(String)
    kids: Mapped[list[int]] = mapped_column(JSON, default=list)
    dead: Mapped[bool | None] = mapped_column(Boolean)
    deleted: Mapped[bool | None] = mapped_column(Boolean)

    techs: Mapped[list["Tech"]] = relationship(
        secondary=story_tech,
        back_populates="stories",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"Story(id={self.id!r}, title={self.title!r}, time={self.time!r})"


class Comment(Base):
    __tablename__ = "comment"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    author: Mapped[str | None] = mapped_column(String(50))
    # По parent строятся ветки (JOIN с историей и рекурсивный CTE) — без индекса это полный скан
    parent: Mapped[int | None] = mapped_column(Integer, index=True)
    time: Mapped[datetime | None] = mapped_column(DateTime)
    text: Mapped[str | None] = mapped_column(String)
    dead: Mapped[bool | None] = mapped_column(Boolean)
    deleted: Mapped[bool | None] = mapped_column(Boolean)

    def __repr__(self) -> str:
        return f"Comment(id={self.id!r}, author={self.author!r}, time={self.time!r})"


class Tech(Base):
    __tablename__ = "tech"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)

    # Не selectin: иначе загрузка любого Tech тянет за собой все его истории (тысячи строк)
    stories: Mapped[list[Story]] = relationship(
        secondary=story_tech,
        back_populates="techs",
        lazy="select",
    )

    def __repr__(self) -> str:
        return f"Tech(id={self.id!r}, name={self.name!r})"


# --- Предрассчитанные данные для API (заполняются analytics.embeddings.scripts.precompute) ---

class TechMetrics(Base):
    """Сводные метрики технологии. Порог достоверности решает API: здесь хранятся и объёмы выборок."""
    __tablename__ = "tech_metrics"

    tech_id: Mapped[int] = mapped_column(ForeignKey("tech.id"), primary_key=True)
    stories: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)  # сумма descendants статей
    avg_score: Mapped[float | None] = mapped_column(Float)
    first_story_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_story_at: Mapped[datetime | None] = mapped_column(DateTime)

    sentiment_n: Mapped[int] = mapped_column(Integer, default=0)  # сколько комментариев оценено
    sentiment_index: Mapped[float | None] = mapped_column(Float)
    pos_share: Mapped[float | None] = mapped_column(Float)
    neu_share: Mapped[float | None] = mapped_column(Float)
    neg_share: Mapped[float | None] = mapped_column(Float)

    # Аспектный тон: только предложения, где упомянута сама технология
    aspect_n: Mapped[int | None] = mapped_column(Integer)
    aspect_index: Mapped[float | None] = mapped_column(Float)
    aspect_pos_share: Mapped[float | None] = mapped_column(Float)
    aspect_neu_share: Mapped[float | None] = mapped_column(Float)
    aspect_neg_share: Mapped[float | None] = mapped_column(Float)

    irr: Mapped[float | None] = mapped_column(Float)
    irr_low: Mapped[float | None] = mapped_column(Float)
    irr_high: Mapped[float | None] = mapped_column(Float)
    irr_pval: Mapped[float | None] = mapped_column(Float)
    irr_qval: Mapped[float | None] = mapped_column(Float)
    irr_status: Mapped[str | None] = mapped_column(String(32))
    irr_stories: Mapped[int | None] = mapped_column(Integer)

    map_x: Mapped[float | None] = mapped_column(Float)
    map_y: Mapped[float | None] = mapped_column(Float)

    computed_at: Mapped[datetime | None] = mapped_column(DateTime)


class TechNeighbor(Base):
    """Ближайшие технологии по косинусной близости векторов Word2Vec."""
    __tablename__ = "tech_neighbor"

    tech_id: Mapped[int] = mapped_column(ForeignKey("tech.id"), primary_key=True)
    neighbor_id: Mapped[int] = mapped_column(ForeignKey("tech.id"), primary_key=True)
    similarity: Mapped[float] = mapped_column(Float)


class TechForecast(Base):
    """Experimental one-week forecasts and their chronological evaluation metadata."""
    __tablename__ = "tech_forecast"

    tech_id: Mapped[int] = mapped_column(ForeignKey("tech.id"), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    computed_at: Mapped[datetime] = mapped_column(DateTime)


class TechWord(Base):
    """Частые слова (леммы) в комментариях к статьям о технологии."""
    __tablename__ = "tech_word"

    tech_id: Mapped[int] = mapped_column(ForeignKey("tech.id"), primary_key=True)
    word: Mapped[str] = mapped_column(String(100), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)


class SentimentExample(Base):
    """Самые положительные и отрицательные комментарии технологии (со ссылкой на комментарий HN)."""
    __tablename__ = "sentiment_example"

    tech_id: Mapped[int] = mapped_column(ForeignKey("tech.id"), primary_key=True)
    comment_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[int] = mapped_column(Integer)  # 1 — положительный, -1 — отрицательный
    score: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(String)
    # True — пример из реплики с упоминанием технологии, score — тон этих предложений
    mentions: Mapped[bool | None] = mapped_column(Boolean)


class CommentProseCache(Base):
    """Current cleaned prose and VADER score; raw edits replace this row."""
    __tablename__ = 'comment_prose_cache'

    comment_id: Mapped[int] = mapped_column(ForeignKey('comment.id', ondelete='CASCADE'), primary_key=True)
    raw_sha256: Mapped[str] = mapped_column(String(64))
    prose_version: Mapped[str] = mapped_column(String(64))
    paragraphs: Mapped[list[str]] = mapped_column(JSON)
    has_quote: Mapped[bool] = mapped_column(Boolean)
    has_code: Mapped[bool] = mapped_column(Boolean)
    prose_sha256: Mapped[str] = mapped_column(String(64))
    score_version: Mapped[str] = mapped_column(String(64))
    whole_score: Mapped[float | None] = mapped_column(Float)


class CommentTokenCache(Base):
    """Tokenization has its own version, independent of VADER and aspect rules."""
    __tablename__ = 'comment_token_cache'

    comment_id: Mapped[int] = mapped_column(ForeignKey('comment.id', ondelete='CASCADE'), primary_key=True)
    prose_sha256: Mapped[str] = mapped_column(String(64))
    token_version: Mapped[str] = mapped_column(String(64))
    tokens: Mapped[list[str]] = mapped_column(JSON)


class CommentAspectCache(Base):
    __tablename__ = 'comment_aspect_cache'

    comment_id: Mapped[int] = mapped_column(ForeignKey('comment.id', ondelete='CASCADE'), primary_key=True)
    tech_key: Mapped[str] = mapped_column(String(50), primary_key=True)
    prose_sha256: Mapped[str] = mapped_column(String(64))
    aspect_version: Mapped[str] = mapped_column(String(64))
    score: Mapped[float | None] = mapped_column(Float)
