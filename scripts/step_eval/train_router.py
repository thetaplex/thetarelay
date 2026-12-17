# /// script
# dependencies = ["scikit-learn", "numpy"]
# ///
"""Offline test: can a small model on structural features predict Opus's triage verdict?

Reads turn logs, labels rows that have a triage_verdict (easy=1, did_step=0), uses the
request-time `features` the proxy logged (no reply fields, no p_easy: it is the model's own
output), and compares out-of-fold AUC of logistic regression and a gradient boosted tree,
grouped by task (GroupKFold, 5 folds). Exports the logistic model as the built-in judge's weights.

Selection bias: in hybrid arms triage only runs when p_easy < threshold, so those rows
cover only steps the judge did not call clearly easy. The triage-label arm triages every step.

Run: uv run scripts/step_eval/train_router.py [results/turns dir] [--out weights.json]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ARMS = ["opus-haiku", "opus-haiku-t08", "opus-haiku-t08-confirm", "triage-label"]
ap = argparse.ArgumentParser()
ap.add_argument("root", nargs="?", default="scripts/swebench_eval/results/turns")
ap.add_argument(
    "--out",
    default=str(Path(__file__).resolve().parents[2] / "src/thetarelay/judge_weights.json"),
    help="where to write the exported weights",
)
args = ap.parse_args()
root = Path(args.root)

rows_out: list[tuple[dict, bool, str]] = []  # (features, easy, task)
for arm in ARMS:
    for f in sorted((root / arm).glob("*.jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line) if line.strip() else {}
            if r.get("triage_verdict") in ("easy", "did_step") and isinstance(
                r.get("features"), dict
            ):
                rows_out.append((r["features"], r["triage_verdict"] == "easy", f.stem))
if not rows_out:
    sys.exit(f"no labelled rows with logged `features` under {root}")
names = list(rows_out[0][0])
X = np.array([[o[0].get(n, np.nan) for n in names] for o in rows_out], dtype=float)
y = np.array([o[1] for o in rows_out], dtype=int)
g = np.array([o[2] for o in rows_out])
print(f"{len(y)} labelled rows from {len(set(g))} tasks; easy rate {y.mean():.3f} ({y.sum()} easy)")
print("NOTE: hybrid-arm rows only cover steps with p_easy < threshold; triage-label covers all.")
print(f"{len(names)} features: {', '.join(names)}\n")

models = {
    "logistic": make_pipeline(
        SimpleImputer(strategy="median", keep_empty_features=True),
        StandardScaler(),
        LogisticRegression(max_iter=1000),
    ),
    "gbt": HistGradientBoostingClassifier(max_depth=3, max_iter=100, learning_rate=0.05),
}
scores = {}
for name, m in models.items():
    oof = np.zeros(len(y))
    for tr, te in GroupKFold(5).split(X, y, g):
        oof[te] = m.fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]
    scores[name] = oof

for name, s in scores.items():
    k = int(y.sum())
    pred = np.zeros(len(y), bool)
    pred[np.argsort(-s)[:k]] = True  # same share predicted easy as true easy rate
    tp = int((pred & (y == 1)).sum())
    top = {q: y[np.argsort(-s)[: int(len(y) * q)]].mean() for q in (0.1, 0.2)}
    print(
        f"{name:17s} AUC {roc_auc_score(y, s):.3f}  @top-{k}: precision {tp / k:.3f} "
        f"false-easy {int((pred & (y == 0)).sum())}  precision top10% {top[0.1]:.2f} "
        f"top20% {top[0.2]:.2f}"
    )

rng = np.random.default_rng(0)
tasks = np.unique(g)
idx = {t: np.flatnonzero(g == t) for t in tasks}
samples = [np.concatenate([idx[t] for t in rng.choice(tasks, len(tasks))]) for _ in range(1000)]
samples = [i for i in samples if y[i].min() != y[i].max()]
for base in ("logistic",):
    auc = roc_auc_score
    d = [auc(y[i], scores["gbt"][i]) - auc(y[i], scores[base][i]) for i in samples]
    lo, hi = np.percentile(d, [2.5, 97.5])
    print(f"AUC gbt - {base}: {np.mean(d):+.3f}, 95% CI [{lo:+.3f}, {hi:+.3f}] (task bootstrap)")

lr = models["logistic"].fit(X, y)
coef = lr[-1].coef_[0]
print("\nTop 10 logistic coefficients (scaled features):")
for i in np.argsort(-abs(coef))[:10]:
    print(f"  {names[i]:20s} {coef[i]:+.3f}")
gb = models["gbt"].fit(X, y)
pi = permutation_importance(gb, X, y, scoring="roc_auc", n_repeats=5, random_state=0)
print("\nTop 10 GBT permutation importances (AUC drop, in-sample fit):")
for i in np.argsort(-pi.importances_mean)[:10]:
    print(f"  {names[i]:20s} {pi.importances_mean[i]:.3f}")

# Export: logistic on all rows, scaler folded into the weights, for the built-in judge.
if np.isnan(X).any():
    sys.exit("NaN in feature columns: the export drops the imputer")
sc = StandardScaler().fit(X)
clf = LogisticRegression(max_iter=1000).fit(sc.transform(X), y)
w = clf.coef_[0] / sc.scale_
b = float(clf.intercept_[0] - (clf.coef_[0] * sc.mean_ / sc.scale_).sum())
note = f"{len(y)} rows, {len(set(g))} tasks, arms {'+'.join(ARMS)}, label: Opus triage verdict"
out = Path(args.out)
out.write_text(
    json.dumps(
        {"features": names, "weights": [float(x) for x in w], "bias": b, "trained_on": note},
        indent=1,
    )
    + "\n"
)
print(f"\nwrote {out}")
print("\nlogistic, out-of-fold: threshold, share of rows above, precision of easy")
for t in (0.5, 0.6, 0.7, 0.8):
    m = scores["logistic"] > t
    prec = y[m].mean() if m.any() else float("nan")
    print(f"  {t:.1f}  share {m.mean():.3f}  precision {prec:.3f}  ({int(m.sum())} rows)")
