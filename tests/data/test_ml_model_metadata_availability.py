import json

import pytest

from soc_dashboard.data import data
from soc_dashboard.domain.ml_model_metadata import MLModelMetadata

METADATA = {
    "task": "Решён или False Positive",
    "algorithm": "CatBoostClassifier",
    "trained_at": "2026-11-08T16:55:31+00:00",
    "data": {"file": "iavd_ml_dataset.parquet", "rows": 196969},
    "features": ["Критичность", "hour"],
    "threshold": 0.7,
    "metrics": {
        "accuracy": 0.8795,
        "precision": 0.5988,
        "recall": 0.6683,
        "f1": 0.6316,
    },
    "confusion_matrix": {"tn": 22114, "fp": 2088, "fn": 1376, "tp": 2971},
}


@pytest.fixture
def metadata_path(tmp_path, monkeypatch):
    # Делаем mock-данные вместо реальных и подменяем реальный путь через monkeypatch.
    path = tmp_path / "metadata.json"
    monkeypatch.setattr(data, "PATH_TO_ML_MODEL_METADATA", path)

    # @cache запоминает результат между тестами. Чистим его.
    data.get_ml_model_metadata.cache_clear()
    yield path
    data.get_ml_model_metadata.cache_clear()


def test_returns_none_without_file(metadata_path):
    assert data.get_ml_model_metadata() is None


@pytest.mark.parametrize("model_count", [0, 1, 2])
def test_reads_metadata_file(metadata_path, monkeypatch, model_count):
    metadata_path.write_text(json.dumps(METADATA, ensure_ascii=False), encoding="utf-8")
    model_paths = {}
    for index in range(1, model_count + 1):
        path = metadata_path.with_name(f"model{index}.joblib")
        path.touch()
        model_paths[path.name] = path
    monkeypatch.setattr(data, "get_ml_model_paths", lambda: model_paths)

    expected = None if model_count == 2 else MLModelMetadata.from_dict(METADATA)
    assert data.get_ml_model_metadata(next(iter(model_paths), None)) == expected
