"""Weight sensitivity of the *ranking* (extends app.research.sensitivity with a full experiment).

Scores are recomputed from the rule engine's per-condition results, so every scenario costs only arithmetic.
Scoring methods for a soft condition result (missing results are left out, as in the app's score):
    linear    s = engine satisfaction (1 when met; partial credit by distance or trend hit ratio)
    binary    s = 1 when met, else 0
    discrete  s = full points when met, partial points when 0 < satisfaction < 1, fail points otherwise
Score = 100 × Σ wᵢ sᵢ ÷ Σ wᵢ over the conditions with data.

Ranking stability says how much the *order* depends on the chosen weights. It is not a measure of investment
risk: a stable rank can belong to a volatile stock.
"""

from __future__ import annotations

import copy
import math

import numpy as np

from app.indicators.dataset import Dataset
from app.lab import stats
from app.lab.selection import score_strategy
from app.rules.schema import StrategyDefinition

DISCLAIMER = ("排名穩定度只描述「企業排序對權重設定有多敏感」，不代表投資風險；排名穩定的企業股價仍可能大幅波動，"
              "不應解讀為風險較低。")


def _s(c: dict, method: str, pts: dict) -> float | None:
    if c["status"] == "missing" or c["satisfaction"] is None:
        return None
    sat = c["satisfaction"]
    if method == "linear":
        return sat
    if method == "binary":
        return 1.0 if c["status"] == "pass" else 0.0
    if c["status"] == "pass":
        return pts["full"]
    return pts["partial"] if 0 < sat < 1 else pts["fail"]


class Scorer:
    def __init__(self, rows: list[dict], soft_ids: list[str]):
        self.codes = [r["code"] for r in rows]
        self.names = {r["code"]: r["name"] for r in rows}
        self.rows = rows
        self.soft = soft_ids

    def matrix(self, method: str, pts: dict) -> np.ndarray:
        m = np.full((len(self.rows), len(self.soft)), np.nan)
        for i, r in enumerate(self.rows):
            for j, cid in enumerate(self.soft):
                v = _s(r["conditions"][cid], method, pts)
                if v is not None:
                    m[i, j] = v
        return m

    @staticmethod
    def scores(m: np.ndarray, w: np.ndarray) -> np.ndarray:
        have = ~np.isnan(m)
        num = np.where(have, m, 0) @ w
        den = have.astype(float) @ w
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.where(den > 0, 100 * num / den, np.nan)

    def ranking(self, sc: np.ndarray) -> list[str]:
        order = sorted(range(len(self.codes)), key=lambda i: (-(sc[i] if not math.isnan(sc[i]) else -1e9), self.codes[i]))
        return [self.codes[i] for i in order if not math.isnan(sc[i])]


def _compare(base: list[str], other: list[str], top_n: int) -> dict:
    pos_b = {c: k for k, c in enumerate(base)}
    common = [c for c in other if c in pos_b]
    pos_o = {c: k for k, c in enumerate(other)}
    tb, to = set(base[:top_n]), set(other[:top_n])
    return {"top_overlap": round(len(tb & to) / max(1, len(tb)), 4),
            "spearman": stats.spearman([pos_b[c] for c in common], [pos_o[c] for c in common])["rho"],
            "kendall": stats.kendall([pos_b[c] for c in common], [pos_o[c] for c in common])["tau"],
            "entered": sorted(to - tb), "left": sorted(tb - to),
            "max_rank_shift": max((abs(pos_b[c] - pos_o[c]) for c in common), default=0)}


def run(ds: Dataset, definition: dict, cfg: dict, industries=None, markets=None, progress=None, check=None) -> dict:
    d = copy.deepcopy(definition)
    d.setdefault("scoring", {})["soft_mode"] = "linear"  # graded satisfaction; methods are derived from it
    sd = StrategyDefinition.model_validate(d)
    if progress:
        progress("計算各企業的條件判定與評分…")
    rows = [r for r in score_strategy(ds, sd, industries, markets) if r["classification"] in ("full", "partial")]
    if check:
        check()
    from app.rules.engine import RuleEngine
    engine = RuleEngine(ds, sd)
    soft = [c for c in engine.conditions if c.type == "soft"]
    if not soft:
        raise ValueError("權重敏感度分析需要至少一個軟性條件（硬性條件不參與評分權重）。")
    if len(rows) < 2:
        raise ValueError("通過硬性條件的企業少於 2 家，無法比較排名。")
    soft_ids = [c.id for c in soft]
    labels = {c.id: engine.default_label(c) for c in soft}
    base_w = np.array([float((cfg.get("weights") or {}).get(c.id, c.weight)) for c in soft])
    if base_w.sum() <= 0:
        raise ValueError("權重總和必須大於 0。")
    top_n = int(cfg.get("top_n") or 10)
    method = cfg.get("method", "linear")
    pts = {"full": 1.0, "partial": 0.5, "fail": 0.0, **(cfg.get("discrete_points") or {})}
    sc = Scorer(rows, soft_ids)
    mats = {m: sc.matrix(m, pts) for m in ("linear", "binary", "discrete")}
    M = mats[method]
    base_scores = sc.scores(M, base_w)
    base = sc.ranking(base_scores)
    base_pos = {c: k + 1 for k, c in enumerate(base)}

    # one-at-a-time
    deltas = [float(x) for x in (cfg.get("deltas") or [0.1, 0.2, 0.5])]
    oat = []
    curves = []
    track = base[:top_n]
    for j, cid in enumerate(soft_ids):
        if check:
            check()
        factors = sorted({1.0} | {round(1 + s * dl, 6) for dl in deltas for s in (-1, 1) if 1 + s * dl >= 0})
        curve = {"condition_id": cid, "label": labels[cid], "factors": factors, "ranks": {c: [] for c in track}}
        for f in factors:
            w = base_w.copy()
            w[j] *= f
            if w.sum() <= 0:
                continue
            r = sc.ranking(sc.scores(M, w))
            pos = {c: k + 1 for k, c in enumerate(r)}
            for c in track:
                curve["ranks"][c].append(pos.get(c))
            if f != 1.0:
                oat.append({"condition_id": cid, "label": labels[cid], "factor": f, **_compare(base, r, top_n)})
        curves.append(curve)
    if progress:
        progress("單一權重變動完成")

    # several weights at once (user scenarios)
    multi = []
    for k, scen in enumerate(cfg.get("scenarios") or []):
        w = np.array([float(scen.get("weights", {}).get(cid, base_w[j])) for j, cid in enumerate(soft_ids)])
        if w.sum() <= 0:
            multi.append({"name": scen.get("name") or f"情境 {k + 1}", "error": "權重總和必須大於 0"})
            continue
        r = sc.ranking(sc.scores(M, w))
        multi.append({"name": scen.get("name") or f"情境 {k + 1}", "weights": dict(zip(soft_ids, w.tolist())),
                      **_compare(base, r, top_n), "top": r[:top_n]})

    # Monte Carlo
    mc_cfg = cfg.get("monte_carlo") or {}
    mc = None
    n_sims = int(mc_cfg.get("n", 0) or 0)
    if n_sims > 0:
        seed = int(mc_cfg.get("seed", 42))
        spread = float(mc_cfg.get("spread", 0.5))
        rng = np.random.default_rng(seed)
        ranks = {c: [] for c in base}
        top_hits = {c: 0 for c in base}
        overlaps, rhos, taus = [], [], []
        for s in range(n_sims):
            if check and s % 10 == 0:
                check()
            if progress and s % max(1, n_sims // 20) == 0:
                progress(f"Monte Carlo {s}/{n_sims}", s, n_sims)
            w = base_w * rng.uniform(max(0.0, 1 - spread), 1 + spread, size=len(base_w))
            if w.sum() <= 0:
                continue
            r = sc.ranking(sc.scores(M, w))
            pos = {c: k + 1 for k, c in enumerate(r)}
            for c in base:
                if c in pos:
                    ranks[c].append(pos[c])
            for c in r[:top_n]:
                top_hits[c] = top_hits.get(c, 0) + 1
            cmp = _compare(base, r, top_n) if s < 300 else {"top_overlap": len(set(base[:top_n]) & set(r[:top_n])) / max(1, top_n)}
            overlaps.append(cmp["top_overlap"])
            if "spearman" in cmp:
                rhos.append(cmp["spearman"])
                taus.append(cmp["kendall"])
        per = []
        for c in base:
            rs = ranks[c]
            per.append({"code": c, "name": sc.names[c], "base_rank": base_pos[c],
                        "mean_rank": round(float(np.mean(rs)), 3) if rs else None,
                        "rank_std": round(float(np.std(rs, ddof=1)), 3) if len(rs) > 1 else None,
                        "min_rank": min(rs) if rs else None, "max_rank": max(rs) if rs else None,
                        "top_n_freq": round(top_hits.get(c, 0) / n_sims, 4)})
        per.sort(key=lambda x: (x["mean_rank"] if x["mean_rank"] is not None else 1e9))
        mc = {"n": n_sims, "seed": seed, "spread": spread, "companies": per,
              "top_overlap": stats.describe(overlaps), "spearman": stats.describe(rhos), "kendall": stats.describe(taus),
              "stable": [x for x in per if x["top_n_freq"] >= 0.9],
              "sensitive": [x for x in per if x["base_rank"] <= top_n and x["top_n_freq"] < 0.5],
              "note": f"每次模擬將每個權重乘上 [{max(0.0, 1 - spread):g}, {1 + spread:g}] 的均勻亂數；"
                      f"排名相關係數以前 300 次模擬計算。"}

    # scoring methods compared (same weights)
    method_rank = {m: sc.ranking(sc.scores(mats[m], base_w)) for m in ("binary", "discrete", "linear")}
    methods = {"rankings": {m: r[:max(top_n, 20)] for m, r in method_rank.items()},
               "pairs": [{"a": a, "b": b, **{k: v for k, v in _compare(method_rank[a], method_rank[b], top_n).items()
                                              if k in ("top_overlap", "spearman", "kendall", "max_rank_shift")}}
                         for a, b in (("binary", "discrete"), ("binary", "linear"), ("discrete", "linear"))],
               "discrete_points": pts}

    return {"method": method, "top_n": top_n, "conditions": [{"id": cid, "label": labels[cid], "weight": float(base_w[j])}
                                                             for j, cid in enumerate(soft_ids)],
            "population": len(rows), "base_ranking": [{"code": c, "name": sc.names[c], "rank": k + 1,
                                                       "score": round(float(base_scores[sc.codes.index(c)]), 4)}
                                                      for k, c in enumerate(base)],
            "one_at_a_time": oat, "curves": curves, "multi": multi, "monte_carlo": mc, "methods": methods,
            "disclaimer": DISCLAIMER}
