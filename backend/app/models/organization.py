import uuid
from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Integer, Numeric, String, UniqueConstraint, Uuid, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

DEFAULT_STORE_TIMEZONE = "America/Sao_Paulo"


class Organization(IdMixin, TimestampMixin, Base):
    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # De qual sistema veio o catálogo. Impede misturar dados simulados e reais, ou de dois sistemas.
    catalog_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Segregação no consumo interno: quem registrou ou consumiu não pode aprovar.
    consumption_segregation: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())


class Store(IdMixin, TimestampMixin, Base):
    __tablename__ = "stores"
    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_store_org_code"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), index=True
    )
    code: Mapped[str] = mapped_column(String(50))
    # O dia de uma operação (validade no recebimento, por exemplo) é o dia na loja, não em UTC.
    timezone: Mapped[str] = mapped_column(
        String(64), default=DEFAULT_STORE_TIMEZONE, server_default=DEFAULT_STORE_TIMEZONE
    )
    name: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Cadastro da unidade (Escalas e Ponto, Contabilidade). Coordenadas vêm do endereço; o admin confere.
    cnpj: Mapped[str | None] = mapped_column(String(14), nullable=True)
    street: Mapped[str | None] = mapped_column(String(200), nullable=True)
    district: Mapped[str | None] = mapped_column(String(100), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state: Mapped[str | None] = mapped_column(String(2), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    clock_radius_m: Mapped[int] = mapped_column(Integer, default=150, server_default="150")
