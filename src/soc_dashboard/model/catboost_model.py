import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from catboost import Pool

_FEATURE_LABELS = {
    "categoryMain": "Основная категория события",
    "categoryLow": "Категория нижнего уровня",
    "categoryHigh": "Категория верхнего уровня",
    "Команда": "Командная строка",
    "Имя файла-IRP": "Имя файла в карточке IRP",
    "Файловый ресурс": "Файловый объект события",
    "object.name": "Имя объекта события",
    "object": "Тип объекта события",
    "processName": "Имя процесса",
    "commandName": "Имя утилиты из команды",
}

_INPUT_ALIASES = _FEATURE_LABELS | {
    label: name for name, label in _FEATURE_LABELS.items()
}


def get_model_metadata_path(model_path: Path) -> Path:
    directory_metadata = model_path.with_name("metadata.json")
    if model_path.name == "model.joblib":
        return directory_metadata

    model_metadata = model_path.with_suffix(".json")
    if model_metadata.is_file():
        return model_metadata

    # Общие метаданные подходят переименованной модели, если она одна в каталоге.
    if directory_metadata.is_file() and not any(
        sibling != model_path and sibling.is_file()
        for sibling in model_path.parent.glob("*.joblib")
    ):
        return directory_metadata

    return model_metadata


class SocCatBoostModel:
    def __init__(self, artifact_dir: Path, *, model_name: str = "model.joblib"):
        model_path = artifact_dir / model_name
        self._model = joblib.load(model_path)
        self._feature_names = list(self._model.feature_names_)

        self._categorical_features = [
            self._feature_names[i] for i in self._model.get_cat_feature_indices()
        ]
        self._text_features = [
            self._feature_names[i] for i in self._model.get_text_feature_indices()
        ]

        classes = list(self._model.classes_)
        self._positive_index = classes.index(1)

        metadata_path = get_model_metadata_path(model_path)
        if metadata_path.is_file():
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            self._threshold = float(metadata["threshold"])
        else:
            self._threshold = self._model.get_probability_threshold()

    @property
    def feature_names(self) -> list[str]:
        return self._feature_names.copy()

    @property
    def categorical_features(self) -> list[str]:
        return self._categorical_features.copy()

    @property
    def threshold(self) -> float:
        return self._threshold

    def predict_positive_probability(self, features: pd.DataFrame) -> float:
        return float(self.predict_positive_probabilities(features)[0])

    def predict_positive_probabilities(self, features: pd.DataFrame) -> np.ndarray:
        """Вероятность класса "Решён" для каждой строки features."""
        # Лишние столбцы отбрасываем, порядок - как при обучении
        return self._model.predict_proba(self._make_pool(features))[
            :, self._positive_index
        ]

    def _make_pool(self, features: pd.DataFrame) -> Pool:
        columns = [
            name if name in features.columns else _INPUT_ALIASES.get(name, name)
            for name in self._feature_names
        ]
        prepared = features[columns].copy()
        prepared.columns = self._feature_names

        for column in [*self._categorical_features, *self._text_features]:
            prepared[column] = prepared[column].astype("string").fillna("Missing")

        return Pool(
            prepared,
            cat_features=self._categorical_features,
            text_features=self._text_features,
        )

    def get_shap_values(self, features: pd.DataFrame) -> pd.DataFrame:
        pool = self._make_pool(features)
        shap_value = self._model.get_feature_importance(pool, type="ShapValues")[0]

        labels = [_FEATURE_LABELS.get(name, name) for name in self._feature_names]
        return pd.DataFrame({"features": labels, "shap_values": shap_value[:-1]})

    def get_shap_matrix(self, features: pd.DataFrame) -> pd.DataFrame:
        """SHAP-значения каждого признака для каждой карточки."""
        pool = self._make_pool(features)

        shap_values = self._model.get_feature_importance(
            pool, type="ShapValues"
        )

        labels = [
            _FEATURE_LABELS.get(name, name)
            for name in self._feature_names
        ]

        return pd.DataFrame(
            shap_values[:, :-1],
            columns=labels,
            index=features.index,
        )

    def get_group_shap_values(
        self, features: pd.DataFrame
    ) -> pd.DataFrame:
        """Средний модуль вклада каждого признака по группе карточек."""
        shap_matrix = self.get_shap_matrix(features)

        return pd.DataFrame(
            {
                "features": shap_matrix.columns,
                "shap_values": shap_matrix.abs().mean(axis=0).to_numpy(),
            }
        )
