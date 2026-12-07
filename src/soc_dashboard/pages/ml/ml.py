from datetime import datetime

import pandas as pd
import taipy.gui.builder as tgb

from soc_dashboard.analytics import (build_confusion_matrix_figure,
                                    build_shap_figure,
                                    build_group_shap_figure, 
                                    build_threshold_figure,
                                    build_classification_sankey_figure,
                                    build_problematic_rules_figure,
                                    build_shap_beeswarm_figure,)
from soc_dashboard.data.data import (
    get_card_groups,
    get_dataset_results,
    get_group_incident_service,
    get_incident_shap_values,
    get_ml_model_metadata,
    get_pure_test_data_service,
    get_threshold_metrics,
)
from soc_dashboard.domain.columns import Col
from soc_dashboard.inference.evaluation import PredictionCol, PredictionResult
from soc_dashboard.service import empty_card
# Метаданные статичны и читаются один раз при запуске,
# поэтому страница строится из готовых значений, без переменных состояния
ml_model_metadata = get_ml_model_metadata()

# Если метаданные не получилось считать, то не строим Confusion matrix
confusion_figure = (
    None
    if ml_model_metadata is None
    else build_confusion_matrix_figure(ml_model_metadata.confusion_matrix)
)
classification_sankey_figure = (
    None
    if ml_model_metadata is None
    else build_classification_sankey_figure(
        ml_model_metadata.confusion_matrix
    )
)
threshold_metrics = get_threshold_metrics()

threshold_figure = (
    build_threshold_figure(
        threshold_metrics,
        ml_model_metadata.threshold,
    )
    if ml_model_metadata is not None
    and threshold_metrics is not None
    and not threshold_metrics.empty
    else None
)
# Выключаем plotly инстурменты.
confusion_chart_config = {"displayModeBar": False, "responsive": True}

# Тестовый набор выбран по умолчанию.
selected_dataset = "test"
card_groups = get_card_groups()
dataset_options = [("test", "Тестовый набор")]

if card_groups is not None:
    dataset_options.extend(
        (str(team), f"Набор {team}")
        for team in sorted(card_groups["team"].unique())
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

dataset_results = get_dataset_results(selected_dataset)

predictions_df = (
    dataset_results[0]
    if dataset_results is not None
    else empty_predictions_df.copy()
)
problematic_rules_figure = build_problematic_rules_figure(
    predictions_df
)
dataset_shap_figure = (
    build_group_shap_figure(dataset_results[1])
    if dataset_results is not None
    else None
)
shap_beeswarm_figure = (
    build_shap_beeswarm_figure(dataset_results[2])
    if dataset_results is not None
    else None
)
dataset_available = dataset_results is not None
dataset_message = "Нет модели или данных для выбранного набора."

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


def on_dataset_changed(state, var_name, value):
    state.selected_dataset = value or "test"
    state.card_open = False

    state.predictions_df = empty_predictions_df.copy()
    state.dataset_shap_figure = None
    state.shap_beeswarm_figure = None
    state.problematic_rules_figure = (
    build_problematic_rules_figure(empty_predictions_df)
    )
    state.dataset_available = False
    state.dataset_message = "Нет модели или данных для выбранного набора."

    try:
        results = get_dataset_results(state.selected_dataset)
    except ValueError as error:
        state.dataset_message = str(error)
        return

    if results is None:
        return

    state.predictions_df = results[0]
    state.problematic_rules_figure = (
    build_problematic_rules_figure(state.predictions_df)
    )
    state.dataset_shap_figure = build_group_shap_figure(results[1])
    state.shap_beeswarm_figure = build_shap_beeswarm_figure(
    results[2]
)
    state.dataset_available = True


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

    shap_df = get_incident_shap_values(entity_id, dataset=state.selected_dataset)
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
            "{selected_dataset}",
            lov=dataset_options,
            label="Набор карточек",
            dropdown=True,
            value_by_id=True,
            width="240px",
            on_change=on_dataset_changed,
        )

    if ml_model_metadata is None:
        tgb.text(
            "Модель не обучена/отсутствуют метаданные модели."
        )
    else:
        # KPI тестового набора
        with tgb.part(
            class_name="soc-metrics",
            render="{selected_dataset == 'test'}",
        ):
            for label, value, note, css_class in (
                (
                    "Accuracy",
                    f"{ml_model_metadata.metrics.accuracy:.2%}",
                    "Доля верных прогнозов",
                    "",
                ),
                (
                    "Precision",
                    f"{ml_model_metadata.metrics.precision:.2%}",
                    "Точность положительных прогнозов",
                    "",
                ),
                (
                    "Recall",
                    f"{ml_model_metadata.metrics.recall:.2%}",
                    "Доля обнаруженных инцидентов",
                    "",
                ),
                (
                    "F1-score",
                    f"{ml_model_metadata.metrics.f1:.2%}",
                    "Баланс Precision и Recall",
                    "",
                ),
            ):
                with tgb.part(
                    class_name=f"soc-metric {css_class}".strip()
                ):
                    tgb.text(label, class_name="metric-label")
                    tgb.text(value, class_name="metric-value")
                    tgb.text(note, class_name="metric-note")

        # Метаданные модели
        with tgb.part(class_name="soc-panel"):
            tgb.text("### Метаданные модели", mode="md")

            trained_at = datetime.fromisoformat(
                ml_model_metadata.trained_at
            )
            rows = f"{ml_model_metadata.data.rows:,}".replace(
                ",", " "
            )

            with tgb.part(class_name="soc-ml-meta-grid"):
                for label, value in (
                    (
                        "Название задачи",
                        ml_model_metadata.task,
                    ),
                    (
                        "Алгоритм модели",
                        ml_model_metadata.algorithm,
                    ),
                    (
                        "Дата обучения",
                        f"{trained_at:%d.%m.%Y %H:%M} UTC",
                    ),
                    (
                        "Размер выборки",
                        rows,
                    ),
                    (
                        "Порог классификации",
                        str(ml_model_metadata.threshold),
                    ),
                ):
                    with tgb.part(
                        class_name="soc-ml-meta-item"
                    ):
                        tgb.text(
                            label,
                            class_name="soc-ml-meta-label",
                        )
                        tgb.text(
                            value,
                            class_name="soc-ml-meta-value",
                        )

            with tgb.part(class_name="soc-ml-meta-footer"):
                tgb.text(
                    f"Датасет: {ml_model_metadata.data.file}",
                    class_name="soc-panel-note",
                )

        # Оценка качества модели
        tgb.text(
            "Оценка качества модели",
            class_name="soc-ml-section-title",
        )

        with tgb.part(class_name="soc-ml-three-grid"):
            # Матрица ошибок
            with tgb.part(
                class_name="soc-panel",
                render="{selected_dataset == 'test'}",
            ):
                tgb.text("### Матрица ошибок", mode="md")

                tgb.chart(
                    figure="{confusion_figure}",
                    width="100%",
                    height="280px",
                    plot_config="{confusion_chart_config}",
                )

                tgb.text(
                    f"Тестовая выборка, порог="
                    f"{ml_model_metadata.threshold}",
                    class_name="soc-panel-note",
                )

            with tgb.part(
                class_name="soc-panel",
                render="{selected_dataset != 'test'}",
            ):
                tgb.text("### Матрица ошибок", mode="md")

                with tgb.part(
                    class_name="soc-ml-placeholder"
                ):
                    tgb.text(
                        "Доступна для тестового набора",
                        class_name="soc-ml-placeholder-note",
                    )


            # Потоки классификации
            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Потоки классификации",
                    mode="md",
                )

                with tgb.part(
                    render="{selected_dataset == 'test'}",
                ):
                    tgb.chart(
                        figure="{classification_sankey_figure}",
                        width="100%",
                        height="280px",
                        plot_config="{confusion_chart_config}",
                    )

                    tgb.text(
                        f"Тестовая выборка, порог="
                        f"{ml_model_metadata.threshold}",
                        class_name="soc-panel-note",
                    )

                with tgb.part(
                    render="{selected_dataset != 'test'}",
                ):
                    with tgb.part(
                        class_name="soc-ml-placeholder",
                    ):
                        tgb.text(
                            "Доступно для тестового набора",
                            class_name="soc-ml-placeholder-note",
                        )



            with tgb.part(class_name="soc-panel"):
                tgb.text("### Качество и порог", mode="md")

                if threshold_figure is not None:
                    tgb.chart(
                        figure="{threshold_figure}",
                        width="100%",
                        height="280px",
                        plot_config="{confusion_chart_config}",
                    )

                    tgb.text(
                        "Метрики на валидационной выборке",
                        class_name="soc-panel-note",
                    )
                else:
                    with tgb.part(class_name="soc-ml-placeholder"):
                        tgb.text(
                            "Нет данных для построения графика",
                            class_name="soc-ml-placeholder-title",
                        )

        # Анализ ошибок классификации по правилам и влияния признаков
        with tgb.part(class_name="soc-ml-two-grid"):
            with tgb.part(class_name="soc-panel"):
                tgb.text("### Ошибки классификации по правилам", mode="md")

                with tgb.part(render="{dataset_available}"):
                    tgb.chart(
                        figure="{problematic_rules_figure}",
                        width="100%",
                        height="280px",
                        plot_config="{confusion_chart_config}",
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
                        height="280px",
                        plot_config="{confusion_chart_config}",
                    )

                    tgb.text(
                        "Средний модуль SHAP по выбранному набору.",
                        class_name="soc-panel-note",
                    )

                with tgb.part(
                    render="{not dataset_available}"
                ):
                    tgb.text("{dataset_message}")

        # Интерпретация предсказаний
        tgb.text(
            "Интерпретация предсказаний",
            class_name="soc-ml-section-title",
        )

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
                        height="320px",
                        plot_config="{confusion_chart_config}",
                    )

                    tgb.text(
                        "Распределение SHAP-значений по выбранному набору. "
                        "До 1000 карточек.",
                        class_name="soc-panel-note",
                    )

                with tgb.part(render="{not dataset_available}"):
                    tgb.text("{dataset_message}")


            build_placeholder(
                "Объяснение отдельного прогноза",
                "SHAP Waterfall — вклад признаков "
                "в предсказание выбранной карточки.",
            )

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
