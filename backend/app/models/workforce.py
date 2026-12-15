"""Módulo Escalas e Ponto: tabelas próprias (prefixo wf_), sem depender de estoque, recebimento ou ERP.

Durações sempre em minutos inteiros. Horários do dia em minutos desde 00:00 da data local da loja.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class WfSector(IdMixin, TimestampMixin, Base):
    """Setor ou posto da loja (Caixa, Padaria, Reposição...). Base da cobertura e das habilitações."""

    __tablename__ = "wf_sectors"
    __table_args__ = (UniqueConstraint("store_id", "name", name="uq_wf_sector_store_name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class WfEmployee(IdMixin, TimestampMixin, Base):
    """Pessoa da equipe. Dados pessoais mínimos: nome, função e código na folha (sem CPF nem contato)."""

    __tablename__ = "wf_employees"
    __table_args__ = (UniqueConstraint("organization_id", "client_request_id", name="uq_wf_employee_idem"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    job_title: Mapped[str] = mapped_column(String(100))
    sector_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_sectors.id"), index=True)
    payroll_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    client_request_id: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))


class WfEmployeeSkill(IdMixin, Base):
    """Habilitação: setores que a pessoa pode cobrir além da lotação."""

    __tablename__ = "wf_employee_skills"
    __table_args__ = (UniqueConstraint("employee_id", "sector_id", name="uq_wf_skill"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_employees.id"), index=True)
    sector_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_sectors.id"), index=True)


class WfContract(IdMixin, TimestampMixin, Base):
    """Vínculo com vigência: regime, carga semanal e intervalo. Mudança de regime = novo vínculo."""

    __tablename__ = "wf_contracts"

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_employees.id"), index=True)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)  # inclusive; None = em vigor
    regime: Mapped[str] = mapped_column(String(10))  # "5x2" | "6x1"
    weekly_minutes: Mapped[int] = mapped_column(Integer)
    daily_break_minutes: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))


class WfShiftTemplate(IdMixin, TimestampMixin, Base):
    """Turno modelo. end_minute <= start_minute significa que termina no dia seguinte."""

    __tablename__ = "wf_shift_templates"
    __table_args__ = (UniqueConstraint("store_id", "code", name="uq_wf_shift_store_code"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    code: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(100))
    start_minute: Mapped[int] = mapped_column(Integer)
    end_minute: Mapped[int] = mapped_column(Integer)
    break_minutes: Mapped[int] = mapped_column(Integer)
    break_start_minute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class WfHoliday(IdMixin, TimestampMixin, Base):
    __tablename__ = "wf_holidays"
    __table_args__ = (UniqueConstraint("store_id", "day", name="uq_wf_holiday_store_day"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(100))
    scope: Mapped[str] = mapped_column(String(20))  # nacional | estadual | municipal | outro


class WfRule(IdMixin, TimestampMixin, Base):
    """Valor de regra com origem, vigência e severidade. Nunca editado: troca de valor = nova linha.

    store_id nulo = vale para toda a organização. Sem linha válida, vale o padrão da CLT do catálogo.
    """

    __tablename__ = "wf_rules"

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("stores.id"), index=True, nullable=True
    )
    key: Mapped[str] = mapped_column(String(50), index=True)
    value: Mapped[Any] = mapped_column(JSON)
    origin: Mapped[str] = mapped_column(String(20))  # clt | lei | cct | acordo | empresa
    reference: Mapped[str] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(20))  # obrigatoria | alerta
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    validated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
