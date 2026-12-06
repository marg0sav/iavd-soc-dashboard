from datetime import datetime

import pandas as pd
import taipy.gui.builder as tgb

from soc_dashboard.analytics import (
    build_confusion_matrix_figure,
    build_group_shap_figure,
    build_shap_figure,
)
from soc_dashboard.data.data import (
    get_card_groups,
    get_dataset_results,
    get_group_incident_service,
    get_incident_shap_values,
    get_ml_model_metadata,
    get_ml_model_paths,
    get_pure_test_data_service,
)
from soc_dashboard.domain.columns import Col
from soc_dashboard.inference.evaluation import PredictionCol, PredictionResult
from soc_dashboard.service import empty_card

# Берем либо model.joblib либо следующую которую смогли найти.
DEFAULT_MODEL = "verdict/model.joblib"
model_options = list(get_ml_model_paths())
default_model = (
    DEFAULT_MODEL if DEFAULT_MODEL in model_options else next(iter(model_options), "")
)
selected_model = default_model

METRIC_LABELS = ("Accuracy", "Precision", "Recall", "F1")


def get_model_summary(model_id):
    metadata = get_ml_model_metadata(model_id)
    if metadata is None:
        return dict.fromkeys(METRIC_LABELS, ""), "", None, ""

    metrics = {
        label: getattr(metadata.metrics, label.lower()) for label in METRIC_LABELS
    }
    trained_at = datetime.fromisoformat(metadata.trained_at)
    rows = f"{metadata.data.rows:,}".replace(",", " ")
    details = (
        f"- **Название задачи:** {metadata.task}\n"
        f"- **Алгоритм модели:** {metadata.algorithm}\n"
        f"- **Обучена:** {trained_at:%d.%m.%Y %H:%M} UTC\n"
        f"- **Размер выборки:** {rows}\n"
        f"- **Датасет:** {metadata.data.file}\n"
        f"- **Порог:** {metadata.threshold}"
    )
    confusion_note = f"(Тестовая выборка, порог={metadata.threshold})"
    return (
        metrics,
        details,
        build_confusion_matrix_figure(metadata.confusion_matrix),
        confusion_note,
    )


model_metrics, model_details, confusion_figure, confusion_note = get_model_summary(
    selected_model
)
# Выключаем plotly инстурменты.
confusion_chart_config = {"displayModeBar": False, "responsive": True}

# Тестовый набор выбран по умолчанию.
selected_dataset = "test"
card_groups = get_card_groups()
dataset_options = [("test", "Тестовый набор")]

if card_groups is not None:
    dataset_options.extend(
        (str(team), f"Набор {team}") for team in sorted(card_groups["team"].unique())
    )

empty_predictions_df = pd.DataFrame(
    {
        Col.ID: pd.Series(dtype="string"),
        Col.CREATED: pd.Series(dtype="datetime64[ns, UTC]"),
        Col.NAME: pd.Series(dtype="string"),
        Col.SEVERITY: pd.Series(dtype="string"),
        PredictionCol.PROBABILITY: pd.Series(dtype="float64"),
        PredictionCol.PREDICTED: pd.Series(dtype="string"),
        PredictionCol.ACTUAL: pd.Series(dtype="string"),
        PredictionCol.RESULT: pd.Series(dtype="string"),
    }
)


def get_dataset_view(dataset, model_id):
    message = (
        "Нет модели или данных для выбранного набора."
        if model_id
        else "В ml_models нет файлов моделей."
    )
    try:
        results = get_dataset_results(dataset, model_id)
    except ValueError as error:
        message = str(error)
    except Exception:  # noqa: BLE001
        message = "Не удалось получить прогнозы модели."
    else:
        if results is not None:
            predictions, shap_values = results
            return predictions, build_group_shap_figure(shap_values), ""
    return empty_predictions_df.copy(), None, message


predictions_df, dataset_shap_figure, dataset_message = get_dataset_view(
    selected_dataset, selected_model
)

# Подсветка строк, где модель ошиблась
PREDICTION_ROW_CLASSES = {
    PredictionResult.MISSED: "prediction-missed",
    PredictionResult.FALSE_ALARM: "prediction-false",
}


def prediction_row_class(state, index, row):
    return PREDICTION_ROW_CLASSES.get(row[PredictionCol.RESULT], "")


# Карточка инцидента по клику на строку: так же, как в очереди дашборда
card_df = empty_card()
card_open = False
selected_title = "Выберите инцидент"
shap_figure = None
shap_available = False


def format_incident_name(state, value, index, row, column_name):
    if pd.isna(value):
        return ""

    text = str(value)
    return text if len(text) <= 40 else text[:39] + "…"


def on_selection_changed(state, var_name, value):
    if var_name == "selected_model":
        state.selected_model = value or default_model
        (
            state.model_metrics,
            state.model_details,
            state.confusion_figure,
            state.confusion_note,
        ) = get_model_summary(state.selected_model)
    else:
        state.selected_dataset = value or "test"

    state.card_open = False
    (
        state.predictions_df,
        state.dataset_shap_figure,
        state.dataset_message,
    ) = get_dataset_view(state.selected_dataset, state.selected_model)


def load_incident(state, entity_id):
    incident_service = (
        get_pure_test_data_service()
        if state.selected_dataset == "test"
        else get_group_incident_service()
    )

    if incident_service is None:
        state.card_open = False
        return

    state.card_df = incident_service.get_card(entity_id)
    state.selected_title = f"Инцидент {entity_id}"

    shap_df = get_incident_shap_values(
        entity_id, dataset=state.selected_dataset, model_id=state.selected_model
    )
    state.shap_available = shap_df is not None
    state.shap_figure = build_shap_figure(shap_df) if state.shap_available else None
    state.card_open = True


def on_row_selected(state, var_name, payload):
    index = payload.get("index")

    if index in state.predictions_df.index:
        entity_id = state.predictions_df.loc[index, Col.ID]
        load_incident(state, entity_id)


def close_card(state):
    state.card_open = False


with tgb.Page() as ml_page, tgb.part(class_name="soc-dashboard soc-ml-page"):
    with tgb.part(class_name="soc-toolbar"):
        tgb.text("## Модель", mode="md")

        tgb.selector(
            "{selected_model}",
            lov=model_options,
            label="Модель",
            dropdown=True,
            value_by_id=True,
            active=bool(model_options),
            width="240px",
            on_change=on_selection_changed,
        )

        tgb.selector(
            "{selected_dataset}",
            lov=dataset_options,
            label="Набор карточек",
            dropdown=True,
            value_by_id=True,
            width="240px",
            on_change=on_selection_changed,
        )

    with tgb.part(render="{bool(selected_model) and not model_details}"):
        tgb.text("Для выбранной модели нет метаданных.")

    with tgb.part(
        class_name="soc-metrics",
        render="{bool(model_details) and selected_dataset == 'test'}",
    ):
        for label in METRIC_LABELS:
            with tgb.part(class_name="soc-metric"):
                tgb.text(label, class_name="metric-label")
                tgb.text(f"{{model_metrics[{label!r}]}}", class_name="metric-value")

        with tgb.part(class_name="soc-panel soc-ml-list"):
            with tgb.part(class_name="soc-toolbar"):
                tgb.text("## Метаданные модели:", mode="md")

            tgb.text("{model_details}", mode="md")

        with tgb.part(class_name="soc-panel soc-ml-confusion"):
            with tgb.part(class_name="soc-toolbar"):
                tgb.text("## Матрица ошибок:", mode="md")

            tgb.chart(
                figure="{confusion_figure}",
                width="100%",
                height="260px",
                plot_config="{confusion_chart_config}",
            )
            tgb.text("{confusion_note}", class_name="soc-panel-note")

    with (
        tgb.part(render="{not dataset_message}"),
        tgb.part(class_name="soc-ml-results"),
    ):
        with tgb.part(class_name="soc-panel"):
            with tgb.part(class_name="soc-toolbar"):
                tgb.text(
                    "## Прогнозы выбранного набора:",
                    mode="md",
                )

            tgb.table(
                "{predictions_df}",
                editable=False,
                filter=True,
                page_size=100,
                page_size_options=[20, 100, 250, 500],
                width="100%",
                height="280px",
                format_fn__Наименование=format_incident_name,
                date_format="dd.MM.yyyy HH:mm",
                on_action=on_row_selected,
                row_class_name=prediction_row_class,
                class_name="soc-ml-predictions",
            )

        with tgb.part(class_name="soc-panel"):
            with tgb.part(class_name="soc-toolbar"):
                tgb.text("## Влияние признаков:", mode="md")

            tgb.chart(
                figure="{dataset_shap_figure}",
                width="100%",
                height="280px",
                plot_config="{confusion_chart_config}",
            )
            tgb.text(
                "Средний модуль SHAP по выбранному набору.",
                class_name="soc-panel-note",
            )

    with tgb.part(render="{bool(dataset_message)}"):
        tgb.text("{dataset_message}")

    with tgb.dialog(
        "{card_open}",
        title="Карточка инцидента",
        width="850px",
        labels=["Закрыть"],
        on_action=close_card,
    ):
        tgb.text("{selected_title}")
        tgb.table("{card_df}", editable=False, page_size=20, width="100%")

        tgb.text("SHAP-values прогноза", mode="md")
        with tgb.part(render="{shap_available}"):
            tgb.chart(
                figure="{shap_figure}",
                width="100%",
                height="400px",
                plot_config="{confusion_chart_config}",
            )

        with tgb.part(render="{not shap_available}"):
            tgb.text("Не получилось расчитать SHAP values")

        tgb.text(
            "Красным показаны признаки повышающие вероятность вердикта «Решён», "
            "синим показаны признаки снижающие её"
        )
