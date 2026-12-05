import { useState } from "react";
import { Link } from "react-router-dom";

import { useTechList, useTechProfile } from "../api/queries";
import { formatInt } from "../lib/format";
import styles from "./ContextAtlas.module.css";

/** The actual stored t-SNE projection; edges come from model neighbors, never invented. */
export function ContextAtlas() {
  const [selected, setSelected] = useState("rust");
  const list = useTechList("stories", 1);
  const profile = useTechProfile(selected);
  const points = (list.data ?? []).filter((t) => t.stories >= 30 && t.map_x != null && t.map_y != null);
  const xs = points.map((t) => t.map_x as number), ys = points.map((t) => t.map_y as number);
  const x = (n: number) => 38 + (n - Math.min(...xs)) / (Math.max(...xs) - Math.min(...xs) || 1) * 434;
  const y = (n: number) => 38 + (n - Math.min(...ys)) / (Math.max(...ys) - Math.min(...ys) || 1) * 252;
  const chosen = points.find((t) => t.key === selected);
  const neighbors = new Set(profile.data?.key === selected ? profile.data.neighbors.slice(0, 5).map((t) => t.key) : []);
  const labels: { key: string; name: string; x: number; y: number; width: number }[] = [];
  const priority = [...points].sort((a, b) => Number(b.key === selected) - Number(a.key === selected) || b.stories - a.stories);
  for (const point of priority) {
    if (labels.length >= 8) break;
    const px = x(point.map_x as number), py = y(point.map_y as number), width = point.name.length * 12 + 12;
    const lx = Math.min(px + 10, 500 - width), ly = py - 11;
    if (!labels.some((l) => lx < l.x + l.width + 10 && lx + width + 10 > l.x && Math.abs(ly - l.y) < 24)) {
      labels.push({ key: point.key, name: point.name, x: lx, y: ly, width });
    }
  }
  return <section className={styles.atlas} aria-labelledby="atlas-title">
    <div className={styles.head}><h2 id="atlas-title">Контексты обсуждений</h2><Link to="/explore">Открыть карту →</Link></div>
    {list.isError ? <div className={styles.loading} role="status"><p>Не удалось загрузить карту.</p>
      <button type="button" onClick={() => void list.refetch()}>Повторить загрузку</button></div>
      : list.isPending ? <div className={styles.loading} role="status">Загружаем карту…</div> : !points.length
      ? <div className={styles.loading}>Карта появится после расчёта модели.</div>
      : <svg viewBox="0 0 510 325" role="group" aria-label="Семантическая карта технологий" className={styles.plot}>
        {chosen && points.filter((p) => neighbors.has(p.key)).map((p) => <line key={`edge-${p.key}`}
          x1={x(chosen.map_x as number)} y1={y(chosen.map_y as number)} x2={x(p.map_x as number)} y2={y(p.map_y as number)} />)}
        {points.map((point) => <a key={point.key} href={`/tech/${point.key}`}
          aria-label={`${point.name}: ${formatInt(point.stories)} статей`}
          onFocus={() => setSelected(point.key)} onPointerEnter={() => setSelected(point.key)}>
          {point.key === selected && <circle className={styles.halo} cx={x(point.map_x as number)} cy={y(point.map_y as number)} r="16" />}
          <circle className={point.key === selected ? styles.selected : neighbors.has(point.key) ? styles.neighbor : styles.point}
            cx={x(point.map_x as number)} cy={y(point.map_y as number)} r={point.key === selected ? 6 : 3.5} />
          <title>{point.name}: {formatInt(point.stories)} статей</title>
        </a>)}
        {labels.map((label) => <text key={label.key} x={label.x} y={label.y}
          className={label.key === selected ? styles.selectedLabel : undefined} aria-hidden="true">{label.name}</text>)}
      </svg>}
    <div className={styles.foot}>
      <span>{chosen ? <><Link to={`/tech/${chosen.key}`}>{chosen.name}</Link><span className={styles.count}> {formatInt(chosen.stories)} статей</span></> : "Word2Vec · t-SNE"}</span>
      <Link to="/methodology">Как читать карту</Link>
    </div>
  </section>;
}
