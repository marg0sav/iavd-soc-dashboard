class Col:
    """Названия столбцов исходного датасета инцидентов."""

    ID = "EntityId"
    CREATED = "Создан"
    DATE = "Дата"
    CLOSED_AT = "Дата закрытия (факт)"
    TAKEN_AT = "Дата взятия в работу"
    SLA_TAKE_OVERDUE = "SLA просрочен (взятие в работу)"
    INCIDENT_TYPE = "Тип инцидента"
    SEVERITY = "Критичность"
    NAME = "Наименование"
    VERDICT = "Вердикт"
    ASSIGNEE = "Ответственный"


# Столбцы с датами, которые приводятся к datetime при загрузке
DATETIME_COLUMNS = (
    Col.CREATED,
    Col.DATE,
    Col.CLOSED_AT,
    Col.TAKEN_AT,
)


class AdminCol:
    """Названия столбцов сводной статистики SOC-аналитиков."""

    ASSIGNEE = Col.ASSIGNEE
    ASSIGNED = "assigned"
    PROCESSED = "processed"
    WORKLOAD = "workload"
    COMPLETION_RATE = "completion_rate"
    AVG_PROCESSING = "avg_processing"
    MEDIAN_PROCESSING = "median_processing"
    SLA_KNOWN = "sla_known"
    SLA_OVERDUE = "sla_overdue"
    SLA_COMPLIANCE = "sla_compliance"
    PERIOD = "period"
    CREATED = "created"
    SLA_OVERDUE_RATE = "sla_overdue_rate"
