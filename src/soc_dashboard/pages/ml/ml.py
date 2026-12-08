from datetime import datetime

import pandas as pd
import taipy.gui.builder as tgb

from soc_dashboard.analytics import (
    build_confusion_matrix_figure,
    build_shap_figure,
    build_group_shap_figure,
    build_threshold_figure,
    build_classification_sankey_figure,
    build_problematic_rules_figure,
    build_shap_beeswarm_figure,
    build_shap_result_heatmap_figure,
)
from soc_dashboard.data.data import (
    get_card_groups,
    get_dataset_results,
    get_group_incident_service,
    get_incident_shap_values,
    get_ml_model_metadata,
    get_ml_model_paths,
    get_pure_test_data_service,
    get_threshold_metrics,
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
        return (
            dict.fromkeys(METRIC_LABELS, ""),
            {},
            None,
            "",
            None,
            None,
        )

    metrics = {
        label: f"{getattr(metadata.metrics, label.lower()):.2%}"
        for label in METRIC_LABELS
    }

    trained_at = datetime.fromisoformat(metadata.trained_at)
    rows = f"{metadata.data.rows:,}".replace(",", " ")

    details = {
        "task": metadata.task,
        "algorithm": metadata.algorithm,
        "trained_at": f"{trained_at:%d.%m.%Y %H:%M} UTC",
        "rows": rows,
        "threshold": f"{metadata.threshold:.4g}",
        "dataset": metadata.data.file,
    }

    confusion_note = (
        f"Тестовая выборка модели, порог={metadata.threshold:.4g}"
    )

    confusion = build_confusion_matrix_figure(
        metadata.confusion_matrix
    )

    sankey = build_classification_sankey_figure(
        metadata.confusion_matrix
    )

    threshold = None
    threshold_metrics = get_threshold_metrics(model_id)

    if (
        threshold_metrics is not None
        and not threshold_metrics.empty
    ):
        threshold = build_threshold_figure(
            threshold_metrics,
            metadata.threshold,
        )

    return (
        metrics,
        details,
        confusion,
        confusion_note,
        sankey,
        threshold,
    )


(
    model_metrics,
    model_details,
    confusion_figure,
    confusion_note,
    classification_sankey_figure,
    threshold_figure,
) = get_model_summary(selected_model)
# Включаем plotly инстурменты.
confusion_chart_config = {"displayModeBar": False, "responsive": True}

interactive_chart_config = {
    "displayModeBar": "hover",
    "responsive": True,
    "displaylogo": False,
    "modeBarButtonsToRemove": [
        "select2d",
        "lasso2d",
        "toImage",
    ],
}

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

def build_filtered_shap_figures(
    predictions,
    shap_values,
    shap_matrix,
    selected_features,
):
    if not selected_features:
        return None, None, None

    filtered_matrix = shap_matrix.loc[:, selected_features]

    filtered_values = shap_values.loc[
        shap_values["features"].isin(selected_features)
    ]

    return (
        build_group_shap_figure(
            filtered_values,
            top_n=None,
        ),
        build_shap_beeswarm_figure(
            filtered_matrix,
            top_n=None,
        ),
        build_shap_result_heatmap_figure(
            predictions,
            filtered_matrix,
        ),
    )

def get_dataset_view(
    dataset,
    model_id,
    selected_features=None,
):
    message = (
        "Нет модели или данных для выбранного набора."
        if model_id
        else "В ml_models нет файлов моделей."
    )

    try:
        results = get_dataset_results(dataset, model_id)

        if results is not None:
            predictions, shap_values, shap_matrix = results

            feature_options = (
                shap_matrix.abs()
                .mean(axis=0)
                .sort_values(ascending=False)
                .index.tolist()
            )

            if selected_features is None:
                selected_features = feature_options[:10]
            else:
                selected_features = [
                    feature
                    for feature in feature_options
                    if feature in selected_features
                ]

            (
                importance_figure,
                beeswarm_figure,
                heatmap_figure,
            ) = build_filtered_shap_figures(
                predictions,
                shap_values,
                shap_matrix,
                selected_features,
            )

            return (
                predictions,
                importance_figure,
                build_problematic_rules_figure(predictions),
                beeswarm_figure,
                heatmap_figure,
                feature_options,
                selected_features,
                True,
                "",
            )

    except ValueError as error:
        message = str(error)

    except Exception:  # noqa: BLE001
        message = "Не удалось получить прогнозы модели."

    return (
        empty_predictions_df.copy(),
        None,
        None,
        None,
        None,
        [],
        [],
        False,
        message,
    )


(
    predictions_df,
    dataset_shap_figure,
    problematic_rules_figure,
    shap_beeswarm_figure,
    shap_result_heatmap_figure,
    feature_options,
    selected_features,
    dataset_available,
    dataset_message,
) = get_dataset_view(selected_dataset, selected_model)

def get_shap_chart_height(features):
    return f"{max(360, len(features) * 26 + 100)}px"


shap_chart_height = get_shap_chart_height(
    selected_features
)

feature_selection_message = (
    f"Выбрано: {len(selected_features)} "
    f"из {len(feature_options)}"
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
    model_changed = var_name == "selected_model"

    if model_changed:
        state.selected_model = value or default_model

        (
            state.model_metrics,
            state.model_details,
            state.confusion_figure,
            state.confusion_note,
            state.classification_sankey_figure,
            state.threshold_figure,
        ) = get_model_summary(state.selected_model)

    else:
        state.selected_dataset = value or "test"

    state.card_open = False
    state.shap_available = False
    state.shap_figure = None

    previous_features = (
        None
        if model_changed
        else state.selected_features
    )

    (
        state.predictions_df,
        state.dataset_shap_figure,
        state.problematic_rules_figure,
        state.shap_beeswarm_figure,
        state.shap_result_heatmap_figure,
        state.feature_options,
        state.selected_features,
        state.dataset_available,
        state.dataset_message,
    ) = get_dataset_view(
        state.selected_dataset,
        state.selected_model,
        previous_features,
    )

    state.shap_chart_height = get_shap_chart_height(
        state.selected_features
    )

    state.feature_selection_message = (
        f"Выбрано: {len(state.selected_features)} "
        f"из {len(state.feature_options)}"
    )

def on_features_changed(state, var_name, value):
    state.selected_features = [
        feature
        for feature in state.feature_options
        if feature in (value or [])
    ]

    state.shap_chart_height = get_shap_chart_height(
        state.selected_features
    )

    state.feature_selection_message = (
        f"Выбрано: {len(state.selected_features)} "
        f"из {len(state.feature_options)}"
    )

    results = get_dataset_results(
        state.selected_dataset,
        state.selected_model,
    )

    if results is None:
        return

    predictions, shap_values, shap_matrix = results

    (
        state.dataset_shap_figure,
        state.shap_beeswarm_figure,
        state.shap_result_heatmap_figure,
    ) = build_filtered_shap_figures(
        predictions,
        shap_values,
        shap_matrix,
        state.selected_features,
    )

def reset_top_features(state):
    on_features_changed(
        state,
        "selected_features",
        state.feature_options[:10],
    )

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

def build_placeholder(title, description):
    """Заглушка для будущей визуализации."""
    with tgb.part(class_name="soc-panel"):
        tgb.text(f"### {title}", mode="md")

        with tgb.part(class_name="soc-ml-placeholder"):
            tgb.text(
                "Пока не реализовано",
                class_name="soc-ml-placeholder-title",
            )
            tgb.text(
                description,
                class_name="soc-ml-placeholder-note",
            )


with tgb.Page() as ml_page, tgb.part(
    class_name="soc-dashboard soc-ml-page"
):
    # Заголовок и выбор набора карточек
    with tgb.part(class_name="soc-toolbar"):
        tgb.text("## Анализ качества модели", mode="md")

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

    with tgb.part(render="{not bool(model_details)}"):
        tgb.text(
            "Модель не обучена/отсутствуют метаданные модели."
        )

    with tgb.part():
        # KPI тестового набора
        with tgb.part(
            class_name="soc-metrics",
            render="{bool(model_details) and selected_dataset == 'test'}",
        ):
            for label, title, note in (
                (
                    "Accuracy",
                    "Accuracy",
                    "Доля верных прогнозов",
                ),
                (
                    "Precision",
                    "Precision",
                    "Точность положительных прогнозов",
                ),
                (
                    "Recall",
                    "Recall",
                    "Доля обнаруженных инцидентов",
                ),
                (
                    "F1",
                    "F1-score",
                    "Баланс Precision и Recall",
                ),
            ):
                with tgb.part(class_name="soc-metric"):
                    tgb.text(
                        title,
                        class_name="metric-label",
                    )
                    tgb.text(
                        f"{{model_metrics[{label!r}]}}",
                        class_name="metric-value",
                    )
                    tgb.text(
                        note,
                        class_name="metric-note",
                    )

        # Метаданные модели
        with tgb.part(
            class_name="soc-panel",
            render="{bool(model_details)}",
        ):
            tgb.text("### Метаданные модели", mode="md")

            with tgb.part(class_name="soc-ml-meta-grid"):
                for label, key in (
                    ("Название задачи", "task"),
                    ("Алгоритм модели", "algorithm"),
                    ("Дата обучения", "trained_at"),
                    ("Размер выборки", "rows"),
                    ("Порог классификации", "threshold"),
                ):
                    with tgb.part(
                        class_name="soc-ml-meta-item"
                    ):
                        tgb.text(
                            label,
                            class_name="soc-ml-meta-label",
                        )
                        tgb.text(
                            f"{{model_details.get({key!r}, '')}}",
                            class_name="soc-ml-meta-value",
                        )

            with tgb.part(class_name="soc-ml-meta-footer"):
                tgb.text(
                    "{'Датасет: ' + model_details.get('dataset', '')}",
                    class_name="soc-panel-note",
                )

        # Оценка качества модели
        with tgb.part(render="{selected_dataset == 'test'}"):
            tgb.text(
                "Оценка качества модели",
                class_name="soc-ml-section-title",
            )

        with tgb.part(
            class_name="soc-ml-three-grid",
            render="{selected_dataset == 'test'}",
        ):
            # Матрица ошибок
            with tgb.part(
                class_name="soc-panel",
                 render="{bool(model_details) and selected_dataset == 'test'}",
            ):
                tgb.text("### Матрица ошибок", mode="md")

                tgb.chart(
                    figure="{confusion_figure}",
                    width="100%",
                    height="280px",
                    plot_config="{confusion_chart_config}",
                )

                tgb.text(
                    "{confusion_note}",
                    class_name="soc-panel-note",
                )

            # Потоки классификации
            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Потоки классификации",
                    mode="md",
                )

                with tgb.part(
                    render="{bool(model_details) and selected_dataset == 'test'}",
                ):
                    tgb.chart(
                        figure="{classification_sankey_figure}",
                        width="100%",
                        height="280px",
                        plot_config="{confusion_chart_config}",
                    )

                    tgb.text(
                        "{confusion_note}",
                        class_name="soc-panel-note",
                    )


            with tgb.part(class_name="soc-panel"):
                tgb.text("### Качество и порог", mode="md")

                with tgb.part(
                    render="{threshold_figure is not None}"
                ):
                    tgb.chart(
                        figure="{threshold_figure}",
                        width="100%",
                        height="280px",
                        plot_config="{interactive_chart_config}",
                    )

                    tgb.text(
                        "Метрики на валидационной выборке",
                        class_name="soc-panel-note",
                    )
                with tgb.part(
                    render="{threshold_figure is None}"
                ):
                    with tgb.part(class_name="soc-ml-placeholder"):
                        tgb.text(
                            "Нет данных для построения графика",
                            class_name="soc-ml-placeholder-title",
                        )

        # Анализ ошибок и интерпретация предсказаний
        with tgb.part(class_name="soc-ml-feature-toolbar"):
            tgb.text(
                "Анализ ошибок и интерпретация предсказаний",
                class_name="soc-ml-section-title",
            )

            with tgb.part(
                class_name="soc-ml-feature-controls",
                render="{dataset_available}",
            ):
                tgb.selector(
                    "{selected_features}",
                    lov="{feature_options}",
                    label="Признаки модели",
                    multiple=True,
                    dropdown=True,
                    value_by_id=True,
                    show_select_all=True,
                    selection_message="{feature_selection_message}",
                    width="280px",
                    on_change=on_features_changed,
                )

                tgb.button(
                    "Топ-10",
                    on_action=reset_top_features,
                )
        with tgb.part(class_name="soc-ml-two-grid"):
            with tgb.part(class_name="soc-panel"):
                tgb.text("### Ошибки классификации по правилам", mode="md")

                with tgb.part(render="{dataset_available}"):
                    tgb.chart(
                        figure="{problematic_rules_figure}",
                        width="100%",
                        height="{shap_chart_height}",
                        plot_config="{interactive_chart_config}",
                    )

                    tgb.text(
                        "Топ-10 правил по количеству ошибочных прогнозов",
                        class_name="soc-panel-note",
                    )

                with tgb.part(render="{not dataset_available}"):
                    tgb.text("{dataset_message}")

            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Влияние признаков",
                    mode="md",
                )

                with tgb.part(
                    render="{dataset_available}"
                ):
                    tgb.chart(
                        figure="{dataset_shap_figure}",
                        width="100%",
                        height="{shap_chart_height}",
                        plot_config="{confusion_chart_config}",
                    )

                    with tgb.part(
                        render="{dataset_available and not bool(selected_features)}",
                        class_name="soc-ml-placeholder",
                    ):
                        tgb.text(
                            "Выберите признаки для отображения",
                            class_name="soc-ml-placeholder-note",
                        )

                    tgb.text(
                        "Средний модуль SHAP по выбранному набору.",
                        class_name="soc-panel-note",
                    )

                with tgb.part(
                    render="{not dataset_available}"
                ):
                    tgb.text("{dataset_message}")

        with tgb.part(class_name="soc-ml-two-grid"):

            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Распределение влияния признаков",
                    mode="md",
                )

                with tgb.part(render="{dataset_available}"):
                    tgb.chart(
                        figure="{shap_beeswarm_figure}",
                        width="100%",
                        height="{shap_chart_height}",
                        plot_config="{interactive_chart_config}",
                    )

                    with tgb.part(
                        render="{dataset_available and not bool(selected_features)}",
                        class_name="soc-ml-placeholder",
                    ):
                        tgb.text(
                            "Выберите признаки для отображения",
                            class_name="soc-ml-placeholder-note",
                        )

                    tgb.text(
                        "Распределение SHAP-значений по выбранному набору. "
                        "До 1000 карточек.",
                        class_name="soc-panel-note",
                    )

                with tgb.part(render="{not dataset_available}"):
                    tgb.text("{dataset_message}")


            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Влияние признаков по типам прогнозов",
                    mode="md",
                )

                with tgb.part(render="{dataset_available}"):
                    tgb.chart(
                        figure="{shap_result_heatmap_figure}",
                        width="100%",
                        height="{shap_chart_height}",
                        plot_config="{interactive_chart_config}",
                    )

                    with tgb.part(
                        render="{dataset_available and not bool(selected_features)}",
                        class_name="soc-ml-placeholder",
                    ):
                        tgb.text(
                            "Выберите признаки для отображения",
                            class_name="soc-ml-placeholder-note",
                        )

                    tgb.text(
                        "Средний SHAP по группам TP, FN, TN и FP.",
                        class_name="soc-panel-note",
                    )

                with tgb.part(render="{not dataset_available}"):
                    tgb.text("{dataset_message}")

        # Существующая таблица прогнозов
        with tgb.part(render="{dataset_available}"):
            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Прогнозы выбранного набора",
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

        with tgb.part(render="{not dataset_available}"):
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
