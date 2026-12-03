import taipy.gui.builder as tgb
import pandas as pd
import plotly.graph_objects as go

from soc_dashboard.admin_analytics import (
    calculate_admin_metrics,
    build_analyst_summary,
    build_analyst_workload_figure,
    build_processing_dynamics,
    build_processing_dynamics_figure,
    build_processing_boxplot_figure,
    build_sla_dynamics,
    build_sla_heatmap_figure,
)
from soc_dashboard.constants import NO_DATA
from soc_dashboard.data.data import get_incident_service
from soc_dashboard.domain.columns import AdminCol

ADMIN_SUMMARY_COLUMNS = {
    AdminCol.ASSIGNEE: "Сотрудник",
    AdminCol.ASSIGNED: "Назначено",
    AdminCol.PROCESSED: "Обработано",
    AdminCol.WORKLOAD: "Нагрузка",
    AdminCol.COMPLETION_RATE: "Завершённость, %",
    AdminCol.AVG_PROCESSING: "Среднее, мин",
    AdminCol.MEDIAN_PROCESSING: "Медиана, мин",
    AdminCol.SLA_KNOWN: "Известный SLA",
    AdminCol.SLA_OVERDUE: "Нарушения SLA",
    AdminCol.SLA_COMPLIANCE: "Соблюдение SLA, %",
}


admin_analysts = NO_DATA
admin_assigned = NO_DATA
admin_processed = NO_DATA
admin_workload = NO_DATA
admin_processing_time = NO_DATA
admin_sla_compliance = NO_DATA
admin_processing_note = NO_DATA
admin_summary = pd.DataFrame(
    columns=list(ADMIN_SUMMARY_COLUMNS.values())
)
admin_workload_figure = go.Figure()
admin_workload_height = "320px"
admin_workload_note = NO_DATA
admin_dynamics_figure = go.Figure()
admin_boxplot_figure = go.Figure()
admin_boxplot_height = "320px"
admin_boxplot_note = NO_DATA
admin_sla_figure = go.Figure()
admin_sla_height = "320px"


def update_admin_dashboard(state):
    """Обновление показателей и статистики SOC-аналитиков."""
    df = get_incident_service().repository.get_all()
    metrics = calculate_admin_metrics(df)

    state.admin_analysts = str(metrics["analysts"])
    state.admin_assigned = str(metrics["assigned"])
    state.admin_processed = str(metrics["processed"])
    state.admin_workload = str(metrics["workload"])

    median_time = metrics["median_processing_minutes"]
    avg_time = metrics["avg_processing_minutes"]

    state.admin_processing_time = (
        f"{median_time:.1f} мин"
        if median_time is not None
        else NO_DATA
    )

    state.admin_processing_note = (
        f"Медиана · среднее {avg_time:.1f} мин"
        if avg_time is not None
        else "Нет данных"
    )

    sla_compliance = metrics["sla_compliance"]

    state.admin_sla_compliance = (
        f"{sla_compliance:.1f}%"
        if sla_compliance is not None
        else NO_DATA
    )

    summary = build_analyst_summary(df)

    state.admin_summary = (
        summary[list(ADMIN_SUMMARY_COLUMNS)]
        .rename(columns=ADMIN_SUMMARY_COLUMNS)
        .round(2)
    )

    workload_figure = build_analyst_workload_figure(summary)

    state.admin_workload_figure = workload_figure

    state.admin_workload_height = (
        f"{workload_figure.layout.height}px"
    )

    state.admin_workload_note = (
        f"Всего сотрудников: {len(summary)}"
    )

    dynamics = build_processing_dynamics(df)

    state.admin_dynamics_figure = (
        build_processing_dynamics_figure(dynamics)
    )

    boxplot_figure = build_processing_boxplot_figure(df)

    state.admin_boxplot_figure = boxplot_figure
    state.admin_boxplot_height = f"{boxplot_figure.layout.height}px"
    state.admin_boxplot_note = "Медиана, квартили и выбросы, логарифмическая шкала"

    sla_dynamics = build_sla_dynamics(df)
    sla_figure = build_sla_heatmap_figure(sla_dynamics)

    state.admin_sla_figure = sla_figure
    state.admin_sla_height = f"{sla_figure.layout.height}px"


def on_init(state):
    """Инициализация страницы мониторинга аналитиков."""
    update_admin_dashboard(state)


with tgb.Page() as admin_page:
    with tgb.part(class_name="soc-dashboard soc-admin"):
        with tgb.part(class_name="soc-toolbar"):
            tgb.text(
                "## Мониторинг работы SOC-аналитиков",
                mode="md",
            )

        with tgb.part(class_name="soc-metrics"):
            for label, key, note in (
                (
                    "Аналитиков",
                    "analysts",
                    "Уникальные сотрудники",
                ),
                (
                    "Назначено карточек",
                    "assigned",
                    "Карточки с аналитиком",
                ),
                (
                    "Обработано карточек",
                    "processed",
                    "Закрытые карточки",
                ),
                (
                    "Текущая нагрузка",
                    "workload",
                    "Незакрытые карточки",
                ),
                (
                    "Время обработки",
                    "processing_time",
                    "{admin_processing_note}",
                ),
                (
                    "Соблюдение SLA",
                    "sla_compliance",
                    "SLA взятия в работу",
                ),
            ):
                with tgb.part(class_name="soc-metric"):
                    tgb.text(
                        label,
                        class_name="metric-label",
                    )
                    tgb.text(
                        f"{{admin_{key}}}",
                        class_name="metric-value",
                    )
                    tgb.text(
                        note,
                        class_name="metric-note",
                    )

        with tgb.part(class_name="soc-panels soc-admin-panels"):
            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Нагрузка по сотрудникам",
                    mode="md",
                )

                tgb.text(
                    "{admin_workload_note}",
                    class_name="soc-panel-note",
                )

                with tgb.part(class_name="soc-admin-chart-scroll"):
                    tgb.chart(
                        figure="{admin_workload_figure}",
                        height="{admin_workload_height}",
                        width="100%",
                    )


            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Динамика обработки карточек",
                    mode="md",
                )

                tgb.text(
                    "Количество созданных и закрытых карточек по месяцам",
                    class_name="soc-panel-note",
                )

                tgb.chart(
                    figure="{admin_dynamics_figure}",
                    height="320px",
                    width="100%",
                )

            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Нарушения SLA по сотрудникам",
                    mode="md",
                )

                tgb.text(
                    "Доля нарушений SLA по месяцам",
                    class_name="soc-panel-note",
                )

                with tgb.part(class_name="soc-admin-chart-scroll"):
                    tgb.chart(
                        figure="{admin_sla_figure}",
                        height="{admin_sla_height}",
                        width="100%",
                    )

            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Распределение времени обработки",
                    mode="md",
                )

                tgb.text(
                    "{admin_boxplot_note}",
                    class_name="soc-panel-note",
                )

                with tgb.part(class_name="soc-admin-chart-scroll"):
                    tgb.chart(
                        figure="{admin_boxplot_figure}",
                        height="{admin_boxplot_height}",
                        width="100%",
                    )

        with tgb.part(class_name="soc-panel soc-admin-summary"):
            tgb.text(
                "### Сводка по сотрудникам",
                mode="md",
            )

            tgb.table(
                "{admin_summary}",
                page_size=10,
                page_size_options=[10, 20, 50],
                allow_all_rows=True,
                sortable=True,
                editable=False,
                nan_value="—",
                width="100%",
                height="440px",
                class_name="soc-analyst-table",
            )