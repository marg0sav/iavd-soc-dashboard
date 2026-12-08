from datetime import date
from html import escape
from textwrap import shorten, wrap
import numpy as np

import pandas as pd
import plotly.graph_objects as go

from soc_dashboard.constants import NO_DATA
from soc_dashboard.domain.columns import Col
from soc_dashboard.domain.ml_model_metadata import MLModelConfusionMatrix
from soc_dashboard.domain.period import Period
from soc_dashboard.domain.severity import (
    SEVERITY_COLORS,
    UNSPECIFIED,
    Severity,
    parse_severity,
)
from soc_dashboard.inference.evaluation import (
    PredictionCol,
    PredictionResult,
    VERDICT_FALSE_POSITIVE,
    VERDICT_RESOLVED,
)

ML_CHART_FONT = "Arial, sans-serif"
ML_CHART_FONT_SIZE = 12
ML_AXIS_TITLE_SIZE = 14
ML_LEGEND_FONT_SIZE = 11

def apply_ml_chart_style(fig: go.Figure) -> go.Figure:
    """Единый стиль оформления ML-визуализаций."""
    fig.update_layout(
        template="plotly_white",
        font=dict(
            family=ML_CHART_FONT,
            size=ML_CHART_FONT_SIZE,
        ),
        legend=dict(
            font=dict(size=ML_LEGEND_FONT_SIZE),
        ),
    )

    fig.update_xaxes(
        tickfont=dict(size=ML_CHART_FONT_SIZE),
        title_font=dict(size=ML_AXIS_TITLE_SIZE),
    )

    fig.update_yaxes(
        tickfont=dict(size=ML_CHART_FONT_SIZE),
        title_font=dict(size=ML_AXIS_TITLE_SIZE),
    )

    return fig


def _normalize_df(df: pd.DataFrame) -> pd.DataFrame:
    data = df.copy()
    data[Col.CREATED] = pd.to_datetime(data[Col.CREATED], utc=True, errors="coerce")
    data = data.dropna(subset=[Col.CREATED]).copy()

    data["Уровень"] = (
        parse_severity(data[Col.SEVERITY])
        .map(lambda s: s.label, na_action="ignore")
        .fillna(UNSPECIFIED)
    )

    return data


def _get_period_bounds(df: pd.DataFrame, period: str):
    end = df[Col.CREATED].max()

    if period == "24 часа":
        start = end - pd.Timedelta(hours=24)
    elif period == "7 дней":
        start = end - pd.Timedelta(days=7)
    elif period == "30 дней":
        start = end - pd.Timedelta(days=30)
    elif period == "Год":
        start = end - pd.DateOffset(years=1)
    else:
        start = df[Col.CREATED].min()

    return start, end


def _choose_frequency(start, end):
    hours = (end - start).total_seconds() / 3600
    days = hours / 24

    if hours <= 1:
        return "5min"

    if hours <= 12:
        return "15min"

    if days <= 7:
        return "h"

    if days < 183:
        return "D"

    if days < 730:
        return "W-MON"

    return "MS"


def _prepare_grouped(df, start, end, freq):
    data = df[(df[Col.CREATED] >= start) & (df[Col.CREATED] < end)].copy()

    start_naive = start.tz_localize(None)
    # end не входит в интервал: последний столбец - тот, где лежит момент перед end
    end_naive = (end - pd.Timedelta(microseconds=1)).tz_localize(None)

    # Используем начало интервала как временную метку.
    if freq == "MS":
        first = start_naive.to_period("M").start_time
        last = end_naive.to_period("M").start_time

        def floor_time(s):
            return s.dt.to_period("M").dt.start_time

    elif freq == "W-MON":
        first = start_naive.to_period("W-SUN").start_time
        last = end_naive.to_period("W-SUN").start_time

        def floor_time(s):
            return s.dt.to_period("W-SUN").dt.start_time

    else:
        first = start_naive.floor(freq)
        last = end_naive.floor(freq)

        def floor_time(s):
            return s.dt.floor(freq)

    timeline = pd.date_range(
        first,
        last,
        freq="7D" if freq == "W-MON" else freq,
    )

    data["Время"] = floor_time(data[Col.CREATED].dt.tz_localize(None))

    grouped = (
        data.groupby(["Время", "Уровень"])
        .size()
        .unstack(fill_value=0)
        .reindex(columns=list(SEVERITY_COLORS), fill_value=0)
        .reindex(timeline, fill_value=0)
    )

    grouped.index.name = "Время"

    return grouped.reset_index()


def _next_bucket_start(start, freq):
    durations = {
        "5min": pd.Timedelta(minutes=5),
        "15min": pd.Timedelta(minutes=15),
        "h": pd.Timedelta(hours=1),
        "D": pd.Timedelta(days=1),
        "W-MON": pd.Timedelta(days=7),
    }

    if freq == "MS":
        return start + pd.DateOffset(months=1)

    return start + durations[freq]


def _format_interval(start, end, freq):
    if freq == "MS":
        return start.strftime("%m.%Y")

    if freq in ("D", "W-MON"):
        last_day = end - pd.Timedelta(days=1)
        return f"{start:%d.%m.%Y} — {last_day:%d.%m.%Y}"

    return f"{start:%d.%m.%Y %H:%M} — {end:%d.%m.%Y %H:%M}"


def _bar_width_ms(freq):
    widths = {
        "5min": 5 * 60 * 1000,
        "15min": 15 * 60 * 1000,
        "h": 60 * 60 * 1000,
        "D": 24 * 60 * 60 * 1000,
        "W-MON": 7 * 24 * 60 * 60 * 1000,
    }

    if freq == "MS":
        return None

    return widths[freq] * 0.75


def build_incident_chart(
    df: pd.DataFrame,
    date_from: date,
    date_to: date,
    visible_range: tuple | None = None,
):
    """Динамика инцидентов за даты [date_from, date_to], обе включительно."""
    data = _normalize_df(df)

    if data.empty:
        fig = go.Figure()
        fig.add_annotation(
            text="Нет данных для отображения",
            x=0.5,
            y=0.5,
            xref="paper",
            yref="paper",
            showarrow=False,
        )
        return fig

    base_start = pd.Timestamp(date_from, tz="UTC")
    # Последний выбранный день включается целиком
    base_end = pd.Timestamp(date_to, tz="UTC") + pd.Timedelta(days=1)

    start, end = base_start, base_end
    if visible_range is not None:
        vr_start, vr_end = visible_range
        start = max(base_start, vr_start)
        end = min(base_end, vr_end)

    freq = _choose_frequency(start, end)
    grouped = _prepare_grouped(data, start, end, freq)

    fig = go.Figure()

    # Подписи интервалов для всплывающей подсказки
    interval_labels = []

    for timestamp in grouped["Время"]:
        interval_end = _next_bucket_start(timestamp, freq)

        interval_labels.append(_format_interval(timestamp, interval_end, freq))

    if freq == "MS":
        widths = [
            (_next_bucket_start(ts, freq) - ts).total_seconds() * 1000 * 0.75
            for ts in grouped["Время"]
        ]
    else:
        widths = _bar_width_ms(freq)

    centers = [ts + (_next_bucket_start(ts, freq) - ts) / 2 for ts in grouped["Время"]]

    for level, color in SEVERITY_COLORS.items():
        fig.add_bar(
            x=centers,
            y=grouped[level],
            name=level,
            marker_color=color,
            width=widths,
            customdata=interval_labels,
            hovertemplate=("%{customdata}<br>Инцидентов: %{y:d}<extra></extra>"),
        )

    fig.update_layout(
        barmode="stack",
        bargap=0.18,
        autosize=True,
        margin={"l": 40, "r": 20, "t": 20, "b": 54},
        hovermode="closest",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend={
            "orientation": "h",
            "x": 0,
            "y": -0.13,
            "xanchor": "left",
            "yanchor": "top",
        },
        xaxis={
            "title": None,
            "showgrid": False,
            "rangeslider": {"visible": False},
            "automargin": True,
        },
        yaxis={
            "title": "Количество инцидентов",
            "rangemode": "tozero",
            "gridcolor": "#E8ECF0",
            "zeroline": False,
            "tickformat": "d",
            "dtick": 1
            if grouped[list(SEVERITY_COLORS)].sum(axis=1).max() <= 10
            else None,
            "nticks": 8,
            "fixedrange": True,
        },
        dragmode="zoom",
        showlegend=True,
    )

    if visible_range is not None:
        display_start, display_end = visible_range
    else:
        display_start, display_end = base_start, base_end

    fig.update_xaxes(
        type="date",
        range=[
            display_start.tz_localize(None),
            display_end.tz_localize(None),
        ],
        autorange=False,
    )

    return fig


def extract_visible_range(payload: dict):
    if not payload:
        return None

    # Двойной клик / reset axes
    if payload.get("xaxis.autorange") is True:
        return None

    start = payload.get("xaxis.range[0]")
    end = payload.get("xaxis.range[1]")

    if start is None or end is None:
        rng = payload.get("xaxis.range")
        if isinstance(rng, (list, tuple)) and len(rng) == 2:
            start, end = rng

    if start is None or end is None:
        return None

    start = pd.to_datetime(start, utc=True, errors="coerce")
    end = pd.to_datetime(end, utc=True, errors="coerce")

    if pd.isna(start) or pd.isna(end):
        return None

    return start, end


# -----------------------------------------
# Краткая статистика
# -----------------------------------------

SUMMARY_MISSING_VALUES = {
    "",
    "не указан",
}


def _count_missing(df: pd.DataFrame, column: str) -> int:
    if column not in df.columns:
        return 0

    values = df[column].astype("string").str.strip().str.casefold()

    return int((values.isna() | values.isin(SUMMARY_MISSING_VALUES)).sum())


def _count_summary_metrics(data: pd.DataFrame) -> dict:
    if data.empty:
        return {
            "new": 0,
            "critical": 0,
            "no_verdict": 0,
            "no_owner": 0,
        }

    return {
        "new": len(data),
        "critical": int((data["Уровень"] == Severity.CRITICAL.label).sum()),
        "no_verdict": _count_missing(
            data,
            Col.VERDICT,
        ),
        "no_owner": _count_missing(
            data,
            Col.ASSIGNEE,
        ),
    }


def calculate_summary_comparison(
    df: pd.DataFrame,
    period: str = Period.DAY,
    date_from=None,
    date_to=None,
) -> dict:

    data = _normalize_df(df)

    empty = _count_summary_metrics(data.iloc[0:0])
    changes = {key: NO_DATA for key in empty}

    if data.empty:
        return {
            "current": empty,
            "changes": changes,
        }

    custom_range = date_from is not None and date_to is not None

    if custom_range:
        start = pd.Timestamp(date_from).tz_localize("UTC")
        end = pd.Timestamp(date_to).tz_localize("UTC") + pd.Timedelta(days=1)
    else:
        start, end = _get_period_bounds(data, period)

    # Текущий период
    current_data = data[
        (data[Col.CREATED] >= start)
        & ((data[Col.CREATED] < end) if custom_range else (data[Col.CREATED] <= end))
    ]

    current = _count_summary_metrics(current_data)

    if period == Period.ALL_TIME and not custom_range:
        return {
            "current": current,
            "changes": changes,
        }

    # Предыдущий период той же продолжительности
    duration = end - start
    previous_start = start - duration

    previous_data = data[
        (data[Col.CREATED] >= previous_start) & (data[Col.CREATED] < start)
    ]

    previous = _count_summary_metrics(previous_data)

    # Процентные изменения
    for key, value in current.items():
        old_value = previous[key]

        if old_value == 0:
            changes[key] = NO_DATA
            continue

        difference = (value - old_value) / old_value * 100

        if difference > 0:
            arrow = "↑"
        elif difference < 0:
            arrow = "↓"
        else:
            arrow = "→"

        changes[key] = f"{arrow} {abs(difference):.0f}%"

    return {
        "current": current,
        "changes": changes,
    }


def _overview_values(data, column, missing_label):
    values = data.get(
        column,
        pd.Series(pd.NA, index=data.index, dtype="string"),
    )
    values = values.astype("string").str.strip()

    missing = values.isna() | values.str.casefold().isin(SUMMARY_MISSING_VALUES)

    return values.mask(missing, missing_label)


def _format_wait(seconds):
    if pd.isna(seconds):
        return NO_DATA

    seconds = round(seconds)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)

    if days:
        return f"{days} д {hours} ч"
    if hours:
        return f"{hours} ч {minutes} мин"
    if minutes:
        return f"{minutes} мин {seconds} с"

    return f"{seconds} с"


def _overview_bar(values, total, limit=None):
    counts = values.value_counts()

    if limit is not None:
        counts = counts.head(limit)

    fig = go.Figure()
    fig.update_layout(
        autosize=True,
        margin={"l": 145, "r": 8, "t": 8, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={
            "family": "Arial, sans-serif",
            "size": 11,
            "color": "#625c5a",
        },
        showlegend=False,
        bargap=0.48,
        xaxis={"visible": False, "fixedrange": True},
        yaxis={
            "fixedrange": True,
            "autorange": "reversed",
            "showgrid": False,
        },
    )

    if counts.empty:
        fig.update_layout(margin={"l": 8, "r": 8, "t": 8, "b": 8})
        fig.update_yaxes(visible=False)
        fig.add_annotation(
            text="Нет данных за период",
            x=0.5,
            y=0.5,
            xref="paper",
            yref="paper",
            showarrow=False,
        )
        return fig

    labels = counts.index.astype(str).tolist()

    ticktext = [
        "<br>".join(
            escape(line)
            for line in wrap(
                shorten(label, width=38, placeholder="…"),
                width=20,
            )
        )
        for label in labels
    ]

    fig.add_bar(
        x=counts.tolist(),
        y=labels,
        orientation="h",
        marker_color=[
            "#DDD8D5" if label in {"Без вердикта", "Не указан"} else "#8D8683"
            for label in labels
        ],
        text=[str(count) for count in counts],
        textposition="outside",
        cliponaxis=False,
        customdata=[escape(label) for label in labels],
        hovertemplate=("%{customdata}<br>Карточек: %{x:d}<extra></extra>"),
    )

    fig.update_xaxes(range=[0, int(counts.max()) * 1.7])
    fig.update_yaxes(
        tickvals=labels,
        ticktext=ticktext,
        type="category",
    )

    return fig


def build_dashboard_overview(
    df,
    period=Period.DAY,
    date_from=None,
    date_to=None,
):
    data = _normalize_df(df)

    if not data.empty:
        if date_from is not None and date_to is not None:
            start = pd.Timestamp(date_from).tz_localize("UTC")
            end = pd.Timestamp(date_to).tz_localize("UTC") + pd.Timedelta(days=1)

            # Последний выбранный день включается полностью
            data = data[(data[Col.CREATED] >= start) & (data[Col.CREATED] < end)]
        else:
            start, end = _get_period_bounds(data, period)
            data = data[data[Col.CREATED].between(start, end)]

    total = len(data)

    flags = (
        _overview_values(data, Col.SLA_TAKE_OVERDUE, "")
        .str.casefold()
        .map(
            {
                "true": True,
                "1": True,
                "1.0": True,
                "да": True,
                "false": False,
                "0": False,
                "0.0": False,
                "нет": False,
            }
        )
    )

    known = int(flags.notna().sum())
    overdue = int(flags.eq(True).sum())

    taken = pd.to_datetime(
        data.get(
            Col.TAKEN_AT,
            pd.Series(pd.NaT, index=data.index),
        ),
        format="mixed",
        dayfirst=True,
        utc=True,
        errors="coerce",
    )

    seconds = (taken - data[Col.CREATED]).dt.total_seconds()

    # Пропуски и взятие в работу раньше создания исключаются
    valid = seconds[seconds.notna() & seconds.ge(0)]

    return {
        "sla_value": str(overdue) if known else NO_DATA,
        "sla_note": (
            f"{overdue / known:.1%} среди {known} карточек с известным SLA"
            if known
            else "Нет заполненного SLA"
        ),
        "take_value": (_format_wait(valid.median()) if not valid.empty else NO_DATA),
        "take_note": f"Медиана по {len(valid)} из {total} карточек",
        "types_figure": _overview_bar(
            _overview_values(data, Col.INCIDENT_TYPE, "Не указан"),
            total,
            limit=5,
        ),
        "verdicts_figure": _overview_bar(
            _overview_values(data, Col.VERDICT, "Без вердикта"),
            total,
        ),
    }


def build_confusion_matrix_figure(cm: MLModelConfusionMatrix) -> go.Figure:
    labels = ["Решён", "False Positive"]
    counts = [[cm.tp, cm.fn], [cm.fp, cm.tn]]
    shares = [[value / max(sum(row), 1) for value in row] for row in counts]

    # 22114 -> 22 114
    texts = [[f"{value:,}".replace(",", " ") for value in row] for row in counts]

    fig = go.Figure(
        go.Heatmap(
            z=shares,
            x=labels,
            y=labels,
            text=texts,
            zmin=0,
            zmax=1,
            colorscale="Blues",
            showscale=False,
            texttemplate="%{text}<br>%{z:.0%}",
            textfont={"size": 14},
            hovertemplate=(
                "Факт: %{y}<br>Прогноз: %{x}<br>"
                "Инцидентов: %{text}<br>Доля от факта: %{z:.1%}<extra></extra>"
            ),
        )
    )
    fig.update_layout(
        autosize=True,
        margin={"l": 8, "r": 8, "t": 8, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "Arial, sans-serif", "size": 12, "color": "#625c5a"},
        xaxis={"title": {"text": "Прогноз модели"}, "side": "top", "fixedrange": True},
        yaxis={
            "title": {"text": "Реальное значение"},
            "autorange": "reversed",
            "fixedrange": True,
        },
    )
    return apply_ml_chart_style(fig)


def build_shap_figure(shap_df: pd.DataFrame) -> go.Figure:
    top = (
        shap_df.assign(importance=shap_df["shap_values"].abs())
        .nlargest(10, "importance")
        .sort_values("importance")
    )

    colors = ["#d65b5b" if value > 0 else "#438ac5" for value in top["shap_values"]]

    figure = go.Figure(
        go.Bar(
            x=top["shap_values"],
            y=top["features"],
            orientation="h",
            marker_color=colors,
        )
    )

    figure.update_layout(
        xaxis_title="SHAP value (log-odds)",
        height=400,
        margin={"l": 20, "r": 20, "t": 20, "b": 40},
        yaxis={"automargin": True},
    )
    return apply_ml_chart_style(figure)


def build_group_shap_figure(
    shap_df: pd.DataFrame,
    top_n: int | None = 10,
) -> go.Figure:

    top = shap_df.sort_values(
        "shap_values",
        ascending=False,
    )

    if top_n is not None:
        top = top.head(top_n)

    top = top.sort_values("shap_values")
    figure = go.Figure(
        go.Bar(
            x=top["shap_values"],
            y=top["features"],
            orientation="h",
            marker_color="#d65b5b",
        )
    )

    figure.update_layout(
        xaxis_title="Средний SHAP по набору",
        margin={"l": 20, "r": 20, "t": 20, "b": 40},
        yaxis={"automargin": True},
    )

    return apply_ml_chart_style(figure)


def build_threshold_figure(
    df: pd.DataFrame,
    current_threshold: float,
) -> go.Figure:
    """График зависимости качества модели от порога классификации."""
    fig = go.Figure()

    for column, label, color in (
        ("Precision", "Precision", "#3684b9"),
        ("Recall", "Recall", "#26978c"),
        ("F1", "F1-score", "#8794aa"),
    ):
        fig.add_trace(
            go.Scatter(
                x=df["Threshold"],
                y=df[column],
                mode="lines+markers",
                name=label,
                line=dict(color=color, width=2),
                marker=dict(size=6),
                hovertemplate=(
                    "Порог: %{x:.1f}<br>"
                    "Значение: %{y:.1%}"
                    "<extra></extra>"
                ),
            )
        )

    fig.add_vline(
        x=current_threshold,
        line_dash="dash",
        line_color="#64748b",
        annotation_text=f"Порог: {current_threshold:g}",
        annotation_position="top left",
    )

    fig.update_layout(
        template="plotly_white",
        margin=dict(l=45, r=15, t=25, b=65),
        hovermode="x unified",
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.25,
            xanchor="center",
            x=0.5,
        ),
        xaxis=dict(
            title="Порог классификации",
            tickmode="array",
            tickvals=df["Threshold"].tolist(),
            range=[0, 1],
        ),
        yaxis=dict(
            title="Значение метрики",
            range=[0, 1],
            tickformat=".0%",
        ),
    )

    return apply_ml_chart_style(fig)


def build_classification_sankey_figure(
    confusion_matrix,
) -> go.Figure:
    """Диаграмма потоков классификации модели."""

    tp = confusion_matrix.tp
    tn = confusion_matrix.tn
    fp = confusion_matrix.fp
    fn = confusion_matrix.fn

    total = tp + tn + fp + fn

    values = [tp, fn, fp, tn]

    percentages = [
        value / total * 100 if total else 0
        for value in values
    ]

    fig = go.Figure(
        go.Sankey(
            arrangement="fixed",
            node=dict(
                pad=20,
                thickness=16,
                line=dict(
                    color="rgba(0, 0, 0, 0)",
                    width=0,
                ),
                label=[
                    "Решён",
                    "False Positive",
                    "Решён",
                    "False Positive",
                ],
                color=[
                    "#3684b9",
                    "#94a3b8",
                    "#3684b9",
                    "#94a3b8",
                ],
                x=[0.02, 0.02, 0.98, 0.98],
                y=[0.05, 0.55, 0.15, 0.75],
                hovertemplate=(
                    "%{label}<br>"
                    "Карточек: %{value:,.0f}"
                    "<extra></extra>"
                ),
            ),
            link=dict(
                source=[0, 0, 1, 1],
                target=[2, 3, 2, 3],
                value=values,
                color=[
                    "rgba(54, 132, 185, 0.55)",
                    "rgba(212, 84, 104, 0.75)",
                    "rgba(197, 138, 46, 0.65)",
                    "rgba(148, 163, 184, 0.45)",
                ],
                label=[
                    "TP — обнаруженные инциденты",
                    "FN — пропущенные инциденты",
                    "FP — ложные тревоги",
                    "TN — верно отклонённые тревоги",
                ],
                customdata=percentages,
                hovertemplate=(
                    "%{label}<br>"
                    "Карточек: %{value:,.0f}<br>"
                    "Доля выборки: %{customdata:.1f}%"
                    "<extra></extra>"
                ),
            ),
        )
    )

    fig.add_annotation(
        x=0,
        y=1.15,
        xref="paper",
        yref="paper",
        text="Реальный класс",
        showarrow=False,
        xanchor="left",
    )

    fig.add_annotation(
        x=1,
        y=1.15,
        xref="paper",
        yref="paper",
        text="Прогноз модели",
        showarrow=False,
        xanchor="right",
    )

    fig.update_layout(
        template="plotly_white",
        margin=dict(l=10, r=10, t=35, b=15),
        font=dict(size=12),
    )

    return apply_ml_chart_style(fig)


def build_problematic_rules(
    predictions: pd.DataFrame,
    top_n: int = 10,
) -> pd.DataFrame:
    """Топ правил по количеству ошибочных прогнозов модели."""
    errors = predictions.loc[
        predictions[PredictionCol.RESULT].isin(
            [
                PredictionResult.FALSE_ALARM,
                PredictionResult.MISSED,
            ]
        )
    ]

    summary = (
        errors.groupby([Col.NAME, PredictionCol.RESULT])
        .size()
        .unstack(fill_value=0)
        .reindex(
            columns=[
                PredictionResult.FALSE_ALARM,
                PredictionResult.MISSED,
            ],
            fill_value=0,
        )
        .rename(
            columns={
                PredictionResult.FALSE_ALARM: "FP",
                PredictionResult.MISSED: "FN",
            }
        )
        .reset_index()
    )

    summary["Total"] = summary["FP"] + summary["FN"]

    return (
        summary.sort_values("Total", ascending=False)
        .head(top_n)
        .reset_index(drop=True)
    )


def build_problematic_rules_figure(
    predictions: pd.DataFrame,
    top_n: int = 10,
) -> go.Figure:
    """Двусторонняя диаграмма ошибок классификации по правилам."""
    summary = build_problematic_rules(predictions, top_n)

    fig = go.Figure()

    if summary.empty:
        fig.add_annotation(
            text="Ошибочные прогнозы отсутствуют",
            x=0.5,
            y=0.5,
            xref="paper",
            yref="paper",
            showarrow=False,
        )

        fig.update_layout(
            template="plotly_white",
            xaxis=dict(visible=False),
            yaxis=dict(visible=False),
        )

        return fig

    rule_names = summary[Col.NAME].astype(str)

    short_names = rule_names.map(
        lambda name: name if len(name) <= 30 else name[:29] + "…"
    )

    fig.add_trace(
        go.Bar(
            y=rule_names,
            x=-summary["FP"],
            name="Ложные тревоги (FP)",
            orientation="h",
            marker_color="#d5a047",
            customdata=summary["FP"],
            hovertemplate=(
                "%{y}<br>"
                "Ложные тревоги: %{customdata}"
                "<extra></extra>"
            ),
        )
    )

    fig.add_trace(
        go.Bar(
            y=rule_names,
            x=summary["FN"],
            name="Пропуски (FN)",
            orientation="h",
            marker_color="#d45468",
            customdata=summary["FN"],
            hovertemplate=(
                "%{y}<br>"
                "Пропуски: %{customdata}"
                "<extra></extra>"
            ),
        )
    )

    max_count = max(
        int(summary["FP"].max()),
        int(summary["FN"].max()),
        1,
    )

    tick_step = max(1, (max_count + 3) // 4)
    axis_limit = tick_step * 4

    ticks = list(
        range(-axis_limit, axis_limit + 1, tick_step)
    )

    fig.update_layout(
        template="plotly_white",
        barmode="relative",
        bargap=0.25,
        margin=dict(l=10, r=15, t=35, b=45),
        legend=dict(
            orientation="h",
            x=0.5,
            xanchor="center",
            y=1.05,
            yanchor="bottom",
        ),
        xaxis=dict(
            title="Количество ошибок",
            range=[-axis_limit, axis_limit],
            tickmode="array",
            tickvals=ticks,
            ticktext=[str(abs(value)) for value in ticks],
            zeroline=True,
            zerolinecolor="#94a3b8",
            zerolinewidth=1,
        ),
        yaxis=dict(
            autorange="reversed",
            automargin=True,
            tickmode="array",
            tickvals=rule_names.tolist(),
            ticktext=short_names.tolist(),
            tickfont=dict(size=11),
        ),
        font=dict(size=12),
    )

    return apply_ml_chart_style(fig)


def build_shap_beeswarm_figure(
    shap_matrix: pd.DataFrame,
    top_n: int | None = 10,
    max_samples: int = 1000,
) -> go.Figure:
    """Распределение SHAP-значений по признакам выбранного набора."""
    fig = go.Figure()

    if shap_matrix.empty:
        fig.add_annotation(
            text="Нет данных для отображения SHAP",
            x=0.5,
            y=0.5,
            xref="paper",
            yref="paper",
            showarrow=False,
        )
        return fig

    # Сортируем признаки по средней абсолютной важности
    feature_importance = (
        shap_matrix.abs()
        .mean(axis=0)
        .sort_values(ascending=False)
    )

    if top_n is not None:
        feature_importance = feature_importance.head(top_n)

    feature_order = feature_importance.index.tolist()

    # Ограничиваем количество отображаемых карточек
    sample = shap_matrix

    if len(sample) > max_samples:
        sample = sample.sample(
            n=max_samples,
            random_state=42,
        )

    rng = np.random.default_rng(42)

    for row_index, feature in enumerate(feature_order):
        values = sample[feature].to_numpy(dtype=float)
        entity_ids = sample.index.to_numpy()

        valid = np.isfinite(values)
        values = values[valid]
        entity_ids = entity_ids[valid]

        if len(values) == 0:
            continue

        # Распределяем точки по вертикали с учётом
        # локальной плотности SHAP-значений
        offsets = np.zeros(len(values))

        bins = np.linspace(
            values.min(),
            values.max(),
            61,
        )

        bin_indices = np.digitize(
            values,
            bins[1:-1],
        )

        for bin_index in np.unique(bin_indices):
            indices = np.flatnonzero(
                bin_indices == bin_index
            )

            rng.shuffle(indices)

            positions = np.arange(len(indices))
            positions = np.where(
                positions % 2 == 0,
                positions // 2,
                -(positions + 1) // 2,
            )

            offsets[indices] = positions

        max_offset = max(
            np.abs(offsets).max(),
            1,
        )

        offsets = offsets / max_offset * 0.35

        fig.add_trace(
            go.Scattergl(
                x=values,
                y=row_index + offsets,
                mode="markers",
                name=feature,
                showlegend=False,
                marker=dict(
                    size=5,
                    opacity=0.65,
                    color=np.where(
                        values > 0,
                        "#d45468",
                        np.where(
                            values < 0,
                            "#3684b9",
                            "#94a3b8",
                        ),
                    ),
                ),
                customdata=entity_ids,
                hovertemplate=(
                    f"Признак: {feature}<br>"
                    "Карточка: %{customdata}<br>"
                    "SHAP: %{x:.4f}"
                    "<extra></extra>"
                ),
            )
        )

    # Обозначения направлений влияния
    for label, color in (
        ("Повышает прогноз «Решён»", "#d45468"),
        ("Снижает прогноз «Решён»", "#3684b9"),
    ):
        fig.add_trace(
            go.Scatter(
                x=[None],
                y=[None],
                mode="markers",
                name=label,
                marker=dict(
                    size=8,
                    color=color,
                ),
                showlegend=True,
                hoverinfo="skip",
            )
        )

    fig.add_vline(
        x=0,
        line_color="#94a3b8",
        line_width=1,
    )

    fig.update_layout(
        template="plotly_white",
        margin=dict(l=10, r=15, t=15, b=65),
        xaxis=dict(
            title="Значение SHAP (log-odds)",
            zeroline=False,
        ),
        yaxis=dict(
            tickmode="array",
            tickvals=list(range(len(feature_order))),
            ticktext=feature_order,
            range=[len(feature_order) - 0.5, -0.5],
            automargin=True,
            tickfont=dict(size=11),
        ),
        legend=dict(
            orientation="h",
            x=0.5,
            xanchor="center",
            y=-0.25,
            yanchor="top",
            font=dict(size=10),
        ),
        font=dict(size=12),
    )

    return apply_ml_chart_style(fig)

def build_shap_result_heatmap_figure(
    predictions: pd.DataFrame,
    shap_matrix: pd.DataFrame,
) -> go.Figure | None:
    """Тепловая карта среднего SHAP по типам прогнозов: TP, FN, TN, FP."""

    if predictions is None or predictions.empty:
        return None

    if shap_matrix is None or shap_matrix.empty:
        return None

    feature_order = (
        shap_matrix.abs()
        .mean(axis=0)
        .sort_values(ascending=False)
        .index.tolist()
    )

    shap_matrix = shap_matrix.loc[:, feature_order]

    prediction_ids = predictions[Col.ID].astype(str)

    tp_ids = prediction_ids[
        (predictions[PredictionCol.RESULT] == PredictionResult.MATCH)
        & (predictions[PredictionCol.ACTUAL] == VERDICT_RESOLVED)
    ]

    tn_ids = prediction_ids[
        (predictions[PredictionCol.RESULT] == PredictionResult.MATCH)
        & (predictions[PredictionCol.ACTUAL] == VERDICT_FALSE_POSITIVE)
    ]

    fp_ids = prediction_ids[
        predictions[PredictionCol.RESULT] == PredictionResult.FALSE_ALARM
    ]

    fn_ids = prediction_ids[
        predictions[PredictionCol.RESULT] == PredictionResult.MISSED
    ]

    groups = [
        ("TP", "Обнаруженные", tp_ids),
        ("FN", "Пропущенные", fn_ids),
        ("TN", "Верно отклонённые", tn_ids),
        ("FP", "Ложные тревоги", fp_ids),
    ]

    heatmap_columns = []
    heatmap_values = []

    for short_label, full_label, ids in groups:
        ids = ids.astype(str)
        subset = shap_matrix.loc[shap_matrix.index.intersection(ids)]

        if subset.empty:
            values = np.full(len(shap_matrix.columns), np.nan)
        else:
            values = subset.mean(axis=0).to_numpy()

        heatmap_columns.append(f"{short_label}<br><sup>{full_label}</sup>")
        heatmap_values.append(values)

    z = np.column_stack(heatmap_values)
    features = list(shap_matrix.columns)

    text = [
    [
        f"{value:+.2f}" if np.isfinite(value) else "—"
        for value in row
    ]
    for row in z
    ]

    finite_values = np.abs(z[np.isfinite(z)])

    abs_max = (
        float(finite_values.max())
        if finite_values.size
        else 1.0
    )

    if abs_max == 0:
        abs_max = 1.0

    fig = go.Figure(
        data=go.Heatmap(
            z=z,
            x=heatmap_columns,
            y=features,
            zmid=0,
            zmin=-abs_max,
            zmax=abs_max,
            colorscale=[
                [0.0, "#2b83ba"],
                [0.5, "#f7f7f7"],
                [1.0, "#d95f75"],
            ],
            text=text,
            texttemplate="%{text}",
            textfont={"size": 12},
            hovertemplate=(
                "Признак: %{y}<br>"
                "Группа: %{x}<br>"
                "Средний SHAP: %{z:.3f}<extra></extra>"
            ),
            colorbar=dict(
                orientation="h",
                x=0.5,
                xanchor="center",
                y=-0.04,
                yanchor="top",
                len=0.75,
                thickness=12,
                xpad=0,
                ypad=0,
                outlinewidth=0,
                tickmode="array",
                tickvals=[-abs_max, 0, abs_max],
                ticktext=[
                    "Снижает прогноз",
                    "0",
                    "Повышает прогноз",
                ],
                tickfont=dict(size=10),
            ),
        )
    )

    fig.update_layout(
        template="plotly_white",
        autosize=True,
        margin=dict(l=10, r=15, t=40, b=85),
        xaxis=dict(
            side="top",
            tickfont=dict(size=11),
        ),
        yaxis=dict(
            autorange="reversed",
            automargin=True,
            tickfont=dict(size=11),
        ),
    )

    return apply_ml_chart_style(fig)