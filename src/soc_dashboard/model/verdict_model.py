from typing import Protocol

import numpy as np
import pandas as pd


class SocVerdictModel(Protocol):
    @property
    def threshold(self) -> float: ...

    def predict_positive_probability(self, features: pd.DataFrame) -> float: ...

    def predict_positive_probabilities(self, features: pd.DataFrame) -> np.ndarray: ...

    def get_shap_matrix(self, features: pd.DataFrame) -> pd.DataFrame:
        """Строка для каждой карточки. Без SHAP столбцы отсутствуют."""
        ...

    def get_shap_values(self, features: pd.DataFrame) -> pd.DataFrame | None: ...
