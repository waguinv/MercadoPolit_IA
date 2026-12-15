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
    _s = field_validator("full_name", "job_title")(_strip)


class Terminate(BaseModel):
    ends_on: date


class SkillOut(BaseModel):
    id: UUID
    name: str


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
    _s = field_validator("name")(_strip)


class HolidayOut(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    store_id: UUID
    day: date
    name: str
    scope: str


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
    kind: Literal["turno", "folga", "vazio"]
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


# ---------- etapa 6.3: geração, publicação, mural e minha escala ----------


class VersionIn(BaseModel):
    version: int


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


class EmployeeUserLink(BaseModel):
    user_id: UUID | None
