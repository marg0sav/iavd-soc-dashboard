import json
from functools import cache
from os import getenv
from pathlib import Path

import pandas as pd

from soc_dashboard.domain.columns import Col
from soc_dashboard.domain.ml_model_metadata import MLModelMetadata
from soc_dashboard.inference.evaluation import build_prediction_table
from soc_dashboard.model.catboost_model import SocCatBoostModel, get_model_metadata_path
from soc_dashboard.model.random_forest_model import SocRandomForestModel
from soc_dashboard.model.verdict_model import SocVerdictModel
from soc_dashboard.repository import IncidentRepository
from soc_dashboard.service import IncidentService

PATH_TO_DATA = Path(
    getenv("SOC_DASHBOARD_DATA_PATH")
    or Path(__file__).resolve().parents[3] / "data" / "new_incidents_soc_1000.parquet"
)

PATH_TO_MODELS = Path(__file__).resolve().parents[3] / "ml_models"

PATH_TO_MODEL_DIRECTORY = PATH_TO_MODELS / "verdict"

PATH_TO_ML_MODEL_METADATA = PATH_TO_MODEL_DIRECTORY / "metadata.json"

PATH_TO_ML_MODEL_JOBLIB = PATH_TO_MODEL_DIRECTORY / "model.joblib"

PATH_TO_THRESHOLD_METRICS = PATH_TO_MODEL_DIRECTORY / "threshold_metrics.json"

PATH_TO_PURE_TEST_DATA = (
    Path(__file__).resolve().parents[3] / "data" / "pure_test.parquet"
)

PATH_TO_GROUP_INCIDENTS = (
    Path(__file__).resolve().parents[3] / "data" / "iavd_ml_dataset.parquet"
)

PATH_TO_CARD_GROUPS = (
    Path(__file__).resolve().parents[3] / "data" / "cards_practice.xlsx"
)


@cache
def get_incident_service() -> IncidentService:
    """Сервис инцидентов, общий для всех сессий: данные читаются один раз."""
    return IncidentService(IncidentRepository(PATH_TO_DATA))


@cache
def get_ml_model_paths() -> dict[str, Path]:
    """Артефакты моделей, доступные при запуске приложения."""
    root = PATH_TO_MODELS.resolve()
    return {
        path.relative_to(root).as_posix(): path
        for path in sorted(root.rglob("*.joblib"))
        if path.is_file() and path.resolve().is_relative_to(root)
    }


@cache
def get_ml_model_metadata(model_id: str | None = None) -> MLModelMetadata | None:
    metadata_path = PATH_TO_ML_MODEL_METADATA
    if model_id is not None:
        model_path = get_ml_model_paths().get(model_id)
        if model_path is None:
            return None
        metadata_path = get_model_metadata_path(model_path)

    try:
        with metadata_path.open(encoding="utf-8") as json_file:
            return MLModelMetadata.from_dict(json.load(json_file))
    except Exception:  # noqa: BLE001
        # NOTE: Сейчас считаем что нам норм с noqa BLE001.
        # TODO: logger?
        return None


@cache
def get_threshold_metrics(
    model_id: str | None = None,
) -> pd.DataFrame | None:
    """Метрики качества выбранной модели при различных порогах."""

    if model_id is None:
        model_path = PATH_TO_ML_MODEL_JOBLIB
    else:
        model_path = get_ml_model_paths().get(model_id)

    if model_path is None:
        return None

    if model_path.name == "model.joblib":
        metrics_path = model_path.with_name("threshold_metrics.json")
    else:
        metrics_path = model_path.with_name(f"{model_path.stem}_threshold_metrics.json")

    if not metrics_path.is_file():
        return None

    try:
        return pd.read_json(metrics_path)
    except (ValueError, OSError):
        return None


@cache
def get_pure_test_data_service() -> IncidentService | None:
    if not PATH_TO_PURE_TEST_DATA.is_file():
        return None

    return IncidentService(IncidentRepository(PATH_TO_PURE_TEST_DATA))


@cache
def get_ml_model(model_id: str | None = None) -> SocVerdictModel | None:
    model_path = (
        PATH_TO_ML_MODEL_JOBLIB
        if model_id is None
        else get_ml_model_paths().get(model_id)
    )
    if model_path is None or not model_path.is_file():
        return None

    metadata = get_ml_model_metadata(model_id)
    if metadata is not None and metadata.algorithm == "RandomForestClassifier":
        return SocRandomForestModel(model_path, threshold=metadata.threshold)

    return SocCatBoostModel(model_path.parent, model_name=model_path.name)


@cache
def get_dataset_results(
    dataset: str = "test",
    model_id: str | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame] | None:
    model = get_ml_model(model_id)
    if model is None:
        return None

    if dataset == "test":
        service = get_pure_test_data_service()
        if service is None:
            return None
        incidents = service.repository.get_all()
    else:
        incidents = get_group_incidents(int(dataset))

    if incidents is None or incidents.empty:
        return None

    predictions = build_prediction_table(
        incidents,
        model.predict_positive_probabilities(incidents),
        model.threshold,
    )

    if dataset != "test":
        predictions = (
            predictions.set_index(Col.ID).loc[incidents[Col.ID].tolist()].reset_index()
        )

    shap_matrix = model.get_shap_matrix(incidents)
    shap_matrix.index = incidents[Col.ID].astype(str).to_numpy()
    shap_matrix.index.name = Col.ID

    shap_values = pd.DataFrame(
        {
            "features": shap_matrix.columns,
            "shap_values": shap_matrix.abs().mean(axis=0).to_numpy(),
        }
    )

    return predictions, shap_values, shap_matrix


def get_incident_shap_values(
    entity_id: str, dataset: str = "test", model_id: str | None = None
) -> pd.DataFrame | None:
    ml_model = get_ml_model(model_id)
    service = (
        get_pure_test_data_service()
        if dataset == "test"
        else get_group_incident_service()
    )

    if ml_model is None or service is None:
        return None

    incidents = service.repository.get_all()
    features = incidents.loc[incidents[Col.ID] == entity_id]

    if features.empty:
        return None

    return ml_model.get_shap_values(features)


@cache
def get_card_groups() -> pd.DataFrame | None:
    if not PATH_TO_CARD_GROUPS.is_file():
        return None

    groups = pd.read_excel(
        PATH_TO_CARD_GROUPS,
        sheet_name="cards_practice",
        dtype={Col.ID: "string"},
    )

    groups = groups[["team", "rank_in_team", Col.ID]].copy()
    groups[Col.ID] = groups[Col.ID].str.strip()

    return groups.sort_values(["team", "rank_in_team"])


@cache
def get_group_incident_service() -> IncidentService | None:
    if not PATH_TO_GROUP_INCIDENTS.is_file():
        return None

    return IncidentService(IncidentRepository(PATH_TO_GROUP_INCIDENTS))


def get_group_incidents(team: int) -> pd.DataFrame | None:
    groups = get_card_groups()
    service = get_group_incident_service()

    if groups is None or service is None:
        return None

    selected_ids = groups.loc[groups["team"] == team, Col.ID]
    if selected_ids.empty:
        return None

    incidents = service.repository.get_all()
    missing_ids = selected_ids[~selected_ids.isin(incidents[Col.ID])]
    if not missing_ids.empty:
        raise ValueError(
            f"Не найдены карточки из набора {team}: {', '.join(missing_ids)}"
        )

    return incidents.set_index(Col.ID).loc[selected_ids.tolist()].reset_index()
