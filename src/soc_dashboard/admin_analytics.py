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