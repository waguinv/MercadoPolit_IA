"""Esquemas do assistente de IA e da automação com o n8n (etapa 6.4b)."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class Link(BaseModel):
    texto: str
    destino: str


class AssistantStatus(BaseModel):
    available: bool
    reason: str | None = None
    link: Link | None = None
    installed: bool
    enabled: bool
    monthly_limit_usd: Decimal
    spent_month_usd: Decimal
    model: str
    can_configure: bool
    # De onde vem a chave: "tela" (colada pelo admin, cifrada no banco),
    # "servidor" (arquivo de segredos) ou None.
    key_source: str | None = None
    key_hint: str | None = None
    key_set_at: datetime | None = None


class AssistantSettingsIn(BaseModel):
    enabled: bool
    monthly_limit_usd: Decimal = Field(ge=0, le=1000, max_digits=6, decimal_places=2)


class AssistantKeyIn(BaseModel):
    api_key: str = Field(min_length=20, max_length=300)


class AssistantAnswer(BaseModel):
    text: str
    notice: str
    used_ai: bool
    cut: bool = False
    cost_usd: Decimal | None = None


# ---------- automação (n8n) ----------


class AutomationOut(BaseModel):
    key: str
    title: str
    description: str
    enabled: bool
    feed: str  # endereço que o n8n lê


class AutomationIn(BaseModel):
    enabled: bool


class ServiceKeyOut(BaseModel):
    id: UUID
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class ServiceKeyIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)


class ServiceKeyCreated(ServiceKeyOut):
    key: str  # aparece só nesta resposta


class AutomationsOut(BaseModel):
    automations: list[AutomationOut]
    keys: list[ServiceKeyOut]
    header: str  # nome do cabeçalho em que o n8n envia a chave


class EventOut(BaseModel):
    seq: int
    kind: str
    store_id: UUID | None
    created_at: datetime
    data: dict[str, Any]


class EventsOut(BaseModel):
    events: list[EventOut]
    next_after: int


class PendingEntry(BaseModel):
    store_id: UUID
    store_name: str
    full_name: str
    sector_name: str | None
    shift: str
    late_minutes: int


class PendingEntriesOut(BaseModel):
    checked_at: datetime
    entries: list[PendingEntry]


class StoreWeek(BaseModel):
    store_id: UUID
    store_name: str
    data: dict[str, Any]


class WeeklySummaryOut(BaseModel):
    start: str
    end: str
    stores: list[StoreWeek]
