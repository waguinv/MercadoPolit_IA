"""Dependências: usuário autenticado e tenant derivados no servidor, nunca do cliente."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.organization import Organization
from app.models.user import PERFIS_ESTOQUE, Role, User

_bearer = HTTPBearer(auto_error=False)
DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DbSession,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Não autenticado.", headers={"WWW-Authenticate": "Bearer"}
    )
    if creds is None:
        raise unauthorized
    user_id = decode_access_token(creds.credentials)
    if user_id is None:
        raise unauthorized
    user = db.get(User, user_id)
    org = db.get(Organization, user.organization_id) if user else None
    if user is None or not user.is_active or org is None or not org.is_active:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: Role) -> Callable[[User], User]:
    def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Permissão insuficiente.")
        return user

    return checker


def only_store_ops(user: CurrentUser) -> User:
    """Telas de estoque: só os perfis listados (negar por padrão); DP, Funcionário e Contabilidade: 403."""
    if user.role not in PERFIS_ESTOQUE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Permissão insuficiente.")
    return user


def block_employee(user: CurrentUser) -> User:
    """Funcionário só usa as rotas da própria pessoa (`/workforce/me/...`) e o login."""
    if user.role in (Role.EMPLOYEE, Role.ACCOUNTANT):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Permissão insuficiente.")
    return user


def block_accountant(user: CurrentUser) -> User:
    """O escritório contábil só usa o módulo Contabilidade: telas operacionais respondem 403."""
    if user.role == Role.ACCOUNTANT:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Permissão insuficiente.")
    return user
