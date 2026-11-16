"""Plot training and validation loss over XGBoost boosting rounds."""

from __future__ import annotations

import importlib
import json
from datetime import datetime
from pathlib import Path

import numpy as np

from lecture_helper.international_experiment import read_examples


def main() -> None:
    vectorizer_class = importlib.import_module('sklearn.feature_extraction').DictVectorizer
    classifier_class = importlib.import_module('xgboost').XGBClassifier
    rows, _ = read_examples()
    train = [row for row in rows if row.scheduled_at < datetime(2026, 4, 1)]
    valid = [row for row in rows if datetime(2026, 4, 1) <= row.scheduled_at < datetime(2026, 6, 1)]
    vectorizer = vectorizer_class(sparse=False, dtype=np.float32)
    x_train = vectorizer.fit_transform([row.features for row in train])
    x_valid = vectorizer.transform([row.features for row in valid])
    y_train = np.array([row.label for row in train])
    y_valid = np.array([row.label for row in valid])
    model = classifier_class(
        n_estimators=60, max_depth=4, learning_rate=0.08, subsample=0.9,
        colsample_bytree=0.9, min_child_weight=25, n_jobs=2, random_state=42,
        eval_metric='logloss',
    )
    model.fit(x_train, y_train, eval_set=[(x_train, y_train), (x_valid, y_valid)], verbose=False)
    result = model.evals_result()
    iterations = [1, 10, 20, 30, 40, 50, 60]
    data = {
        'training_rows': len(train), 'validation_rows': len(valid),
        'train_end': '2026-03-31', 'validation_start': '2026-04-01',
        'validation_end': '2026-05-31', 'metric': 'log_loss', 'iterations': iterations,
        'training': [result['validation_0']['logloss'][i - 1] for i in iterations],
        'validation': [result['validation_1']['logloss'][i - 1] for i in iterations],
    }
    output = Path('var/report_work/learning_curve.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, indent=2))
    print(json.dumps(data))


if __name__ == '__main__':
    main()
