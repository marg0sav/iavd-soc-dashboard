import pandas as pd
import plotly.graph_objects as go

from soc_dashboard.domain.columns import Col, AdminCol


NON_ANALYST_ASSIGNEES = {
    "—",
    "иб группа",
}


def prepare_admin_data(df: pd.DataFrame) -> pd.DataFrame:
    """Подготовка данных для анализа работы SOC-аналитиков."""
    data = df.copy()

    assignees = data[Col.ASSIGNEE].astype("string").str.strip()

    valid_assignees = (
        assignees.notna()
        & ~assignees.str.casefold().isin(NON_ANALYST_ASSIGNEES)
    )

    data = data.loc[valid_assignees].copy()
    data[Col.ASSIGNEE] = assignees.loc[valid_assignees]

    for column in (Col.CREATED, Col.TAKEN_AT, Col.CLOSED_AT):
        data[column] = pd.to_datetime(
            data[column],
            utc=True,
            errors="coerce",
        )

    return data

def get_processing_minutes(data: pd.DataFrame) -> pd.Series:
    """Получение корректного времени обработки карточек в минутах."""
    minutes = (
        data[Col.CLOSED_AT] - data[Col.TAKEN_AT]
    ).dt.total_seconds() / 60

    return minutes.where(minutes.ge(0))


def get_sla_flags(data: pd.DataFrame) -> pd.Series:
    """Нормализация признака нарушения SLA взятия в работу."""
    return (
        data[Col.SLA_TAKE_OVERDUE]
        .astype("string")
        .str.strip()
        .str.casefold()
        .map({
            "true": True,
            "1": True,
            "1.0": True,
            "да": True,
            "false": False,
            "0": False,
            "0.0": False,
            "нет": False,
        })
    )

def calculate_admin_metrics(df: pd.DataFrame) -> dict:
    """Расчёт основных показателей работы SOC-аналитиков."""
    data = prepare_admin_data(df)

    analysts = data[Col.ASSIGNEE].nunique()
    assigned = len(data)

    closed = data[Col.CLOSED_AT].notna()
    processed = int(closed.sum())
    workload = int((~closed).sum())

    minutes = get_processing_minutes(data).dropna()

    avg_processing_minutes = (
        float(minutes.mean())
        if not minutes.empty
        else None
    )

    median_processing_minutes = (
        float(minutes.median())
        if not minutes.empty
        else None
    )

    sla = get_sla_flags(data)

    sla_known = int(sla.notna().sum())
    sla_met = int(sla.eq(False).sum())

    sla_compliance = (
        sla_met / sla_known * 100
        if sla_known
        else None
    )

    return {
        "analysts": int(analysts),
        "assigned": assigned,
        "processed": processed,
        "workload": workload,
        "avg_processing_minutes": avg_processing_minutes,
        "median_processing_minutes": median_processing_minutes,
        "sla_compliance": sla_compliance,
    }

def build_analyst_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Формирование сводной статистики по SOC-аналитикам."""
    data = prepare_admin_data(df)

    data["_closed"] = data[Col.CLOSED_AT].notna()
    data["_processing_minutes"] = get_processing_minutes(data)

    sla = get_sla_flags(data)

    data["_sla_known"] = sla.notna()
    data["_sla_overdue"] = sla.eq(True)

    summary = (
        data.groupby(Col.ASSIGNEE)
        .agg(**{
            AdminCol.ASSIGNED: (Col.ID, "size"),
            AdminCol.PROCESSED: ("_closed", "sum"),
            AdminCol.AVG_PROCESSING: ("_processing_minutes", "mean"),
            AdminCol.MEDIAN_PROCESSING: ("_processing_minutes", "median"),
            AdminCol.SLA_KNOWN: ("_sla_known", "sum"),
            AdminCol.SLA_OVERDUE: ("_sla_overdue", "sum"),
        })
        .reset_index()
    )

    summary[AdminCol.WORKLOAD] = (
        summary[AdminCol.ASSIGNED]
        - summary[AdminCol.PROCESSED]
    )

    summary[AdminCol.COMPLETION_RATE] = (
        summary[AdminCol.PROCESSED]
        / summary[AdminCol.ASSIGNED]
        * 100
    )

    summary[AdminCol.SLA_COMPLIANCE] = (
        (
            summary[AdminCol.SLA_KNOWN]
            - summary[AdminCol.SLA_OVERDUE]
        )
        / summary[AdminCol.SLA_KNOWN].where(
            summary[AdminCol.SLA_KNOWN].gt(0)
        )
        * 100
    )

    summary = summary.sort_values(
        [AdminCol.WORKLOAD, AdminCol.ASSIGNED],
        ascending=False,
    )

    return summary.reset_index(drop=True)

def format_analyst_name(name: str) -> str:
    """Сокращение ФИО сотрудника до фамилии и инициалов."""
    parts = name.split()

    if len(parts) < 2:
        return name

    initials = " ".join(
        f"{part[0]}." for part in parts[1:]
    )

    return f"{parts[0]} {initials}"

def build_analyst_workload_figure(
    summary: pd.DataFrame,
) -> go.Figure:
    """Диаграмма нагрузки по SOC-аналитикам."""
    figure = go.Figure()

    data = (
        summary.sort_values(
            [AdminCol.WORKLOAD, AdminCol.ASSIGNED],
            ascending=False, ) .copy()
    )

    figure.update_layout(
        height=max(320, len(data) * 25 + 80),
        barmode="stack",
        autosize=True,
        bargap=0.30,
        margin={
            "l": 10,
            "r": 20,
            "t": 10,
            "b": 45,
        },
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={
            "family": "Arial, sans-serif",
            "size": 12,
            "color": "#625c5a",
        },
        legend={
            "orientation": "h",
            "x": 0,
            "y": -0.20,
        },
        xaxis={
            "title": "Количество карточек",
            "rangemode": "tozero",
            "gridcolor": "#E8ECF0",
            "tickformat": "d",
            "fixedrange": True,
        },
        yaxis={
            "autorange": "reversed",
            "automargin": True,
            "fixedrange": True,
        },
    )

    if data.empty:
        figure.add_annotation(
            text="Нет данных для отображения",
            x=0.5,
            y=0.5,
            xref="paper",
            yref="paper",
            showarrow=False,
        )
        return figure

    names = data[AdminCol.ASSIGNEE].tolist()
    labels = [format_analyst_name(name) for name in names]

    figure.add_bar(
        name="Обработано",
        x=data[AdminCol.PROCESSED],
        y=names,
        orientation="h",
        marker_color="#7199B7",
        hovertemplate=(
            "%{y}<br>"
            "Обработано: %{x:d}"
            "<extra></extra>"
        ),
    )

    figure.add_bar(
        name="Не закрыто",
        x=data[AdminCol.WORKLOAD],
        y=names,
        orientation="h",
        marker_color="#E69C55",
        hovertemplate=(
            "%{y}<br>"
            "Незакрытых карточек: %{x:d}"
            "<extra></extra>"
        ),
    )

    figure.update_yaxes(
        tickvals=names,
        ticktext=labels,
        type="category",
    )

    return figure

def build_processing_dynamics(df: pd.DataFrame) -> pd.DataFrame:
    """Расчёт динамики создания и закрытия карточек по месяцам."""
    data = prepare_admin_data(df)

    created = data[Col.CREATED].dropna()
    closed = data[Col.CLOSED_AT].dropna()

    dates = pd.concat([created, closed])

    if dates.empty:
        return pd.DataFrame(
            columns=[
                AdminCol.PERIOD,
                AdminCol.CREATED,
                AdminCol.PROCESSED,
            ]
        )

    created_months = (
        created.dt.tz_localize(None)
        .dt.to_period("M")
    )

    closed_months = (
        closed.dt.tz_localize(None)
        .dt.to_period("M")
    )

    periods = pd.period_range(
        start=dates.min().strftime("%Y-%m"),
        end=dates.max().strftime("%Y-%m"),
        freq="M",
    )

    created_counts = (
        created_months.value_counts()
        .reindex(periods, fill_value=0)
    )

    closed_counts = (
        closed_months.value_counts()
        .reindex(periods, fill_value=0)
    )

    return pd.DataFrame({
        AdminCol.PERIOD: periods.to_timestamp(),
        AdminCol.CREATED: created_counts.to_numpy(),
        AdminCol.PROCESSED: closed_counts.to_numpy(),
    })

def build_processing_dynamics_figure(
    dynamics: pd.DataFrame,
) -> go.Figure:
    """График динамики создания и закрытия карточек."""
    figure = go.Figure()

    figure.update_layout(
        autosize=True,
        margin={
            "l": 40,
            "r": 20,
            "t": 15,
            "b": 50,
        },
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={
            "family": "Arial, sans-serif",
            "size": 12,
            "color": "#625c5a",
        },
        hovermode="x unified",
        legend={
            "orientation": "h",
            "x": 0.5,
            "y": -0.22,
            "xanchor": "center",
            "yanchor": "top",
        },
        xaxis={
            "title": None,
            "type": "date",
            "tickformat": "%m.%Y",
            "showgrid": False,
            "automargin": True,
        },
        yaxis={
            "title": "Количество карточек",
            "rangemode": "tozero",
            "gridcolor": "#E8ECF0",
            "tickformat": "d",
            "fixedrange": True,
        },
    )

    if dynamics.empty:
        figure.add_annotation(
            text="Нет данных для отображения",
            x=0.5,
            y=0.5,
            xref="paper",
            yref="paper",
            showarrow=False,
        )

        return figure

    figure.add_scatter(
        x=dynamics[AdminCol.PERIOD],
        y=dynamics[AdminCol.CREATED],
        name="Создано",
        mode="lines+markers",
        line={
            "color": "#E69C55",
            "width": 2,
        },
        marker={"size": 5},
        hovertemplate="%{y:d}<extra></extra>",
    )

    figure.add_scatter(
        x=dynamics[AdminCol.PERIOD],
        y=dynamics[AdminCol.PROCESSED],
        name="Закрыто",
        mode="lines+markers",
        line={
            "color": "#7199B7",
            "width": 2,
        },
        marker={"size": 5},
        hovertemplate="%{y:d}<extra></extra>",
    )

    figure.update_xaxes(
        hoverformat="%m.%Y",
    )

    return figure

def format_processing_time(minutes: float) -> str:
    """Форматирование времени обработки в удобных единицах."""
    if pd.isna(minutes) or minutes < 0:
        return "—"

    seconds = minutes * 60

    if seconds < 60:
        return f"{seconds:.1f} с"

    total_minutes = int(minutes)

    hours, mins = divmod(total_minutes, 60)
    days, hours = divmod(hours, 24)

    if days:
        return f"{days} д {hours} ч"

    if hours:
        return f"{hours} ч {mins} мин"

    secs = int(seconds % 60)

    return f"{mins} мин {secs} с"

def build_processing_boxplot_figure(df: pd.DataFrame) -> go.Figure:
    """Box Plot времени обработки по аналитикам."""
    figure = go.Figure()

    data = prepare_admin_data(df).copy()
    data["_processing_minutes"] = get_processing_minutes(data)

    data = data.dropna(subset=["_processing_minutes"]).copy()

    if data.empty:
        figure.add_annotation(
            text="Нет данных для отображения",
            x=0.5,
            y=0.5,
            xref="paper",
            yref="paper",
            showarrow=False,
        )
        return figure

    order = (
        data.groupby(Col.ASSIGNEE)["_processing_minutes"]
        .median()
        .sort_values(ascending=False)
        .index.tolist()
    )

    data[Col.ASSIGNEE] = pd.Categorical(
        data[Col.ASSIGNEE],
        categories=order,
        ordered=True,
    )
    data = data.sort_values(Col.ASSIGNEE)

    labels = {
        name: format_analyst_name(name)
        for name in order
    }

    for analyst in order:
        analyst_data = data.loc[
            data[Col.ASSIGNEE] == analyst,
            "_processing_minutes",
        ]

        stats = analyst_data.describe()

        q1 = stats["25%"]
        q3 = stats["75%"]
        iqr = q3 - q1

        lower_fence = q1 - 1.5 * iqr
        upper_fence = q3 + 1.5 * iqr

        outliers = analyst_data[
            (analyst_data < lower_fence) | (analyst_data > upper_fence)
        ]

        figure.add_trace(
            go.Box(
                x=analyst_data,
                y=[analyst] * len(analyst_data),
                name=labels[analyst],
                orientation="h",
                boxpoints=False,
                marker={
                    "size": 4,
                    "color": "#7199B7",
                },
                line={
                    "color": "#7199B7",
                    "width": 1.5,
                },
                fillcolor="rgba(113, 153, 183, 0.25)",
                hoverinfo="skip",
                showlegend=False,
            )
        )

        if not outliers.empty:
            figure.add_trace(
                go.Scatter(
                    x=outliers,
                    y=[analyst] * len(outliers),
                    mode="markers",
                    marker={
                        "size": 6,
                        "color": "#E69C55",
                        "line": {"width": 0},
                    },
                    text=[
                        (
                            f"<b>{analyst}</b><br>"
                            f"Выброс: {format_processing_time(value)}<br>"
                            f"({value:.2f} мин)"
                        )
                        for value in outliers
                    ],
                    hovertemplate="%{text}<extra></extra>",
                    showlegend=False,
                )
            )

        hover_text = (
            f"<b>{analyst}</b><br><br>"
            f"Карточек: {int(stats['count'])}<br>"
            f"Минимум: {format_processing_time(stats['min'])}<br>"
            f"Первый квартиль: {format_processing_time(stats['25%'])}<br>"
            f"<b>Медиана: {format_processing_time(stats['50%'])}</b><br>"
            f"Третий квартиль: {format_processing_time(stats['75%'])}<br>"
            f"Максимум: {format_processing_time(stats['max'])}<br>"
            f"Среднее: {format_processing_time(stats['mean'])}"
        )

        figure.add_trace(
            go.Scatter(
                x=[
                    stats["25%"],
                    stats["50%"],
                    stats["75%"],
                ],
                y=[analyst] * 3,
                mode="markers",
                marker={
                    "size": 24,
                    "color": "rgba(0,0,0,0)",
                },
                text=[hover_text] * 3,
                hovertemplate="%{text}<extra></extra>",
                showlegend=False,
            )
        )

    figure.update_layout(
        height=max(320, len(order) * 28 + 80),
        autosize=True,
        margin={"l": 10, "r": 20, "t": 10, "b": 45},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={
            "family": "Arial, sans-serif",
            "size": 12,
            "color": "#625c5a",
        },
       xaxis={
            "title": "Время обработки (лог. шкала)",
            "type": "log",
            "gridcolor": "#E8ECF0",
            "fixedrange": True,
            "tickvals": [
                1 / 60,
                10 / 60,
                1,
                10,
                60,
                1440,
                10080,
                43200,
            ],
            "ticktext": [
                "1 с",
                "10 с",
                "1 мин",
                "10 мин",
                "1 ч",
                "1 д",
                "7 д",
                "30 д",
            ],
        },
        yaxis={
            "title": None,
            "automargin": True,
            "fixedrange": True,
            "autorange": "reversed",
            "categoryorder": "array",
            "categoryarray": order,
            "tickvals": order,
            "ticktext": [labels[name] for name in order],
        },
        hovermode="closest",
        hoverdistance=20,
        hoverlabel={
            "bgcolor": "#FFFFFF",
            "bordercolor": "#C5CBD0",
            "font": {
                "family": "Arial, sans-serif",
                "size": 12,
                "color": "#333333",
            },
            "align": "left",
        },
    )

    return figure

def build_sla_dynamics(df: pd.DataFrame) -> pd.DataFrame:
    """Расчёт статистики SLA по сотрудникам и месяцам."""
    data = prepare_admin_data(df)
    data = data.dropna(subset=[Col.CREATED]).copy()

    data[AdminCol.PERIOD] = (
        data[Col.CREATED]
        .dt.tz_localize(None)
        .dt.to_period("M")
    )

    sla = get_sla_flags(data)

    data["_sla_known"] = sla.notna()
    data["_sla_overdue"] = sla.eq(True)

    summary = (
        data.groupby([AdminCol.ASSIGNEE, AdminCol.PERIOD])
        .agg(**{
            AdminCol.ASSIGNED: (Col.ID, "size"),
            AdminCol.SLA_KNOWN: ("_sla_known", "sum"),
            AdminCol.SLA_OVERDUE: ("_sla_overdue", "sum"),
        })
        .reset_index()
    )

    summary[AdminCol.SLA_OVERDUE_RATE] = (
        summary[AdminCol.SLA_OVERDUE]
        / summary[AdminCol.SLA_KNOWN].where(
            summary[AdminCol.SLA_KNOWN].gt(0)
        )
        * 100
    )

    return summary

def build_sla_heatmap_figure(
    summary: pd.DataFrame,
) -> go.Figure:
    """Тепловая карта нарушений SLA по сотрудникам и месяцам."""
    figure = go.Figure()

    if summary.empty:
        figure.update_layout(height=320)

        figure.add_annotation(
            text="Нет данных для отображения",
            x=0.5,
            y=0.5,
            xref="paper",
            yref="paper",
            showarrow=False,
        )

        return figure

    # Общая статистика для сортировки сотрудников.
    totals = (
        summary.groupby(AdminCol.ASSIGNEE)[
            [AdminCol.SLA_KNOWN, AdminCol.SLA_OVERDUE]
        ]
        .sum()
    )

    totals[AdminCol.SLA_OVERDUE_RATE] = (
        totals[AdminCol.SLA_OVERDUE]
        / totals[AdminCol.SLA_KNOWN].where(
            totals[AdminCol.SLA_KNOWN].gt(0)
        )
        * 100
    )

    names = (
        totals.sort_values(
            AdminCol.SLA_OVERDUE_RATE,
            ascending=False,
            na_position="last",
        )
        .index.tolist()
    )

    periods = pd.period_range(
        start=summary[AdminCol.PERIOD].min(),
        end=summary[AdminCol.PERIOD].max(),
        freq="M",
    )

    # Формирование матриц для тепловой карты.
    def build_matrix(column):
        return (
            summary.pivot(
                index=AdminCol.ASSIGNEE,
                columns=AdminCol.PERIOD,
                values=column,
            )
            .reindex(index=names, columns=periods)
        )

    rates = build_matrix(AdminCol.SLA_OVERDUE_RATE)
    assigned = build_matrix(AdminCol.ASSIGNED).fillna(0)
    known = build_matrix(AdminCol.SLA_KNOWN).fillna(0)
    overdue = build_matrix(AdminCol.SLA_OVERDUE).fillna(0)

    # Текст всплывающей карточки для каждой ячейки.
    hover_text = []

    for analyst in names:
        row = []

        for period in periods:
            total = int(assigned.loc[analyst, period])
            sla_known = int(known.loc[analyst, period])
            sla_overdue = int(overdue.loc[analyst, period])

            sla_met = sla_known - sla_overdue
            sla_unknown = total - sla_known

            rate = rates.loc[analyst, period]

            rate_text = (
                f"{rate:.1f}%"
                if pd.notna(rate)
                else "Нет данных"
            )

            row.append(
                f"<b>{analyst}</b><br>"
                f"Период: {period.strftime('%m.%Y')}<br><br>"
                f"Карточек: {total}<br>"
                f"SLA соблюдён: {sla_met}<br>"
                f"SLA нарушен: {sla_overdue}<br>"
                f"Нет данных о SLA: {sla_unknown}<br><br>"
                f"<b>Доля нарушений: {rate_text}</b>"
            )

        hover_text.append(row)

    # -1 используется только для отображения отсутствующих данных.
    values = rates.fillna(-1)

    period_labels = [
        period.strftime("%m.%Y")
        for period in periods
    ]

    figure.add_trace(
        go.Heatmap(
            x=period_labels,
            y=names,
            z=values.to_numpy(),
            text=hover_text,
            hovertemplate="%{text}<extra></extra>",
            zmin=-1,
            zmax=100,
            colorscale=[
                [0, "#E5E7EB"],
                [0.5 / 101, "#E5E7EB"],
                [0.5 / 101, "#DCEDE3"],
                [1 / 101, "#DCEDE3"],
                [26 / 101, "#91BFA5"],
                [51 / 101, "#F3D9A1"],
                [76 / 101, "#EAA17C"],
                [1, "#CE6666"],
            ],
            xgap=2,
            ygap=2,
            colorbar={
                "title": "Нарушения",
                "tickvals": [0, 25, 50, 75, 100],
                "ticksuffix": "%",
                "thickness": 12,
                "lenmode": "pixels",
                "len": 200,
                "y": 1,
                "yanchor": "top",
                "outlinewidth": 0,
            },
        )
    )

    figure.update_layout(
        height=max(320, len(names) * 25 + 100),
        autosize=True,
        margin={
            "l": 10,
            "r": 65,
            "t": 65,
            "b": 15,
        },
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={
            "family": "Arial, sans-serif",
            "size": 11,
            "color": "#625c5a",
        },
        xaxis={
            "type": "category",
            "side": "top",
            "tickangle": -60,
            "automargin": True,
            "fixedrange": True,
            "showgrid": False,
        },
        yaxis={
            "type": "category",
            "autorange": "reversed",
            "categoryorder": "array",
            "categoryarray": names,
            "tickvals": names,
            "ticktext": [
                format_analyst_name(name)
                for name in names
            ],
            "automargin": True,
            "fixedrange": True,
            "showgrid": False,
        },
        hoverlabel={
            "bgcolor": "#FFFFFF",
            "bordercolor": "#C5CBD0",
            "font": {
                "family": "Arial, sans-serif",
                "size": 12,
                "color": "#333333",
            },
            "align": "left",
        },
    )

    return figure