"""Lightweight labels and optional offline distribution statistics."""
def label_from_score(s, thr=0.12):
    if s > thr:
        return 1
    if s < -thr:
        return -1
    return 0

def compute_corpus_summary(rows, mode, thr=0.12):
    import numpy as np

    labels = np.array([r[1] for r in rows], dtype=float)
    total = len(labels)
    pos = int((labels == 1).sum())
    neg = int((labels == -1).sum())
    neu = int((labels == 0).sum())

    summary = {
        "n_total": total,
        "n_pos": pos,
        "n_neg": neg,
        "n_neu": neu,
        "pos_share": round(pos / total, 6),
        "neg_share": round(neg / total, 6),
        "neu_share": round(neu / total, 6),
        "polarity_ratio": round((pos - neg) / max(pos + neg, 1), 6),
        "mean_label": round(float(labels.mean()), 6),
    }

    col = np.array([r[2] for r in rows], dtype=float)

    if mode in ("lexicon", "vader"):
        scores = col
        summary.update({
            "mean_score": round(float(scores.mean()), 6),
            "median_score": round(float(np.median(scores)), 6),
            "std_score": round(float(scores.std(ddof=0)), 6),
            "mean_abs_score": round(float(np.mean(np.abs(scores))), 6),
            "p25_score": round(float(np.percentile(scores, 25)), 6),
            "p75_score": round(float(np.percentile(scores, 75)), 6),
            "strong_fraction": round(float((np.abs(scores) >= thr).mean()), 6),
        })
        summary["sentiment_index"] = summary["mean_score"]
    else:
        conf = col
        summary.update({
            "avg_confidence": round(float(conf.mean()), 6),
            "median_confidence": round(float(np.median(conf)), 6),
            "p25_confidence": round(float(np.percentile(conf, 25)), 6),
            "p75_confidence": round(float(np.percentile(conf, 75)), 6),
        })
        summary["sentiment_index"] = summary["mean_label"]

    return summary

