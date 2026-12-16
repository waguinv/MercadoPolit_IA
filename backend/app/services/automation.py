"""Automação com o n8n (etapa 6.4b): chaves de serviço, automações liga/desliga e o que o n8n lê.

O n8n só fala com a API do MercadoPilot, com uma chave de serviço da organização, e só lê. Nada é enviado
daqui: quem manda a mensagem (e-mail, WhatsApp) é o fluxo do n8n, depois que o dono liga cada automação.
Os avisos levam só o necessário (loja, período, situação); a lista de entradas pendentes leva nome e turno,
para o gestor saber de quem é."""

import hashlib
import secrets
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.automation import AutomationEvent, AutomationSetting, ServiceKey
from app.models.organization import Store
from app.models.user import Role, User
from app.schemas import assistant as sc
from app.services import audit
from app.services import workforce_attendance as att
from app.services import workforce_timesheet as ts
from app.services.locations import NotFoundError

CABECALHO = "X-Chave-Servico"
PREFIXO = "mpk_"
FEED = "/api/v1/automation"

# chave: (título, descrição, endereço que o n8n lê)
AUTOMACOES: dict[str, tuple[str, str, str]] = {
    "escala_publicada": (
        "Escala publicada",
        "Aviso quando uma escala é publicada ou corrigida (loja, período e revisão).",
        f"{FEED}/events",
    ),
    "entrada_pendente": (
        "Entrada pendente",
        "Lista de quem ainda não marcou a entrada depois da tolerância, para avisar o gestor.",
        f"{FEED}/pending-entries",
    ),
    "resumo_semanal": (
        "Resumo da semana",
        "Números da semana anterior por loja: cobertura, pontualidade, faltas e pendências.",
        f"{FEED}/weekly-summary",
    ),
    "entrega_contabil_pronta": (
        "Entrega pronta para a contabilidade",
        "Aviso quando uma entrega da folha fica pronta para o escritório baixar.",
        f"{FEED}/events",
    ),
}


class AutomationOff(Exception):
    """A automação pedida está desligada: 409 para o n8n."""


def agora() -> datetime:
    return datetime.now(UTC)


def _hash(chave: str) -> str:
    return hashlib.sha256(chave.encode()).hexdigest()


# ---------- liga/desliga ----------


def _ligadas(db: Session, org_id: UUID) -> set[str]:
    return set(
        db.scalars(
            select(AutomationSetting.key).where(
                AutomationSetting.organization_id == org_id, AutomationSetting.enabled.is_(True)
            )
        )
    )


def ligada(db: Session, org_id: UUID, chave: str) -> bool:
    return chave in _ligadas(db, org_id)


def emit(db: Session, org_id: UUID, kind: str, store_id: UUID | None, data: dict[str, Any]) -> None:
    """Põe um aviso na fila do n8n, só se a automação estiver ligada. Quem chama faz o commit."""
    if kind not in AUTOMACOES or not ligada(db, org_id, kind):
        return
    db.add(AutomationEvent(organization_id=org_id, kind=kind, store_id=store_id, payload=data))


def _key_out(k: ServiceKey) -> sc.ServiceKeyOut:
    return sc.ServiceKeyOut(
        id=k.id,
        name=k.name,
        prefix=k.prefix,
        created_at=k.created_at,
        last_used_at=k.last_used_at,
        revoked_at=k.revoked_at,
    )


def view(db: Session, admin: User) -> sc.AutomationsOut:
    ligadas = _ligadas(db, admin.organization_id)
    chaves = db.scalars(
        select(ServiceKey)
        .where(ServiceKey.organization_id == admin.organization_id)
        .order_by(ServiceKey.created_at.desc())
    )
    return sc.AutomationsOut(
        automations=[
            sc.AutomationOut(key=k, title=t, description=d, enabled=k in ligadas, feed=f)
            for k, (t, d, f) in AUTOMACOES.items()
        ],
        keys=[_key_out(k) for k in chaves],
        header=CABECALHO,
    )


def set_automation(db: Session, admin: User, chave: str, data: sc.AutomationIn) -> sc.AutomationsOut:
    if chave not in AUTOMACOES:
        raise NotFoundError("Automação não encontrada.")
    s = db.scalar(
        select(AutomationSetting).where(
            AutomationSetting.organization_id == admin.organization_id, AutomationSetting.key == chave
        )
    )
    if s is None:
        s = AutomationSetting(organization_id=admin.organization_id, key=chave, updated_by=admin.id)
        db.add(s)
    s.enabled = data.enabled
    s.updated_by = admin.id
    s.updated_at = agora()
    audit.record(
        db,
        action="automation.updated",
        organization_id=admin.organization_id,
        actor_user_id=admin.id,
        entity_type="automation_setting",
        entity_id=chave,
        details={"enabled": data.enabled},
    )
    db.commit()
    return view(db, admin)


# ---------- chaves de serviço ----------


def create_key(db: Session, admin: User, data: sc.ServiceKeyIn) -> sc.ServiceKeyCreated:
    chave = PREFIXO + secrets.token_urlsafe(32)
    k = ServiceKey(
        organization_id=admin.organization_id,
        name=data.name.strip(),
        prefix=chave[:12],
        key_hash=_hash(chave),
        created_by=admin.id,
    )
    db.add(k)
    db.flush()
    audit.record(
        db,
        action="service_key.created",
        organization_id=admin.organization_id,
        actor_user_id=admin.id,
        entity_type="service_key",
        entity_id=k.id,
        details={"prefix": k.prefix},
    )
    db.commit()
    return sc.ServiceKeyCreated(**_key_out(k).model_dump(), key=chave)


def revoke_key(db: Session, admin: User, key_id: UUID) -> sc.AutomationsOut:
    k = db.scalar(
        select(ServiceKey).where(ServiceKey.id == key_id, ServiceKey.organization_id == admin.organization_id)
    )
    if k is None:
        raise NotFoundError("Chave não encontrada.")
    if k.revoked_at is None:
        k.revoked_at = agora()
        k.revoked_by = admin.id
        audit.record(
            db,
            action="service_key.revoked",
            organization_id=admin.organization_id,
            actor_user_id=admin.id,
            entity_type="service_key",
            entity_id=k.id,
            details={"prefix": k.prefix},
        )
        db.commit()
    return view(db, admin)


def authenticate(db: Session, chave: str | None) -> ServiceKey | None:
    if not chave or not chave.startswith(PREFIXO):
        return None
    k = db.scalar(select(ServiceKey).where(ServiceKey.key_hash == _hash(chave)))
    if k is None or k.revoked_at is not None:
        return None
    k.last_used_at = agora()
    db.commit()
    return k


# ---------- o que o n8n lê ----------


def _leitor(org_id: UUID) -> User:
    """Usuário de leitura em memória (nunca gravado): reaproveita as mesmas checagens de organização."""
    return User(organization_id=org_id, role=Role.AUDITOR, store_id=None, is_active=True)


def _exige(db: Session, org_id: UUID, chave: str) -> None:
    if not ligada(db, org_id, chave):
        raise AutomationOff(
            f"A automação \"{AUTOMACOES[chave][0]}\" está desligada. O administrador liga em Configuração › "
            "Automação e IA."
        )


def events(db: Session, key: ServiceKey, after: int, limit: int) -> sc.EventsOut:
    ligadas = _ligadas(db, key.organization_id)
    q = (
        select(AutomationEvent)
        .where(
            AutomationEvent.organization_id == key.organization_id,
            AutomationEvent.seq > after,
            AutomationEvent.kind.in_(ligadas or {""}),
        )
        .order_by(AutomationEvent.seq)
        .limit(limit)
    )
    itens = list(db.scalars(q))
    return sc.EventsOut(
        events=[
            sc.EventOut(seq=e.seq, kind=e.kind, store_id=e.store_id, created_at=e.created_at, data=e.payload)
            for e in itens
        ],
        next_after=itens[-1].seq if itens else after,
    )


def _lojas(db: Session, org_id: UUID) -> list[Store]:
    return list(
        db.scalars(
            select(Store)
            .where(Store.organization_id == org_id, Store.is_active.is_(True))
            .order_by(Store.name)
        )
    )


def _hm(m: int | None) -> str:
    return "--:--" if m is None else f"{(m // 60) % 24:02d}:{m % 60:02d}"


def pending_entries(db: Session, key: ServiceKey) -> sc.PendingEntriesOut:
    _exige(db, key.organization_id, "entrada_pendente")
    leitor = _leitor(key.organization_id)
    itens: list[sc.PendingEntry] = []
    for loja in _lojas(db, key.organization_id):
        dia = att.day_view(db, leitor, loja.id, None)
        for p in dia.people:
            if p.status != "entrada_pendente":
                continue
            inicio = p.start_minute
            atraso = max(0, (dia.now_minute or 0) - inicio) if inicio is not None else 0
            itens.append(
                sc.PendingEntry(
                    store_id=loja.id,
                    store_name=loja.name,
                    full_name=p.full_name,
                    sector_name=p.sector_name,
                    shift=f"{_hm(p.start_minute)}-{_hm(p.end_minute)}",
                    late_minutes=atraso,
                )
            )
    return sc.PendingEntriesOut(checked_at=agora(), entries=itens)


def _semana_anterior(hoje: date) -> tuple[date, date]:
    segunda = hoje - timedelta(days=hoje.weekday())
    return segunda - timedelta(days=7), segunda - timedelta(days=1)


def _num(i: Any) -> dict[str, Any]:
    return {"valor_pct": i.value, "numerador": i.numerator, "denominador": i.denominator}


def weekly_summary(db: Session, key: ServiceKey) -> sc.WeeklySummaryOut:
    _exige(db, key.organization_id, "resumo_semanal")
    leitor = _leitor(key.organization_id)
    lojas = _lojas(db, key.organization_id)
    hoje = att._hoje(lojas[0]) if lojas else agora().date()
    ini, fim = _semana_anterior(hoje)
    saida: list[sc.StoreWeek] = []
    for loja in lojas:
        ind = ts.indicators(db, leitor, loja.id, ini, fim)
        t = ind.totals
        saida.append(
            sc.StoreWeek(
                store_id=loja.id,
                store_name=loja.name,
                data={
                    "cobertura_planejada": _num(ind.coverage_planned),
                    "cobertura_realizada": _num(ind.coverage_actual),
                    "pontualidade": _num(ind.punctuality),
                    "minutos_descobertos": ind.uncovered_minutes,
                    "pendencias": ind.pending,
                    "coberturas_combinadas": ind.substitutions,
                    "atrasos": t.atrasos,
                    "faltas_injustificadas": t.faltas_injustificadas,
                    "faltas_justificadas": t.faltas_justificadas,
                    "faltas_em_analise": t.faltas_em_analise,
                    "observacoes": ind.notes,
                },
            )
        )
    return sc.WeeklySummaryOut(start=ini.isoformat(), end=fim.isoformat(), stores=saida)

