"""Train the filter that separates real open problems from limits of a single study.

Usage: python tools/train_filter.py vectors.json
where vectors.json maps the keys of filter_labels.json to their vectors (S3 Vectors get_vectors).
Needs numpy and scikit-learn. Writes src/radar/problem_filter.json, a plain linear model,
so that the Lambda needs neither library.
"""
import json
import math
import pathlib
import sys

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_score, recall_score
from sklearn.model_selection import cross_val_predict

CUT = 0.6  # probability from which a limitation is kept; higher keeps fewer, cleaner ones
TOOLS = pathlib.Path(__file__).parent


def main(vectors_path):
    labels = json.loads((TOOLS / "filter_labels.json").read_text(encoding="utf-8"))
    vectors = json.loads(pathlib.Path(vectors_path).read_text())
    x = np.array([vectors[row["key"]] for row in labels])
    y = np.array([row["label"] == "problem" for row in labels])
    model = LogisticRegression(C=10, class_weight="balanced", max_iter=2000)
    guess = cross_val_predict(model, x, y, cv=5, method="predict_proba")[:, 1] >= CUT
    print(f"{len(y)} labels, {y.sum()} problems, precision {precision_score(y, guess):.2f}, "
          f"recall {recall_score(y, guess):.2f} (5-fold cross-validation)")
    model.fit(x, y)
    output = {"weights": [round(float(w), 5) for w in model.coef_[0]],
              "threshold": round(math.log(CUT / (1 - CUT)) - float(model.intercept_[0]), 5)}
    (TOOLS.parent / "src/radar/problem_filter.json").write_text(json.dumps(output), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
