"""Módulo Contabilidade (etapa 7.1): central de entregas ao escritório contábil.

Base genérica para folha, fiscal e contábil: competências, entregas por área e loja, arquivos
versionados (nunca sobrescritos), downloads, pendências com conversa, de-para de códigos do destino
(Domínio) e prazos por área. Só quantidades: salários e valores ficam com a contabilidade.
Nada é enviado sozinho a sistemas de terceiros."""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, utcnow


class AcPeriod(IdMixin, Base):
    """Competência (mês de referência) da organização. Situação guardada: aberta, fechada ou reaberta."""

    __tablename__ = "ac_periods"
    __table_args__ = (
        UniqueConstraint("organization_id", "month", name="uq_ac_period_month"),
        UniqueConstraint("organization_id", "client_request_id", name="uq_ac_period_idem"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    month: Mapped[date] = mapped_column(Date)  # primeiro dia do mês
    state: Mapped[str] = mapped_column(String(20))  # aberta | fechada | reaberta
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    closed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", name="fk_ac_periods_closed_by"), nullable=True
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reopened_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", name="fk_ac_periods_reopened_by"), nullable=True
    )
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reopen_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    last_request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    client_request_id: Mapped[str] = mapped_column(String(64))


class AcDelivery(IdMixin, Base):
    """Entrega de uma área (folha, fiscal, contábil) de uma loja na competência.

    em_preparacao → em_conferencia → pronta → baixada → confirmada.
    Pendência aberta devolve para em_conferencia;
    o admin reabre uma entrega confirmada com motivo."""

    __tablename__ = "ac_deliveries"
    __table_args__ = (UniqueConstraint("period_id", "area", "store_id", name="uq_ac_delivery_area_store"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    period_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("ac_periods.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    area: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(20))
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    state_changed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", name="fk_ac_deliveries_changed_by"), nullable=True
    )
    state_changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AcDeliveryEvent(IdMixin, Base):
    """Linha do tempo da entrega (mudança de situação, com motivo quando houver). Nunca alterada."""

    __tablename__ = "ac_delivery_events"
    __table_args__ = (UniqueConstraint("organization_id", "client_request_id", name="uq_ac_event_idem"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    delivery_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("ac_deliveries.id"), index=True)
    from_state: Mapped[str] = mapped_column(String(20))
    to_state: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    client_request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class AcFile(IdMixin, Base):
    """Arquivo gerado para a entrega.

    Nunca sobrescrito: gerar de novo cria outra versão com assinatura (SHA-256)."""

    __tablename__ = "ac_files"
    __table_args__ = (
        UniqueConstraint("delivery_id", "kind", "version", name="uq_ac_file_version"),
        UniqueConstraint("organization_id", "client_request_id", name="uq_ac_file_idem"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    delivery_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("ac_deliveries.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(120))
    media_type: Mapped[str] = mapped_column(String(60))
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    # De onde vieram os dados (ex.: o fechamento do ponto e a versão dele).
    source_ref: Mapped[str] = mapped_column(String(100))
    source_label: Mapped[str] = mapped_column(String(200))
    generated_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    client_request_id: Mapped[str] = mapped_column(String(64))


class AcDownload(IdMixin, Base):
    """Quem baixou cada arquivo e quando."""

    __tablename__ = "ac_downloads"

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    file_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("ac_files.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AcIssue(IdMixin, Base):
    """Pendência: conversa curta sobre a entrega, aberta ou resolvida."""

    __tablename__ = "ac_issues"
    __table_args__ = (UniqueConstraint("organization_id", "client_request_id", name="uq_ac_issue_idem"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    delivery_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("ac_deliveries.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    state: Mapped[str] = mapped_column(String(20))  # aberta | resolvida
    opened_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", name="fk_ac_issues_resolved_by"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    client_request_id: Mapped[str] = mapped_column(String(64))


class AcIssueMessage(IdMixin, Base):
    __tablename__ = "ac_issue_messages"
    __table_args__ = (UniqueConstraint("organization_id", "client_request_id", name="uq_ac_message_idem"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    issue_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("ac_issues.id"), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    client_request_id: Mapped[str] = mapped_column(String(64))


class AcMapping(IdMixin, Base):
    """De-para: código no sistema da contabilidade (destino).

    Da empresa, de cada empregado e de cada rubrica."""

    __tablename__ = "ac_mappings"
    __table_args__ = (
        UniqueConstraint("organization_id", "area", "destination", "kind", "key", name="uq_ac_mapping_key"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    area: Mapped[str] = mapped_column(String(20))
    destination: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(20))  # empresa | empregado | rubrica
    key: Mapped[str] = mapped_column(String(64))  # id da loja, id da pessoa ou chave da rubrica
    code: Mapped[str] = mapped_column(String(20))
    unit: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )  # rubrica: horas_hhmm | horas_decimal | dias
    updated_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AcAreaSetting(IdMixin, Base):
    """Prazo do mês para a área (ex.: folha até o dia 2 do mês seguinte)."""

    __tablename__ = "ac_area_settings"
    __table_args__ = (UniqueConstraint("organization_id", "area", name="uq_ac_area_setting"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    area: Mapped[str] = mapped_column(String(20))
    due_day: Mapped[int] = mapped_column(Integer)
    due_next_month: Mapped[bool] = mapped_column(Boolean)
    updated_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
