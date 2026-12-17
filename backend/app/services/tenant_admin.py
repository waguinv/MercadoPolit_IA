"""Criação de lojas e usuários sempre dentro da organização do ator."""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.organization import Store
from app.models.user import User
from app.schemas.auth import StoreCreate, StoreUpdate, UserCreate, UserUpdate
from app.services import audit, refresh_tokens


class ConflictError(Exception):
    pass


class NotFoundError(Exception):
    pass


def get_store(db: Session, organization_id: UUID, store_id: UUID) -> Store:
    store = db.scalar(
        select(Store).where(Store.id == store_id, Store.organization_id == organization_id)
    )
    if store is None:
        raise NotFoundError("Loja não encontrada.")
    return store


def create_store(db: Session, actor: User, data: StoreCreate) -> Store:
    store = Store(organization_id=actor.organization_id, code=data.code.strip(), name=data.name.strip(),
                  timezone=data.timezone)
    db.add(store)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Já existe loja com esse código.") from exc
    audit.record(db, action="store.created", organization_id=actor.organization_id,
                 actor_user_id=actor.id, entity_type="store", entity_id=store.id,
                 details={"code": store.code})
    db.commit()
    return store


def update_store(db: Session, actor: User, store_id: UUID, data: StoreUpdate) -> Store:
    store = get_store(db, actor.organization_id, store_id)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items()
               if not (v is None and k in ("name", "timezone", "clock_radius_m"))}
    # Texto vazio apaga o campo; coordenadas só mudam juntas.
    changes = {k: (None if v == "" else v) for k, v in changes.items()}
    if ("latitude" in changes) != ("longitude" in changes):
        raise ConflictError("Informe latitude e longitude juntas.")
    details = {}
    for k, v in changes.items():
        before = getattr(store, k)
        setattr(store, k, v)
        # Sem dados do endereço no registro: só o nome dos campos e o fuso (como antes).
        details[k] = {"before": before, "after": v} if k == "timezone" else "alterado"
    audit.record(db, action="store.updated", organization_id=actor.organization_id,
                 actor_user_id=actor.id, entity_type="store", entity_id=store.id, details=details)
    db.commit()
    return store


def create_user(db: Session, actor: User, data: UserCreate) -> User:
    if data.store_id is not None:
        get_store(db, actor.organization_id, data.store_id)  # 404 se for de outro tenant
    user = User(
        organization_id=actor.organization_id,
        store_id=data.store_id,
        email=data.email.lower(),
        full_name=data.full_name.strip(),
        password_hash=hash_password(data.password),
        role=data.role,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("E-mail já cadastrado.") from exc
    audit.record(db, action="user.created", organization_id=actor.organization_id,
                 actor_user_id=actor.id, entity_type="user", entity_id=user.id,
                 details={"role": user.role.value, "store_id": str(data.store_id) if data.store_id else None})
    db.commit()
    return user


def update_user(db: Session, actor: User, user_id: UUID, data: UserUpdate) -> User:
    user = db.scalar(select(User).where(User.id == user_id, User.organization_id == actor.organization_id))
    if user is None:
        raise NotFoundError("Usuário não encontrado.")
    if data.is_active is False and user.id == actor.id:
        raise ConflictError("Você não pode desativar o próprio usuário.")
    fields = []
    details: dict = {}
    muda_loja = "store_id" in data.model_fields_set and data.store_id != user.store_id
    muda_papel = data.role is not None and data.role != user.role
    if (muda_loja or muda_papel) and user.id == actor.id:
        raise ConflictError("Você não pode mudar o próprio papel nem a própria loja.")
    if muda_papel:
        details["role"] = {"before": user.role.value, "after": data.role.value}
        user.role = data.role
        fields.append("role")
    if muda_loja:
        if data.store_id is not None:
            get_store(db, actor.organization_id, data.store_id)  # 404 se for de outro tenant
        user.store_id = data.store_id
        fields.append("store_id")
    if data.is_active is not None and data.is_active != user.is_active:
        user.is_active = data.is_active
        fields.append("is_active")
    if data.password is not None:
        user.password_hash = hash_password(data.password)
        fields.append("password_reset")
    # Senha redefinida ou usuário desativado: nenhum aparelho continua conectado.
    if "password_reset" in fields or not user.is_active:
        refresh_tokens.revoke_user(db, user.id)
    audit.record(db, action="user.updated", organization_id=actor.organization_id,
                 actor_user_id=actor.id, entity_type="user", entity_id=user.id,
                 details={"fields": fields, "is_active": user.is_active, **details})
    db.commit()
    return user
