from pathlib import Path

import joblib
import numpy as np
import pandas as pd


class SocRandomForestModel:
    def __init__(self, path: Path, *, threshold: float):
        self._model = joblib.load(path)
        self._threshold = threshold
        self._feature_names = self._model.feature_names_in_.tolist()
        self._positive_index = self._model.classes_.tolist().index(1)

    @property
    def threshold(self) -> float:
        return self._threshold

    def predict_positive_probability(self, features: pd.DataFrame) -> float:
        return float(self.predict_positive_probabilities(features)[0])

    def predict_positive_probabilities(self, features: pd.DataFrame) -> np.ndarray:
        prepared = features[self._feature_names].astype("string").fillna("Missing")
        return self._model.predict_proba(prepared)[:, self._positive_index]

    def get_shap_matrix(self, features: pd.DataFrame) -> pd.DataFrame:
        return pd.DataFrame(index=features.index)

    def get_shap_values(self, features: pd.DataFrame) -> None:
        return None
