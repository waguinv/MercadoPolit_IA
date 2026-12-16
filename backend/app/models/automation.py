"""Automação (n8n) e assistente de IA (etapa 6.4b).

A IA só explica e resume: não decide nem publica. O n8n só fala com a API, com chave de serviço por
organização, e só lê. Tudo nasce desligado: cada automação e o assistente são ligados pelo admin.
Nenhum texto enviado à IA nem resposta dela é guardado; só a contagem de tokens e o custo estimado."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, utcnow


class AiSetting(IdMixin, Base):
    """Assistente de IA da organização: ligado ou não e limite de gasto por mês (em dólares)."""

    __tablename__ = "ai_settings"
    __table_args__ = (UniqueConstraint("organization_id", name="uq_ai_setting_org"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    monthly_limit_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))
    # Chave da API colada pelo admin na tela: só cifrada (Fernet). Nunca volta para a tela;
    # dela só se mostram os 4 últimos caracteres.
    api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    api_key_hint: Mapped[str | None] = mapped_column(String(8), nullable=True)
    api_key_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AiUsage(IdMixin, Base):
    """Uma chamada ao assistente: quem, para quê, tokens e custo estimado. Sem o texto."""

    __tablename__ = "ai_usage"

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    feature: Mapped[str] = mapped_column(String(30))  # explicar_escala | resumo_semana
    model: Mapped[str] = mapped_column(String(60))
    outcome: Mapped[str] = mapped_column(String(20))  # ok | recusa | corte
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=Decimal("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ServiceKey(IdMixin, Base):
    """Chave de serviço do n8n. Só o resumo SHA-256 fica no banco; a chave aparece uma vez, ao criar."""

    __tablename__ = "service_keys"
    __table_args__ = (UniqueConstraint("key_hash", name="uq_service_key_hash"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    prefix: Mapped[str] = mapped_column(String(12))  # início da chave, para reconhecer na tela
    key_hash: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", name="fk_service_keys_revoked_by"), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AutomationSetting(IdMixin, Base):
    """Cada automação nasce desligada; só o admin liga."""

    __tablename__ = "automation_settings"
    __table_args__ = (UniqueConstraint("organization_id", "key", name="uq_automation_setting"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    key: Mapped[str] = mapped_column(String(40))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AutomationEvent(Base):
    """Fila de avisos lida pelo n8n em ordem (`seq`). Só nasce com a automação ligada.

    O conteúdo tem só o necessário para o aviso (loja, período, situação): sem dados pessoais."""

    __tablename__ = "automation_events"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    store_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("stores.id"), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
