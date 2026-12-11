from datetime import date
from types import SimpleNamespace

import pandas as pd

from soc_dashboard.constants import ALL
from soc_dashboard.domain.columns import Col
from soc_dashboard.domain.period import Period
from soc_dashboard.pages.dashboard import dashboard
from soc_dashboard.repository import IncidentRepository
from soc_dashboard.service import QUEUE_ID, IncidentService


def test_filters_update_queue_summary_and_charts(monkeypatch, tmp_path):
    incidents = pd.DataFrame(
        [
            ("p1", "2025-11-14 08:00", "Высокая", "Альфа", "A", "Решён"),
            ("p2", "2025-11-14 09:00", "Высокая", "Альфа", "A", "Решён"),
            ("c1", "2025-11-15 10:00", "Высокая", "Альфа", "A", "Решён"),
            ("c2", "2025-11-15 11:00", "Высокая", "Бета", "B", "False Positive"),
            ("c3", "2025-11-15 12:00", "Низкая", "Альфа", "C", "False Positive"),
        ],
        columns=[
            Col.ID,
            Col.CREATED,
            Col.SEVERITY,
            Col.ASSIGNEE,
            Col.INCIDENT_TYPE,
            Col.VERDICT,
        ],
    )
    path = tmp_path / "incidents.parquet"
    incidents.to_parquet(path)
    service = IncidentService(IncidentRepository(path))
    monkeypatch.setattr(dashboard, "get_incident_service", lambda: service)

    state = SimpleNamespace(search="", severity=ALL)
    day = date(2025, 11, 15)
    dashboard.apply_summary_period(state, Period.CUSTOM, day, day)
    assert state.summary_new == state.queue_count == 3

    state.severity = "Высокая"
    dashboard.on_filter_change(state, "severity", state.severity)
    assert state.summary_new == state.queue_count == 2

    state.search = "  аЛьФа  "
    dashboard.on_filter_change(state, "search", state.search)
    assert state.queue_df[QUEUE_ID].tolist() == ["c1"]
    assert state.summary_new == 1
    assert state.summary_new_change == "↓ 50%"
    assert list(state.types_figure.data[0].y) == ["A"]
    assert list(state.verdicts_figure.data[0].y) == ["Решён"]
    assert sum(sum(trace.y) for trace in state.stats_figure.data) == 1

    zoom = {"xaxis.range": ["2025-11-15 09:00", "2025-11-15 13:00"]}
    dashboard.on_stats_range_change(state, "incident-stats-chart", zoom)
    assert sum(sum(trace.y) for trace in state.stats_figure.data) == 1

    state.search = "Нет совпадений"
    dashboard.on_filter_change(state, "search", state.search)
    assert state.summary_new == state.queue_count == 0
    assert not state.stats_figure.data

    dashboard.on_reset(state)
    assert state.summary_new == state.queue_count == 3
    assert sum(sum(trace.y) for trace in state.stats_figure.data) == 3
