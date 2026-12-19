from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.user import Role


class LoginRequest(BaseModel):
    # E-mail ou matrícula (funcionário sem e-mail). O nome do campo continua "email" para não quebrar o app.
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    organization_id: UUID
    store_id: UUID | None
    email: EmailStr | None
    username: str | None = None
    full_name: str
    role: Role
    is_active: bool


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=256)
    role: Role
    store_id: UUID | None = None


class UserUpdate(BaseModel):
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=12, max_length=256)
    role: Role | None = None
    # Só muda se vier no pedido: null = todas as lojas.
    store_id: UUID | None = None


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


# Os fusos em vigor no Brasil. Lista fechada: um nome errado quebraria a regra de validade.
StoreTimezone = Literal["America/Noronha", "America/Sao_Paulo", "America/Manaus", "America/Rio_Branco"]


class StoreCreate(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    timezone: StoreTimezone = "America/Sao_Paulo"


def cnpj_valido(digitos: str) -> bool:
    """Confere os dois dígitos verificadores do CNPJ (só números)."""
    if len(digitos) != 14 or not digitos.isdigit() or len(set(digitos)) == 1:
        return False
    def dv(base: str) -> str:
        pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2][-len(base):]
        resto = sum(int(a) * b for a, b in zip(base, pesos, strict=True)) % 11
        return "0" if resto < 2 else str(11 - resto)
    return dv(digitos[:12]) == digitos[12] and dv(digitos[:13]) == digitos[13]


class StoreUpdate(BaseModel):
    """Campos opcionais: só muda o que vier. Texto vazio apaga o campo (exceto nome, fuso e raio)."""
    name: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    timezone: StoreTimezone | None = None
    cnpj: str | None = None
    street: Annotated[str, Field(max_length=200)] | None = None
    district: Annotated[str, Field(max_length=100)] | None = None
    city: Annotated[str, Field(max_length=100)] | None = None
    state: str | None = None
    postal_code: str | None = None
    latitude: Annotated[Decimal, Field(ge=-34, le=6, max_digits=9, decimal_places=6)] | None = None
    longitude: Annotated[Decimal, Field(ge=-74, le=-28, max_digits=9, decimal_places=6)] | None = None
    clock_radius_m: Annotated[int, Field(ge=30, le=2000)] | None = None

    @field_validator("name")
    @classmethod
    def _nome(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not v:
            raise ValueError("Informe o nome da loja.")
        return v

    @field_validator("cnpj")
    @classmethod
    def _cnpj(cls, v: str | None) -> str | None:
        if v is None:
            return None
        d = "".join(c for c in v if c.isdigit())
        if v.strip() and not cnpj_valido(d):
            raise ValueError("CNPJ inválido.")
        return d

    @field_validator("state")
    @classmethod
    def _uf(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip().upper()
        if v and (len(v) != 2 or not v.isalpha()):
            raise ValueError("UF inválida.")
        return v

    @field_validator("postal_code")
    @classmethod
    def _cep(cls, v: str | None) -> str | None:
        if v is None:
            return None
        d = "".join(c for c in v if c.isdigit())
        if v.strip() and len(d) != 8:
            raise ValueError("CEP inválido.")
        return d

    @field_validator("latitude", "longitude", mode="before")
    @classmethod
    def _coordenada(cls, v: object) -> object:
        # Coordenada colada do mapa vem com 15 casas; 6 casas já dão precisão de ~10 cm.
        if v is None or isinstance(v, bool):
            return v
        try:
            return round(Decimal(str(v).strip().replace(",", ".")), 6)
        except (ArithmeticError, ValueError):
            return v

    @field_validator("street", "district", "city")
    @classmethod
    def _txt(cls, v: str | None) -> str | None:
        return None if v is None else v.strip()


class StoreErpData(BaseModel):
    """Dados da empresa no ERP para preencher o cadastro da loja. Nada é gravado: o admin confere e salva."""

    trade_name: str | None = None
    legal_name: str | None = None
    cnpj: str | None = None
    street: str | None = None
    district: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    phone: str | None = None


class StoreOut(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    organization_id: UUID
    code: str
    name: str
    timezone: str
    is_active: bool
    cnpj: str | None = None
    street: str | None = None
    district: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    clock_radius_m: int = 150
