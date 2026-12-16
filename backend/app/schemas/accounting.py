"""Esquemas do módulo Contabilidade (etapa 7.1)."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

RequestId = Annotated[str, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$")]
Month = Annotated[str, Field(pattern=r"^20[2-9][0-9]-(0[1-9]|1[0-2])$")]
Area = Literal["folha", "fiscal", "contabil"]
DeliveryState = Literal["em_preparacao", "em_conferencia", "pronta", "baixada", "confirmada"]


def _texto(v: str, minimo: int) -> str:
    v = " ".join(v.split())
    if len(v) < minimo:
        raise ValueError(f"Escreva pelo menos {minimo} caracteres.")
    return v


class PeriodIn(BaseModel):
    month: Month
    client_request_id: RequestId


class RequestIn(BaseModel):
    client_request_id: RequestId


class ReasonIn(BaseModel):
    reason: str = Field(min_length=5, max_length=300)
    client_request_id: RequestId

    @field_validator("reason")
    @classmethod
    def _motivo(cls, v: str) -> str:
        return _texto(v, 5)


class TransitionIn(BaseModel):
    to: Literal["pronta", "baixada", "confirmada", "em_conferencia"]
    reason: str | None = Field(default=None, max_length=300)
    client_request_id: RequestId

    @field_validator("reason")
    @classmethod
    def _motivo(cls, v: str | None) -> str | None:
        return None if v is None or not v.strip() else _texto(v, 5)


class IssueIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    text: str = Field(min_length=3, max_length=1000)
    client_request_id: RequestId

    @field_validator("title", "text")
    @classmethod
    def _limpa(cls, v: str) -> str:
        return _texto(v, 3)


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    client_request_id: RequestId

    @field_validator("text")
    @classmethod
    def _limpa(cls, v: str) -> str:
        return _texto(v, 1)


class MappingIn(BaseModel):
    kind: Literal["empresa", "empregado", "rubrica"]
    key: str = Field(min_length=1, max_length=64)
    code: str = Field(default="", max_length=20, pattern=r"^[A-Za-z0-9./-]*$")
    unit: Literal["horas_hhmm", "horas_decimal", "dias"] | None = None


class SettingIn(BaseModel):
    due_day: int = Field(ge=1, le=28)
    due_next_month: bool


# ---------- saídas


class Who(BaseModel):
    id: UUID
    name: str


class Link(BaseModel):
    """Caminho até onde se resolve (a tela traduz para o botão)."""

    texto: str
    destino: str  # ponto_fechamento | ponto_ocorrencias | entrega | config_contabilidade | equipe


class Blocker(BaseModel):
    message: str
    link: Link | None = None


class DownloadOut(BaseModel):
    user: Who
    at: datetime


class FileOut(BaseModel):
    id: UUID
    kind: str
    kind_label: str
    version: int
    filename: str
    content_hash: str
    size_bytes: int
    source_label: str
    generated_by: Who
    generated_at: datetime
    current: bool
    downloads: list[DownloadOut]


class MessageOut(BaseModel):
    id: UUID
    author: Who
    author_role: str
    text: str
    at: datetime


class IssueOut(BaseModel):
    id: UUID
    delivery_id: UUID
    title: str
    state: str
    opened_by: Who
    opened_at: datetime
    resolved_by: Who | None
    resolved_at: datetime | None
    messages: list[MessageOut]


class EventOut(BaseModel):
    from_state: str
    to_state: str
    note: str | None
    actor: Who
    at: datetime


class DeliverySummary(BaseModel):
    id: UUID
    area: str
    month: str
    store_id: UUID
    store_name: str
    state: str
    due_date: date | None
    days_left: int | None
    open_issues: int
    blockers: int
    latest_file: FileOut | None


class Actions(BaseModel):
    """O que a pessoa logada pode fazer agora (a tela só mostra o botão que funciona)."""

    generate: bool
    ready: bool
    downloaded: bool
    confirm: bool
    reopen: bool
    open_issue: bool


class DeliveryOut(DeliverySummary):
    period_state: str
    blockers_list: list[Blocker]
    warnings: list[Blocker]
    files: list[FileOut]
    issues: list[IssueOut]
    events: list[EventOut]
    actions: Actions


class PeriodOut(BaseModel):
    id: UUID
    month: str
    state: str
    situation: str
    closed_at: datetime | None
    reopened_at: datetime | None
    reopen_reason: str | None
    deliveries: list[DeliverySummary]
    can_close: bool
    close_blockers: list[str]


class PeriodBrief(BaseModel):
    month: str
    state: str
    situation: str


class AreaCard(BaseModel):
    area: str
    label: str
    available: bool
    due_date: date | None
    days_left: int | None
    counts: dict[str, int]
    missing: list[str]


class IssueBrief(BaseModel):
    id: UUID
    delivery_id: UUID
    store_name: str
    title: str
    opened_at: datetime


class BlockerBrief(BaseModel):
    delivery_id: UUID
    store_name: str
    message: str
    link: Link | None


class HistoryItem(BaseModel):
    delivery_id: UUID
    store_name: str
    month: str
    file: FileOut


class DashboardOut(BaseModel):
    month: str
    today: date
    period: PeriodBrief | None
    can_open: bool
    cards: list[AreaCard]
    issues: list[IssueBrief]
    blockers: list[BlockerBrief]
    history: list[HistoryItem]
    periods: list[PeriodBrief]


class StoreCode(BaseModel):
    store_id: UUID
    store_name: str
    cnpj: str | None
    code: str | None


class EmployeeCode(BaseModel):
    employee_id: UUID
    full_name: str
    store_name: str
    payroll_code: str | None
    code: str | None


class EventCode(BaseModel):
    key: str
    label: str
    code: str | None
    unit: str | None


class AccountantOut(BaseModel):
    id: UUID
    full_name: str
    email: str
    is_active: bool
    store_name: str | None


class SettingOut(BaseModel):
    area: str
    due_day: int | None
    due_next_month: bool


class MappingsOut(BaseModel):
    destination: str
    companies: list[StoreCode]
    employees: list[EmployeeCode]
    events: list[EventCode]
    settings: list[SettingOut]
    accountants: list[AccountantOut]


# ---------- etapa 7.3: indicadores da folha no painel


class PayrollTotals(BaseModel):
    """Só quantidades (minutos, dias e pessoas): nada de nomes nem valores em dinheiro."""

    people: int = 0
    planned_minutes: int = 0
    worked_minutes: int = 0
    extra_minutes: int = 0
    special_minutes: int = 0
    night_minutes: int = 0
    night_reduced_minutes: int = 0
    balance_minutes: int = 0
    faltas_injustificadas: int = 0
    faltas_justificadas: int = 0
    faltas_em_analise: int = 0
    atrasos: int = 0
    pending_days: int = 0
    people_pending: int = 0


class PayrollMonth(BaseModel):
    month: str
    state: str  # fechado | aberto | nao_iniciado
    version: int | None = None
    totals: PayrollTotals | None = None


class PayrollStore(BaseModel):
    store_id: UUID
    store_name: str
    current: PayrollMonth
    trend: list[PayrollMonth]
    adjustments_pending: int


class PayrollIndicatorsOut(BaseModel):
    month: str
    stores: list[PayrollStore]
    total: PayrollMonth
    notes: list[str]


# ---------- arquivo do Domínio: botão pronto, esperando o layout oficial (base da etapa 7.2)


class DominioItem(BaseModel):
    label: str
    ok: bool
    message: str
    link: Link | None = None


class DominioCheck(BaseModel):
    """O que falta para gerar o arquivo de lançamentos no layout do Domínio."""

    layout_installed: bool
    can_generate: bool
    items: list[DominioItem]
