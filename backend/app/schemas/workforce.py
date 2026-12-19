from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

RequestId = Annotated[str, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$")]
Name = Annotated[str, Field(min_length=1, max_length=200)]
Minute = Annotated[int, Field(ge=0, le=1439)]
Regime = Literal["5x2", "6x1"]


def _strip(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    if not v:
        raise ValueError("Campo obrigatório.")
    return v


class Problem(BaseModel):
    rule: str
    severity: str
    message: str


# ---------- setores ----------


class SectorCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=100)]
    _s = field_validator("name")(_strip)


class SectorUpdate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    is_active: bool | None = None
    _s = field_validator("name")(_strip)


class SectorOut(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    store_id: UUID
    name: str
    is_active: bool


# ---------- pessoas e vínculos ----------


class ContractData(BaseModel):
    starts_on: date
    regime: Regime
    weekly_minutes: Annotated[int, Field(ge=60, le=3600)]
    daily_break_minutes: Annotated[int, Field(ge=0, le=600)]
    note: Annotated[str, Field(max_length=300)] | None = None


class ContractOut(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    starts_on: date
    ends_on: date | None
    regime: str
    weekly_minutes: int
    daily_break_minutes: int
    note: str | None


class EmployeeBase(BaseModel):
    full_name: Name
    job_title: Annotated[str, Field(min_length=1, max_length=100)]
    sector_id: UUID
    skill_sector_ids: list[UUID] = []
    payroll_code: Annotated[str, Field(max_length=10, pattern=r"^[0-9A-Za-z]*$")] | None = None
    _s = field_validator("full_name", "job_title")(_strip)


class EmployeeCreate(EmployeeBase):
    client_request_id: RequestId
    contract: ContractData


class EmployeeUpdate(BaseModel):
    full_name: Name | None = None
    job_title: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    sector_id: UUID | None = None
    skill_sector_ids: list[UUID] | None = None
    payroll_code: Annotated[str, Field(max_length=10, pattern=r"^[0-9A-Za-z]*$")] | None = None
    # Combinado fixo: enviar null tira o combinado.
    fixed_shift_id: UUID | None = None
    fixed_day_off: Annotated[int, Field(ge=0, le=6)] | None = None
    fixed_day_off_2: Annotated[int, Field(ge=0, le=6)] | None = None
    _s = field_validator("full_name", "job_title")(_strip)


class Terminate(BaseModel):
    ends_on: date


class SkillOut(BaseModel):
    id: UUID
    name: str


class EmployeeAccess(BaseModel):
    """Acesso ao app ligado à pessoa. Funcionário sem e-mail entra com a matrícula (username)."""

    user_id: UUID
    username: str | None
    email: str | None
    role: str
    is_active: bool


class EmployeeOut(BaseModel):
    id: UUID
    store_id: UUID
    full_name: str
    job_title: str
    sector_id: UUID
    sector_name: str
    skills: list[SkillOut]
    payroll_code: str | None
    is_active: bool
    current_contract: ContractOut | None
    user_id: UUID | None = None
    fixed_shift_id: UUID | None = None
    fixed_shift_code: str | None = None
    fixed_day_off: int | None = None
    fixed_day_off_2: int | None = None
    access: EmployeeAccess | None = None
    contracts: list[ContractOut] = []
    warnings: list[Problem] = []


# ---------- turnos ----------


class ShiftData(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=10, pattern=r"^[0-9A-Za-z]+$")]
    name: Annotated[str, Field(min_length=1, max_length=100)]
    start_minute: Minute
    end_minute: Minute
    break_minutes: Annotated[int, Field(ge=0, le=600)]
    break_start_minute: Minute | None = None
    _s = field_validator("name")(_strip)


class ShiftUpdate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    start_minute: Minute | None = None
    end_minute: Minute | None = None
    break_minutes: Annotated[int, Field(ge=0, le=600)] | None = None
    break_start_minute: Minute | None = None
    is_active: bool | None = None
    _s = field_validator("name")(_strip)


class ShiftCheckOut(BaseModel):
    span_minutes: int
    worked_minutes: int
    crosses_midnight: bool
    problems: list[Problem]


class ShiftOut(BaseModel):
    id: UUID
    store_id: UUID
    code: str
    name: str
    start_minute: int
    end_minute: int
    break_minutes: int
    break_start_minute: int | None
    is_active: bool
    worked_minutes: int
    crosses_midnight: bool
    problems: list[Problem]


# ---------- feriados ----------


class HolidayCreate(BaseModel):
    day: date
    name: Annotated[str, Field(min_length=1, max_length=100)]
    scope: Literal["nacional", "estadual", "municipal", "outro"]
    # Repetir todo ano na mesma data (feriado da cidade ou do estado): cadastra uma vez só.
    repeat: bool = False
    _s = field_validator("name")(_strip)


class HolidaySuggestionAdd(BaseModel):
    """Aceitar uma sugestão (Paixão, Corpus Christi, Carnaval): vale todo ano, com a data recalculada."""
    rule: Annotated[str, Field(max_length=20)]


class HolidayOut(BaseModel):
    """Feriado do ano: gravado (id) ou gerado pela regra (automatic, sem id)."""
    id: UUID | None
    store_id: UUID
    day: date
    name: str
    scope: str
    rule: str | None
    is_active: bool
    automatic: bool
    # Padrão da lei: volta todo ano e não dá para parar de repetir.
    by_law: bool


class HolidayDismiss(BaseModel):
    rule: Annotated[str, Field(max_length=20)]
    year: Annotated[int, Field(ge=2020, le=2100)]


class HolidaySuggestion(BaseModel):
    rule: str
    name: str
    scope: str
    day: date


class NationalLoad(BaseModel):
    year: Annotated[int, Field(ge=2020, le=2100)]


# ---------- regras ----------


class RuleCreate(BaseModel):
    key: str
    value: Any
    store_id: UUID | None = None
    origin: Literal["clt", "lei", "cct", "acordo", "empresa"]
    reference: Annotated[str, Field(min_length=3, max_length=200)]
    valid_from: date
    _s = field_validator("reference")(_strip)


class RuleEnd(BaseModel):
    valid_to: date


class RuleOut(BaseModel):
    id: UUID | None
    key: str
    label: str
    kind: str
    value: Any
    default: Any
    origin: str
    reference: str
    severity: str
    store_id: UUID | None
    valid_from: date | None
    valid_to: date | None
    source: str
    validated: bool


# ---------- loja ----------


class GeocodeCandidate(BaseModel):
    latitude: float
    longitude: float
    label: str


# ---------- etapa 6.2: cobertura mínima, exceções de data e escala ----------

DayEnd = Annotated[int, Field(ge=1, le=1440)]


class DemandData(BaseModel):
    sector_id: UUID
    weekdays: Annotated[int, Field(ge=0, le=127)] = 127
    on_date: date | None = None
    start_minute: Minute
    end_minute: DayEnd
    min_people: Annotated[int, Field(ge=0, le=50)]


class DemandUpdate(BaseModel):
    weekdays: Annotated[int, Field(ge=0, le=127)] | None = None
    start_minute: Minute | None = None
    end_minute: DayEnd | None = None
    min_people: Annotated[int, Field(ge=0, le=50)] | None = None


class DemandOut(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    store_id: UUID
    sector_id: UUID
    weekdays: int
    on_date: date | None
    start_minute: int
    end_minute: int
    min_people: int


class DayLimitCreate(BaseModel):
    day: date
    latest_end_minute: DayEnd
    reason: Annotated[str, Field(min_length=3, max_length=200)]


class DayLimitOut(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    store_id: UUID
    day: date
    latest_end_minute: int
    reason: str


class ScheduleCreate(BaseModel):
    client_request_id: RequestId
    starts_on: date
    ends_on: date
    week_start: Annotated[int, Field(ge=0, le=6)] | None = None
    note: Annotated[str, Field(max_length=300)] | None = None


class ScheduleOut(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    store_id: UUID
    starts_on: date
    ends_on: date
    week_start: int
    status: str
    version: int
    note: str | None


class CellEdit(BaseModel):
    employee_id: UUID
    day: date
    kind: Literal["turno", "folga", "compensa", "vazio"]  # compensa = folga do feriado trabalhado
    shift_id: UUID | None = None
    sector_id: UUID | None = None


class CellsUpdate(BaseModel):
    version: int
    changes: Annotated[list[CellEdit], Field(min_length=1, max_length=500)]


class CellOut(BaseModel):
    employee_id: UUID
    day: date
    kind: str
    shift_code: str | None
    sector_id: UUID | None
    start_minute: int | None
    end_minute: int | None
    break_minutes: int | None
    break_start_minute: int | None
    locked: bool = False  # dia do histórico que vem de escala publicada
    approved: bool = False  # folga de feriado aprovada pelo gerente


class GridDay(BaseModel):
    day: date
    weekday: int
    holiday: str | None
    latest_end_minute: int | None


class GridPerson(BaseModel):
    id: UUID
    full_name: str
    job_title: str
    sector_id: UUID
    skill_sector_ids: list[UUID]
    regime: str | None
    weekly_minutes: int | None
    leave: dict[date, str] = {}  # dia -> tipo de afastamento (férias, atestado...)
    holiday_bank: list[date] = []  # feriados trabalhados antes do período com a folga ainda não tirada


class IssueOut(BaseModel):
    rule: str
    severity: str
    message: str
    employee_id: UUID | None
    day: date | None
    sector_id: UUID | None


class GapOut(BaseModel):
    sector_id: UUID
    day: date
    start_minute: int
    end_minute: int
    required: int
    scheduled: int
    minutes: int


class CoverageOut(BaseModel):
    sector_id: UUID
    required_minutes: int
    covered_minutes: int
    percent: float | None


class SummaryOut(BaseModel):
    employee_id: UUID
    worked_days: int
    off_days: int
    empty_days: int
    worked_minutes: int
    sundays_worked: int
    sundays_off: int
    leave_days: int = 0
    holiday_off_days: int = 0
    bank_days: int = 0


class ReportOut(BaseModel):
    issues: list[IssueOut]
    gaps: list[GapOut]
    coverage: list[CoverageOut]
    summaries: list[SummaryOut]
    notes: list[str]
    blocking: int


class GridOut(BaseModel):
    schedule: ScheduleOut
    days: list[GridDay]
    history_days: list[GridDay] = []
    people: list[GridPerson]
    sectors: list[SectorOut]
    shifts: list[ShiftOut]
    cells: list[CellOut]
    history: list[CellOut] = []
    history_locked_days: list[date] = []
    report: ReportOut
    revision: int | None = None  # última revisão publicada
    generation: dict[str, Any] | None = None  # resultado da última geração automática
    can_undo: bool = False
    # A loja exige aprovação do gerente para a folga de feriado (a grade mostra as que esperam por ele).
    holiday_off_approval: bool = False


# ---------- etapa 6.3: geração, publicação, mural e minha escala ----------


class VersionIn(BaseModel):
    version: int


class HolidayBankEntry(BaseModel):
    day: date
    kind: Literal["feriado", "folga"]  # feriado trabalhado (crédito) | folga de feriado (débito)
    holiday_name: str | None = None
    minutes: int  # positivo = crédito; negativo = débito
    published: bool  # False = está num rascunho (previsão)
    approved: bool | None = None  # folga de feriado: aprovada pelo gerente


class HolidayBankPerson(BaseModel):
    employee_id: UUID
    full_name: str
    # Só escalas publicadas: positivo = a loja deve folga; negativo = a pessoa deve horas.
    balance_minutes: int = 0
    balance_days: int = 0
    planned_balance_minutes: int = 0  # contando também os rascunhos
    planned_balance_days: int = 0
    pending_approval: int = 0
    entries: list[HolidayBankEntry] = []


class HolidayBankOut(BaseModel):
    store_id: UUID
    people: list[HolidayBankPerson]


class CellKey(BaseModel):
    employee_id: UUID
    day: date


class HolidayOffReview(BaseModel):
    """Folgas de feriado trabalhado que o gerente aprova ou recusa (recusar deixa o dia em branco)."""

    version: int
    approve: Annotated[list[CellKey], Field(max_length=2000)] = []
    reject: Annotated[list[CellKey], Field(max_length=2000)] = []


class GenerateIn(BaseModel):
    version: int
    keep_filled: bool = True
    time_limit_s: Annotated[int, Field(ge=5, le=60)] = 20


class GenerateOut(BaseModel):
    status: str
    message: str
    seconds: float
    uncovered_minutes: int | None
    grid: GridOut


class PublishIn(BaseModel):
    version: int
    reason: Annotated[str, Field(min_length=5, max_length=500)] | None = None
    alert_decision: Annotated[str, Field(min_length=5, max_length=500)] | None = None


class RevisionOut(BaseModel):
    model_config = {"from_attributes": True}
    number: int
    published_at: datetime
    reason: str | None
    alert_decision: str | None
    alerts: int
    uncovered_minutes: int


class ChangeOut(BaseModel):
    employee_id: UUID
    day: date
    before: str
    after: str


class RevisionsOut(BaseModel):
    revisions: list[RevisionOut]
    changes: list[ChangeOut]  # rascunho atual × última revisão publicada


class MuralPerson(BaseModel):
    name: str
    cells: dict[str, str]  # data ISO -> rótulo (código do turno, "FG" folga, "" sem definição)


class MuralSector(BaseModel):
    id: UUID
    name: str
    people: list[MuralPerson]


class MuralShift(BaseModel):
    code: str
    start_minute: int
    end_minute: int
    break_minutes: int


class MuralOut(BaseModel):
    store_name: str
    starts_on: date
    ends_on: date
    draft: bool
    revision: int | None
    published_at: datetime | None
    days: list[GridDay]
    sectors: list[MuralSector]
    legend: list[MuralShift]


class MyDay(BaseModel):
    day: date
    weekday: int
    kind: str
    shift_code: str | None
    start_minute: int | None
    end_minute: int | None
    break_minutes: int | None
    sector_name: str | None
    revision: int


class MyScheduleOut(BaseModel):
    linked: bool
    full_name: str | None = None
    store_name: str | None = None
    today: date | None = None
    days: list[MyDay] = []


class LinkableUser(BaseModel):
    """Login que pode ser ligado a uma pessoa da equipe (quem é restrito a uma loja vê só os dessa loja)."""

    id: UUID
    full_name: str
    email: str | None
    username: str | None = None
    role: str
    linked_employee: str | None


class EmployeeUserLink(BaseModel):
    user_id: UUID | None


class EmployeeAccessCreate(BaseModel):
    """Cria o acesso de funcionário pela ficha: entra com a matrícula (código na folha) e a senha."""

    username: Annotated[str, Field(min_length=1, max_length=10, pattern=r"^[0-9A-Za-z]+$")]
    password: Annotated[str, Field(min_length=12, max_length=256)]


class EmployeeAccessUpdate(BaseModel):
    """Nova senha (quando a pessoa esquece) ou bloquear/liberar o acesso."""

    password: Annotated[str, Field(min_length=12, max_length=256)] | None = None
    is_active: bool | None = None


# ---------- etapa 6.4: assiduidade ----------

PunchKind = Literal["entrada", "saida_intervalo", "volta_intervalo", "saida"]
OccurrenceKind = Literal[
    "atraso",
    "saida_antecipada",
    "falta_em_analise",
    "falta_justificada",
    "falta_injustificada",
    "correcao_ponto",
    "sem_ocorrencia",
]


class PunchIn(BaseModel):
    kind: PunchKind
    client_request_id: RequestId
    # Coordenadas só para calcular a distância até a loja; não são guardadas.
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class PunchOut(BaseModel):
    id: UUID
    kind: str
    at: datetime
    journey_day: date
    # Minutos desde 00:00 da data da jornada, no fuso da loja (passa de 1439 depois da meia-noite).
    minute: int
    location_status: str
    distance_m: int | None


class ExpectedShift(BaseModel):
    shift_code: str | None
    sector_name: str | None
    start_minute: int
    end_minute: int
    break_minutes: int


class MyPunchDay(BaseModel):
    linked: bool
    full_name: str | None = None
    store_name: str | None = None
    store_has_location: bool = False
    clock_radius_m: int | None = None
    today: date | None = None
    now_minute: int | None = None
    journey_day: date | None = None
    expected: ExpectedShift | None = None
    day_off: bool = False
    punches: list[PunchOut] = []
    allowed: list[str] = []


class DayPerson(BaseModel):
    employee_id: UUID
    full_name: str
    sector_id: UUID | None
    sector_name: str | None
    shift_code: str | None
    start_minute: int | None
    end_minute: int | None
    status: str  # aguardando | entrada_pendente | trabalhando | em_intervalo | saiu | falta | sem_turno
    status_text: str
    late_minutes: int = 0
    early_minutes: int = 0
    punches: list[PunchOut] = []
    occurrences: list["OccurrenceOut"] = []
    needs_decision: list[str] = []


class DayGap(BaseModel):
    sector_id: UUID
    sector_name: str
    start_minute: int
    end_minute: int
    required: int
    present: int
    when: str  # passado | agora | depois


class SubstitutionOut(BaseModel):
    id: UUID
    day: date
    sector_id: UUID
    sector_name: str
    start_minute: int
    end_minute: int
    substitute_id: UUID
    substitute_name: str
    absent_employee_id: UUID | None
    kind: str
    extra_minutes: int
    note: str | None
    created_at: datetime


class DayOut(BaseModel):
    store_id: UUID
    store_name: str
    day: date
    today: date
    now_minute: int | None  # None quando o dia não é hoje
    published: bool
    schedule_id: UUID | None = None
    revision: int | None = None
    tolerance_minutes: int
    people: list[DayPerson] = []
    gaps: list[DayGap] = []
    substitutions: list[SubstitutionOut] = []


class OccurrenceIn(BaseModel):
    employee_id: UUID
    day: date
    kind: OccurrenceKind
    minutes: int | None = Field(default=None, ge=1, le=1440)
    corrected_kind: PunchKind | None = None
    corrected_minute: int | None = Field(default=None, ge=0, le=2879)
    note: str | None = Field(default=None, max_length=500)
    supersedes_id: UUID | None = None
    client_request_id: RequestId

    @field_validator("note")
    @classmethod
    def _nota(cls, v: str | None) -> str | None:
        return (v.strip() or None) if v is not None else None


AdjustmentKind = Literal["corrigir_marcacao", "justificar_falta"]


class AdjustmentIn(BaseModel):
    """Pedido da própria pessoa. Corrigir marcação exige qual marcação e o horário (minutos do dia; depois da
    meia-noite, de 1440 em diante); justificar falta só o motivo."""

    day: date
    kind: AdjustmentKind
    punch_kind: PunchKind | None = None
    minute: int | None = Field(default=None, ge=0, le=2879)
    reason: str = Field(min_length=5, max_length=500)
    client_request_id: RequestId

    @field_validator("reason")
    @classmethod
    def _motivo(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 5:
            raise ValueError("Escreva o motivo com pelo menos 5 letras.")
        return v


class AdjustmentDecisionIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=300)

    @field_validator("note")
    @classmethod
    def _nota(cls, v: str | None) -> str | None:
        return (" ".join(v.split()) or None) if v is not None else None


class AdjustmentOut(BaseModel):
    id: UUID
    employee_id: UUID
    full_name: str
    store_id: UUID
    day: date
    kind: str
    label: str
    punch_kind: str | None
    minute: int | None
    reason: str
    status: str
    created_at: datetime
    decided_at: datetime | None
    decision_note: str | None
    can_decide: bool
    can_cancel: bool


class OccurrenceOut(BaseModel):
    id: UUID
    employee_id: UUID
    day: date
    kind: str
    label: str
    minutes: int | None
    corrected_kind: str | None
    corrected_minute: int | None
    note: str | None
    decided_at: datetime
    superseded: bool
    supersedes_id: UUID | None


class PendingItem(BaseModel):
    employee_id: UUID
    full_name: str
    day: date
    reason: str  # sem_entrada | atraso | saida_antecipada
    text: str
    minutes: int | None = None


class OccurrencesOut(BaseModel):
    pending: list[PendingItem]
    decisions: list[OccurrenceOut]
    names: dict[str, str]


class CoverageCandidate(BaseModel):
    employee_id: UUID
    full_name: str
    kind: str  # remanejar | chamar_de_folga
    ok: bool
    text: str
    extra_minutes: int = 0
    from_sector_id: UUID | None = None
    from_sector_name: str | None = None


class CandidatesOut(BaseModel):
    day: date
    sector_id: UUID
    sector_name: str
    start_minute: int
    end_minute: int
    candidates: list[CoverageCandidate]
    note: str


class SubstitutionIn(BaseModel):
    day: date
    sector_id: UUID
    start_minute: int = Field(ge=0, le=1439)
    end_minute: int = Field(ge=1, le=1440)
    substitute_id: UUID
    absent_employee_id: UUID | None = None
    accepted: bool
    note: str | None = Field(default=None, max_length=300)
    client_request_id: RequestId

    @field_validator("note")
    @classmethod
    def _nota(cls, v: str | None) -> str | None:
        return (v.strip() or None) if v is not None else None


DayPerson.model_rebuild()


# ---------- etapa 6.5: apuração, espelho, fechamento do mês e indicadores
Month = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


class TimesheetTotals(BaseModel):
    planned_minutes: int = 0
    worked_minutes: int = 0
    extra_minutes: int = 0
    special_minutes: int = 0
    night_minutes: int = 0
    night_reduced_minutes: int = 0
    short_minutes: int = 0
    balance_minutes: int = 0
    days_worked: int = 0
    faltas_injustificadas: int = 0
    faltas_justificadas: int = 0
    faltas_em_analise: int = 0
    atrasos: int = 0
    pending: int = 0


class TimesheetDay(BaseModel):
    day: date
    holiday: str | None
    planned: str
    planned_minutes: int
    punches: list[str]
    status: str
    status_text: str
    worked_minutes: int | None
    diff_minutes: int | None
    extra_minutes: int
    special_minutes: int
    special_reason: str | None
    night_minutes: int
    night_reduced_minutes: int
    short_minutes: int
    decisions: list[str]
    alerts: list[str]


class TimesheetOut(BaseModel):
    store_id: UUID
    store_name: str
    employee_id: UUID
    full_name: str
    month: str
    closed: bool
    tolerance_minutes: int
    days: list[TimesheetDay]
    totals: TimesheetTotals
    notes: list[str]


class MonthPerson(BaseModel):
    employee_id: UUID
    full_name: str
    totals: TimesheetTotals


class ClosingOut(BaseModel):
    id: UUID
    month: str
    version: int
    state: str
    people: int
    content_hash: str
    closed_at: datetime
    reopened_at: datetime | None
    reopen_reason: str | None


class MonthOut(BaseModel):
    store_id: UUID
    store_name: str
    month: str
    ended: bool
    can_close: bool
    blockers: list[str]
    warnings: list[str]
    people: list[MonthPerson]
    totals: TimesheetTotals
    closing: ClosingOut | None
    history: list[ClosingOut]


class ClosingIn(BaseModel):
    month: Month
    client_request_id: RequestId


class ReopenIn(BaseModel):
    reason: str = Field(min_length=5, max_length=300)
    client_request_id: RequestId

    @field_validator("reason")
    @classmethod
    def _motivo(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 5:
            raise ValueError("Informe o motivo da reabertura.")
        return v


class Indicator(BaseModel):
    value: float | None
    numerator: int
    denominator: int
    formula: str


class SectorIndicators(BaseModel):
    sector_id: UUID
    sector_name: str
    coverage_planned: Indicator
    coverage_actual: Indicator
    uncovered_minutes: int


class IndicatorsOut(BaseModel):
    store_id: UUID
    store_name: str
    start: date
    end: date
    closed_days: int
    coverage_planned: Indicator
    coverage_actual: Indicator
    punctuality: Indicator
    uncovered_minutes: int
    pending: int
    substitutions: int
    totals: TimesheetTotals
    sectors: list[SectorIndicators]
    notes: list[str]


# ---------- férias e afastamentos ----------

LeaveKind = Literal["ferias", "ferias_adiantadas", "atestado", "licenca", "outro"]


class LeaveCreate(BaseModel):
    client_request_id: RequestId
    kind: LeaveKind
    starts_on: date
    ends_on: date
    advance_days_deducted: Annotated[int, Field(ge=0, le=60)] = 0
    note: Annotated[str, Field(max_length=300)] | None = None


class LeaveCancel(BaseModel):
    reason: Annotated[str, Field(min_length=3, max_length=300)]


class LeaveOut(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    employee_id: UUID
    kind: str
    starts_on: date
    ends_on: date
    days: int
    advance_days_deducted: int
    note: str | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    created_at: datetime


class LeavesOut(BaseModel):
    leaves: list[LeaveOut]
    advance_days_taken: int
    advance_days_deducted: int
    advance_days_pending: int
    warnings: list[str] = []


class StoreLeaveOut(BaseModel):
    employee_id: UUID
    kind: str
    starts_on: date
    ends_on: date
