from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from db.models import Comment, Story
from db.session import upgrade_schema
from utils.io import iter_jsonl

STORY_UPDATE_COLS = ("author", "descendants", "score", "time", "title", "url", "kids", "dead", "deleted")
COMMENT_UPDATE_COLS = ("author", "parent", "time", "text", "dead", "deleted")


def _utc(ts) -> datetime | None:
    return datetime.fromtimestamp(ts, tz=UTC) if isinstance(ts, int | float) else None


def _flags(item: dict, *, complete: bool) -> dict:
    # A normal live payload omits false flags; a tombstone is only a patch.
    return {key: bool(item.get(key, False)) for key in ("dead", "deleted")
            if complete or key in item}


class HNHandler:
    def __init__(self, engine, batch_size: int = 1000):
        self.engine = engine
        self.batch_size = batch_size
        self.SessionLocal = sessionmaker(bind=engine)
        self.create_schema()

    def create_schema(self) -> None:
        upgrade_schema(self.engine)

    def ingest_from_path(self, path: str | Path) -> dict[str, int]:
        # Пакеты — словари по id: повтор элемента внутри пакета не даёт конфликта при вставке,
        # побеждает последняя версия
        stories: dict[int, dict] = {}
        comments: dict[int, dict] = {}
        counts = {"stories": 0, "comments": 0}

        with self.SessionLocal() as session:
            def flush():
                if stories:
                    counts["stories"] += self._upsert(session, Story.__table__, list(stories.values()),
                                                      STORY_UPDATE_COLS)
                    stories.clear()
                if comments:
                    counts["comments"] += self._upsert(session, Comment.__table__, list(comments.values()),
                                                       COMMENT_UPDATE_COLS)
                    comments.clear()

            for item in iter_jsonl(path):
                if (row := self._story_row(item)) is not None:
                    stories[row["id"]] = stories.get(row["id"], {}) | row
                elif (row := self._comment_row(item)) is not None:
                    comments[row["id"]] = comments.get(row["id"], {}) | row
                if len(stories) + len(comments) >= self.batch_size:
                    flush()
            flush()

        return counts

    # Преобразование в dict для Core-вставки
    def _story_row(self, item: dict) -> dict | None:
        if (item.get("type") != "story" or not isinstance(item.get("id"), int)
                or not any(k in item for k in (*STORY_UPDATE_COLS, "by"))):
            return None
        return self._row(item, STORY_UPDATE_COLS, complete=bool(item.get("title")))

    def _comment_row(self, item: dict) -> dict | None:
        if item.get("type") != "comment" or not isinstance(item.get("id"), int):
            return None
        return self._row(item, COMMENT_UPDATE_COLS, complete=isinstance(item.get("text"), str))

    @staticmethod
    def _row(item: dict, columns: tuple[str, ...], *, complete: bool) -> dict:
        row = {"id": item["id"], **_flags(item, complete=complete)}
        for column in columns:
            source = "by" if column == "author" else column
            if source not in item or column in ("dead", "deleted"):
                continue
            value = item[source]
            if column == "time":
                value = _utc(value)
            elif column == "kids":
                value = value or []
            row[column] = value
        return row

    def _upsert(self, session, tbl, rows: list[dict], update_cols: tuple[str, ...]) -> int:
        # Executemany requires identical parameter keys. Only supplied columns
        # participate in UPDATE, so an absent field never erases known metadata.
        groups = defaultdict(list)
        for row in rows:
            groups[tuple(sorted(row))].append(row)
        for columns, batch in groups.items():
            self._upsert_group(session, tbl, batch, tuple(c for c in update_cols if c in columns))
        session.commit()
        return len(rows)

    def _upsert_group(self, session, tbl, rows: list[dict], update_cols: tuple[str, ...]) -> None:
        dialect = session.bind.dialect.name
        if dialect in ("sqlite", "postgresql"):
            if dialect == "sqlite":
                from sqlalchemy.dialects.sqlite import insert as dialect_insert
            else:
                from sqlalchemy.dialects.postgresql import insert as dialect_insert
            stmt = dialect_insert(tbl)
            stmt = stmt.on_conflict_do_update(
                index_elements=[tbl.c.id],
                set_={c: stmt.excluded[c] for c in update_cols},
            ) if update_cols else stmt.on_conflict_do_nothing(index_elements=[tbl.c.id])
        elif dialect in ("mysql", "mariadb"):
            from sqlalchemy.dialects.mysql import insert as my_insert
            ins = my_insert(tbl)
            stmt = ins.on_duplicate_key_update({c: ins.inserted[c] for c in update_cols})
        else:
            stmt = tbl.insert()

        # executemany вместо одного INSERT ... VALUES (...), (...): драйвер сам пакетирует,
        # и не упираемся в лимит числа параметров SQLite (32766) при большом batch_size
        session.execute(stmt, rows)

    def select_all_stories(self) -> Iterable[Story]:
        with self.SessionLocal() as session:
            yield from session.scalars(select(Story))

    def select_all_comments(self) -> Iterable[Comment]:
        with self.SessionLocal() as session:
            yield from session.scalars(select(Comment))

    def select_comments_by_parent(self, parent_id: int) -> Iterable[Comment]:
        with self.SessionLocal() as session:
            yield from session.scalars(select(Comment).where(Comment.parent == parent_id))
