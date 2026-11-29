import taipy.gui.builder as tgb


def on_init(state):
    """Инициализация страницы мониторинга аналитиков."""
    pass


with tgb.Page() as admin_page:
    with tgb.part(class_name="soc-dashboard soc-admin"):
        with tgb.part(class_name="soc-toolbar"):
            tgb.text(
                "## Мониторинг работы SOC-аналитиков",
                mode="md",
            )

        with tgb.part(class_name="soc-metrics"):
            for label in (
                "Аналитиков",
                "Назначено карточек",
                "Обработано карточек",
                "Текущая нагрузка",
                "Время обработки",
                "Соблюдение SLA",
            ):
                with tgb.part(class_name="soc-metric"):
                    tgb.text(
                        label,
                        class_name="metric-label",
                    )
                    tgb.text(
                        "—",
                        class_name="metric-value",
                    )

        with tgb.part(class_name="soc-admin-panels"):
            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Нагрузка по сотрудникам",
                    mode="md",
                )

            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Динамика обработки карточек",
                    mode="md",
                )

            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Распределение времени обработки",
                    mode="md",
                )

            with tgb.part(class_name="soc-panel"):
                tgb.text(
                    "### Нарушения SLA по сотрудникам",
                    mode="md",
                )

        with tgb.part(class_name="soc-panel"):
            tgb.text(
                "### Сводка по сотрудникам",
                mode="md",
            )