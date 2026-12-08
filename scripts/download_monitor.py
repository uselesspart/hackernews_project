"""Read-only live terminal view for a running downloader; no HTTP or SQLite polling."""
import json
import math
import os
import shutil
import sys
import time
import unicodedata
from datetime import UTC, datetime
from pathlib import Path

PHASES = {"discovery": "Поиск статей по датам", "fetch": "Загрузка статей и комментариев",
          "export": "Сборка итогового архива", "complete": "Завершено"}
STATES = {"waiting": "ожидание лимита", "http": "запрос API",
          "received": "сохранение", "retry": "повтор запроса"}
KINDS = {"story": "статья", "comment": "комментарий"}


def percent(done, total):
    return min(100.0, max(0.0, 100 * done / total)) if total else 0.0


def bar(value, width=24):
    count = int(width * min(100, max(0, value)) / 100)
    return "[" + "#" * count + "-" * (width - count) + f"] {value:6.2f} %"


def number(value):
    return f"{value:,}".replace(",", " ")


def safe_line(value, width):
    out, used = [], 0
    for char in str(value):
        if not char.isprintable():
            char = " "
        size = 0 if unicodedata.combining(char) else 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        if used + size > width - 1:
            return "".join(out) + "…"
        out.append(char)
        used += size
    return "".join(out)


def utc_date(timestamp):
    return datetime.fromtimestamp(timestamp, UTC).strftime("%d.%m.%Y %H:%M")


def render(data, *, width=100, height=40, now=None):
    now = time.time() if now is None else now
    width = max(30, min(width - 1, 132))
    lines = ["HN DOWNLOADER  |  МОНИТОР", "─" * width]
    if data is None:
        lines += ["Ожидание загрузчика…", "Запусти start.cmd. Монитор сам не запускает скачивание."]
    else:
        phase, state = data["phase"], data["state"]
        items = data["items"]
        done, total = items.get("done", 0), sum(items.values())
        queued = items.get("pending", 0)
        queue_percent = percent(done, total)
        if state == "complete" and not total:
            queue_percent = 100
        lines += [
            f"Этап: {PHASES.get(phase, phase)}  |  PID: {data['pid']}",
            f"Период UTC: {data['start_utc'][:10]} — {data['end_exclusive_utc'][:10]}",
            "",
            "Прогресс обработки всей найденной очереди",
            bar(queue_percent, min(32, max(10, width - 14))),
            f"Обработано: {number(done)} / {number(total)}  |  В очереди и в работе: {number(queued)}",
            f"Ошибок: {number(items.get('error', 0))}  |  Скорость: {data.get('rate', 0):.1f} объектов/с",
            "Общее число уточняется при обнаружении ответов; процент может уменьшаться.",
            "",
            "Поиск статей: покрытие выбранного периода",
            bar(percent(data["covered_seconds"], data["period_seconds"]), min(32, max(10, width - 14))),
        ]
        if phase == "discovery" and data.get("current_window"):
            window = data["current_window"]
            lines += [f"Сейчас: {utc_date(window['start'])} — {utc_date(window['end'])} UTC"]
        elif phase == "export":
            lines += [f"Архив: {bar(percent(data['exported'], data['export_total']), 20)}",
                      f"Записей в архиве: {number(data['exported'])} / {number(data['export_total'])}"]
        kinds = data["downloaded"]
        lines += [f"В выборке: статей {number(kinds.get('story', 0))}, комментариев {number(kinds.get('comment', 0))}",
                  "", "Сейчас обрабатываются:"]
        active = data.get("active", [])
        if active:
            for row in active[:max(1, min(8, height - 23))]:
                age = max(0, now - row["started_at"])
                root = f"  статья #{row['root_id']}" if row["kind"] == "comment" else ""
                lines.append(f"  {KINDS.get(row['kind'], row['kind'])} #{row['id']}{root}"
                             f"  |  {STATES.get(row['state'], row['state'])},"
                             f" попытка {row['attempt']}  |  {age:.0f} с")
        else:
            lines.append("  Поиск временного интервала…" if phase == "discovery" else "  Нет активных запросов")
        if data.get("last_object"):
            last = data["last_object"]
            lines += ["", f"Последний сохранённый: {KINDS.get(last['kind'], last['kind'])} #{last['id']}",
                      f"  {last['text']}"]
        if data.get("error"):
            lines += ["", f"Последняя ошибка: {data['error']}"]
        if state != "running":
            labels = {"complete": "Выгрузка завершена, итоговый items.jsonl.gz сохранён.",
                      "paused": "Загрузка приостановлена. Продолжение: start.cmd.",
                      "failed": "Загрузчик остановился с ошибкой. Проверь download-errors.log.",
                      "interrupted": "Загрузчик остановлен. Продолжение: start.cmd."}
            lines += ["", labels.get(state, state)]
        elif now - data["updated_at"] > 5:
            lines += ["", "Нет свежих обновлений. Возможно, загрузчик остановлен; проверь start.cmd."]
    lines += ["", "Q / Ctrl+C — закрыть только монитор. Скачивание продолжится."]
    return "\n".join(safe_line(line, width) for line in lines)


def read_snapshot(directory):
    try:
        data = json.loads((Path(directory) / "progress.json").read_text(encoding="utf-8"))
        if data.get("schema") != 1:
            return None
        return data
    except (OSError, ValueError):
        return None


def enable_ansi():
    if not sys.stdout.isatty():
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetStdHandle.restype = wintypes.HANDLE
        kernel.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        handle = kernel.GetStdHandle(-11)
        mode = wintypes.DWORD()
        return bool(kernel.GetConsoleMode(handle, ctypes.byref(mode))
                    and kernel.SetConsoleMode(handle, mode.value | 4))
    return True


def quit_pressed():
    if os.name == "nt":
        import msvcrt
        return msvcrt.kbhit() and msvcrt.getwch().lower() == "q"
    if sys.stdin.isatty():
        import select
        return bool(select.select([sys.stdin], [], [], 0)[0]) and sys.stdin.readline().strip().lower() == "q"
    return False


def watch(directory, *, interval=0.5, once=False):
    if not math.isfinite(interval) or interval < 0.2:
        raise ValueError("Monitor interval must be finite and at least 0.2 seconds")
    ansi = enable_ansi() if not once else False
    previous = None
    if ansi:
        sys.stdout.write("\x1b[2J\x1b[H\x1b[?25l")
    try:
        while True:
            data = read_snapshot(directory)
            if data is not None:
                previous = data
            size = shutil.get_terminal_size((100, 40))
            frame = render(previous, width=size.columns, height=size.lines)
            if ansi:
                sys.stdout.write("\x1b[H" + frame + "\x1b[J")
                sys.stdout.flush()
            else:
                print(frame, flush=True)
            if once or not sys.stdout.isatty() or quit_pressed():
                return 0
            time.sleep(interval)
    except KeyboardInterrupt:
        return 0
    finally:
        if ansi:
            sys.stdout.write("\x1b[?25h\n")
            sys.stdout.flush()
