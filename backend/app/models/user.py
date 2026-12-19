import enum
import uuid

from sqlalchemy import Boolean, Enum, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class Role(enum.StrEnum):
    ADMIN = "admin"
    MANAGER = "manager"
    OPERATOR = "operator"
    AUDITOR = "auditor"
    # Escritório contábil: só o módulo Contabilidade (painel, entregas, arquivos e pendências).
    ACCOUNTANT = "accountant"
    # Departamento Pessoal: Escalas e Ponto (equipe, regras, ponto, fechamento) e Contabilidade; sem estoque.
    HR = "hr"
    # Funcionário: só a própria escala, o próprio ponto e o próprio espelho.
    EMPLOYEE = "employee"


# Quem usa as telas de estoque (contagem, recebimento, consumo, perdas, devoluções, ERP).
PERFIS_ESTOQUE = (Role.ADMIN, Role.MANAGER, Role.OPERATOR, Role.AUDITOR)


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), index=True
    )
    # Quando preenchido, o usuário só enxerga/opera nessa loja.
    store_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("stores.id"), nullable=True)
    # Quem tem e-mail entra com ele. Funcionário sem e-mail entra com a matrícula (username),
    # criada pela ficha da pessoa.
    email: Mapped[str | None] = mapped_column(String(320), unique=True, index=True, nullable=True)
    username: Mapped[str | None] = mapped_column(String(60), unique=True, index=True, nullable=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False, length=20, validate_strings=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
