from datetime import date

import pandas as pd

from soc_dashboard.constants import ALL, CARD_COLUMNS, CARD_FIELD, CARD_VALUE
from soc_dashboard.domain.columns import Col
from soc_dashboard.domain.severity import parse_severity
from soc_dashboard.repository import IncidentRepository

QUEUE_ID = "ID"
QUEUE_CREATED = "Создан (UTC)"

# Столбцы датасета, которые попадают в очередь как есть
QUEUE_PASSTHROUGH_COLUMNS = [
    Col.INCIDENT_TYPE,
    Col.SEVERITY,
    Col.VERDICT,
    Col.ASSIGNEE,
]

# Названия и порядок столбцов таблицы очереди
QUEUE_COLUMNS = [
    QUEUE_ID,
    QUEUE_CREATED,
    *QUEUE_PASSTHROUGH_COLUMNS,
]


def format_value(value) -> str:
    if pd.isna(value) or str(value).strip() == "":
        return "—"

    if isinstance(value, pd.Timestamp):
        return value.strftime("%d.%m.%Y %H:%M UTC")

    return str(value)


def empty_card() -> pd.DataFrame:
    return pd.DataFrame(columns=CARD_COLUMNS)


def _format_queue(incidents: pd.DataFrame) -> pd.DataFrame:
    queue = incidents.reindex(
        columns=[Col.ID, Col.CREATED, *QUEUE_PASSTHROUGH_COLUMNS]
    ).rename(columns={Col.ID: QUEUE_ID, Col.CREATED: QUEUE_CREATED})

    for column in QUEUE_COLUMNS[1:]:
        queue[column] = queue[column].map(format_value)

    return queue


def filter_incidents(
    incidents: pd.DataFrame,
    search: str,
    severity: str,
) -> pd.DataFrame:
    if severity != ALL:
        levels = incidents.reindex(columns=[Col.SEVERITY])[Col.SEVERITY]
        incidents = incidents.loc[levels.map(format_value).eq(severity)]

    search = search.strip()
    if search:
        matches = (
            _format_queue(incidents)
            .apply(
                lambda column: column.astype(str).str.contains(
                    search, case=False, regex=False, na=False
                )
            )
            .any(axis=1)
        )
        incidents = incidents.loc[matches]

    return incidents


def filter_incidents_by_period(
    incidents: pd.DataFrame,
    date_from: date | None,
    date_to: date | None,
) -> pd.DataFrame:
    if date_from is None or date_to is None:
        return incidents

    start = pd.Timestamp(date_from, tz="UTC")
    # Последний выбранный день включается целиком.
    end = pd.Timestamp(date_to, tz="UTC") + pd.Timedelta(days=1)
    created = incidents[Col.CREATED]
    return incidents.loc[created.ge(start) & created.lt(end)]


def build_queue(incidents: pd.DataFrame) -> pd.DataFrame:
    rows = incidents.reindex(columns=[Col.ID, Col.CREATED, *QUEUE_PASSTHROUGH_COLUMNS])
    priority = (
        parse_severity(rows[Col.SEVERITY])
        .map(lambda severity: severity.priority, na_action="ignore")
        .fillna(99)
    )
    rows = rows.assign(_priority=priority).sort_values(
        ["_priority", Col.CREATED],
        kind="stable",
        na_position="last",
    )
    return _format_queue(rows).reset_index(drop=True)


class IncidentService:
    def __init__(self, repository: IncidentRepository):
        self.repository = repository

    def get_queue(
        self,
        search: str = "",
        severity: str = ALL,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> pd.DataFrame:
        """Очередь инцидентов. Период фильтруется, только если заданы обе даты."""
        incidents = filter_incidents_by_period(
            self.repository.get_all(), date_from, date_to
        )
        return build_queue(filter_incidents(incidents, search, severity))

    def get_severities(self) -> list[str]:
        values = self.get_queue()[Col.SEVERITY].drop_duplicates().tolist()

        return [ALL, *values]

    def get_incident(self, entity_id: str) -> dict | None:
        return self.repository.get_by_id(entity_id)

    def get_card(self, entity_id: str) -> pd.DataFrame:
        incident = self.get_incident(entity_id)

        if incident is None:
            return empty_card()

        rows = [
            {
                CARD_FIELD: key,
                CARD_VALUE: format_value(value),
            }
            for key, value in incident.items()
        ]

        return pd.DataFrame(
            rows,
            columns=CARD_COLUMNS,
        )
