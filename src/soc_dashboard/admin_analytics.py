import pandas as pd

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