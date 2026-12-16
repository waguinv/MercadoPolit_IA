"""Módulo Contabilidade (etapa 7.1): competências, entregas, arquivos versionados, pendências e de-para.

Regras:
- Tudo dentro da organização do usuário; usuário restrito a uma loja só vê as entregas dessa loja
  (outro caso = 404).
- Arquivo nunca é sobrescrito: gerar de novo cria outra versão com assinatura SHA-256
  (conteúdo igual = mesma versão).
- Entrega: em_preparacao → em_conferencia → pronta → baixada → confirmada. "Pronta" exige o ponto do
  mês fechado, a planilha gerada a partir desse fechamento e nenhuma pendência aberta. Pendência
  aberta numa entrega pronta ou baixada a devolve para conferência. Só o admin reabre uma entrega
  (com motivo) e fecha ou reabre a competência.
- A contabilidade baixa, marca como baixada ou confirmada e abre pendências; não gera nem marca como pronta.
- Só quantidades: nenhum salário ou valor. Nada é enviado sozinho a sistemas de terceiros.
"""

import hashlib
import re
from datetime import date
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.accounting import (
    AcAreaSetting,
    AcDelivery,
    AcDeliveryEvent,
    AcDownload,
    AcFile,
    AcIssue,
    AcIssueMessage,
    AcMapping,
    AcPeriod,
)
from app.models.organization import DEFAULT_STORE_TIMEZONE, Store
from app.models.user import Role, User
from app.models.workforce import WfEmployee, WfMonthClosing
from app.schemas import accounting as sc
from app.services import audit, automation
from app.services import workforce_attendance as att
from app.services import workforce_timesheet as ts
from app.services.locations import ConflictError, NotFoundError

AREAS = {"folha": "Folha", "fiscal": "Fiscal", "contabil": "Contábil"}
AREAS_ATIVAS = ("folha",)
DESTINO = "dominio"
RUBRICAS = [
    ("he50", "Hora extra 50%"),
    ("he100", "Hora extra 100%"),
    ("noturno", "Adicional noturno"),
    ("faltas_dias", "Faltas (dias)"),
    ("faltas_horas", "Faltas (horas)"),
    ("atrasos", "Atrasos"),
    ("dsr", "DSR a descontar"),
    ("abonos", "Abonos"),
]
TIPOS_ARQUIVO = {"conferencia_ponto": "Planilha de conferência do ponto (CSV)"}
ESCRITA = (Role.ADMIN, Role.MANAGER, Role.HR)
EDITA_ENTREGA = ("em_preparacao", "em_conferencia")


class Forbidden(Exception):
    pass


# ---------- utilidades


def _mes(texto: str) -> date:
    ano, mes = texto.split("-")
    return date(int(ano), int(mes), 1)


def _txt(d: date) -> str:
    return f"{d:%Y-%m}"


def _mm(d: date) -> str:
    return f"{d:%m/%Y}"


def hoje() -> date:
    return att.agora().astimezone(ZoneInfo(DEFAULT_STORE_TIMEZONE)).date()


def _anterior(d: date) -> date:
    return date(d.year - 1, 12, 1) if d.month == 1 else date(d.year, d.month - 1, 1)


def _prazo(s: AcAreaSetting | None, mes: date) -> date | None:
    if s is None:
        return None
    alvo = (
        (date(mes.year + 1, 1, 1) if mes.month == 12 else date(mes.year, mes.month + 1, 1))
        if (s.due_next_month)
        else mes
    )
    return alvo.replace(day=s.due_day)


def _audit(db: Session, actor: User, action: str, entity_type: str, entity_id: object, **details) -> None:
    audit.record(
        db,
        action=action,
        organization_id=actor.organization_id,
        actor_user_id=actor.id,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details or None,
    )


def _escreve(user: User) -> bool:
    return user.role in ESCRITA


def _contador(user: User) -> bool:
    return user.role == Role.ACCOUNTANT


class _Nomes:
    """Nomes de usuários, carregados uma vez por resposta."""

    def __init__(self, db: Session):
        self.db = db
        self.cache: dict[UUID, sc.Who] = {}
        self.papel: dict[UUID, str] = {}

    def __call__(self, uid: UUID | None) -> sc.Who | None:
        if uid is None:
            return None
        if uid not in self.cache:
            u = self.db.get(User, uid)
            self.cache[uid] = sc.Who(id=uid, name=u.full_name if u else "—")
            self.papel[uid] = u.role.value if u else ""
        return self.cache[uid]


def _visiveis(user: User, stmt):
    stmt = stmt.where(AcDelivery.organization_id == user.organization_id)
    if user.store_id is not None:
        stmt = stmt.where(AcDelivery.store_id == user.store_id)
    return stmt


def _periodo(db: Session, user: User, mes: date) -> AcPeriod | None:
    return db.scalar(
        select(AcPeriod).where(AcPeriod.organization_id == user.organization_id, AcPeriod.month == mes)
    )


def _periodo_ou_404(db: Session, user: User, texto: str) -> AcPeriod:
    p = _periodo(db, user, _mes(texto))
    if p is None:
        raise NotFoundError("Competência não encontrada.")
    return p


def _entrega(db: Session, user: User, delivery_id: UUID) -> AcDelivery:
    d = db.get(AcDelivery, delivery_id)
    if (
        d is None
        or d.organization_id != user.organization_id
        or (user.store_id is not None and d.store_id != user.store_id)
    ):
        raise NotFoundError("Entrega não encontrada.")
    return d


def _aberta(p: AcPeriod) -> None:
    if p.state == "fechada":
        raise ConflictError(
            f"A competência {_mm(p.month)} está fechada. O administrador pode reabri-la com motivo."
        )


def _fechamento(db: Session, store_id: UUID, mes: date) -> WfMonthClosing | None:
    return db.scalar(
        select(WfMonthClosing)
        .where(WfMonthClosing.store_id == store_id, WfMonthClosing.month == mes)
        .order_by(WfMonthClosing.version.desc())
        .limit(1)
    )


def _ponto_fechado(db: Session, d: AcDelivery, p: AcPeriod) -> bool:
    fech = _fechamento(db, d.store_id, p.month)
    return fech is not None and fech.state == "fechado"


def _ref(c: WfMonthClosing) -> str:
    return f"wf_month_closing:{c.id}"


def _arquivos(db: Session, d: AcDelivery) -> list[AcFile]:
    return list(
        db.scalars(
            select(AcFile).where(AcFile.delivery_id == d.id).order_by(AcFile.kind, AcFile.version.desc())
        )
    )


def _pendencias(db: Session, d: AcDelivery) -> list[AcIssue]:
    return list(db.scalars(select(AcIssue).where(AcIssue.delivery_id == d.id).order_by(AcIssue.opened_at)))


def _atual(arquivos: list[AcFile], kind: str = "conferencia_ponto") -> AcFile | None:
    return next((f for f in arquivos if f.kind == kind), None)


def _codigo(db: Session, org: UUID, kind: str, key: str) -> AcMapping | None:
    return db.scalar(
        select(AcMapping).where(
            AcMapping.organization_id == org,
            AcMapping.area == "folha",
            AcMapping.destination == DESTINO,
            AcMapping.kind == kind,
            AcMapping.key == key,
        )
    )


def _bloqueios(
    db: Session, d: AcDelivery, mes: date, store: Store, arquivos: list[AcFile], pendencias: list[AcIssue]
) -> tuple[list[sc.Blocker], list[sc.Blocker]]:
    """O que impede marcar como pronta (bloqueios) e o que convém ver antes (avisos)."""
    bloq: list[sc.Blocker] = []
    avisos: list[sc.Blocker] = []
    fech = _fechamento(db, d.store_id, mes)
    atual = _atual(arquivos)
    if fech is None or fech.state != "fechado":
        bloq.append(
            sc.Blocker(
                message=f"O ponto de {_mm(mes)} da {store.name} ainda não foi fechado.",
                link=sc.Link(texto="Ir para Fechamento do ponto", destino="ponto_fechamento"),
            )
        )
    if atual is None:
        bloq.append(sc.Blocker(message="Gere a planilha de conferência do ponto."))
    elif fech is not None and fech.state == "fechado" and atual.source_ref != _ref(fech):
        msg = "O ponto foi fechado de novo depois da última planilha: gere uma nova versão."
        (bloq if d.state in EDITA_ENTREGA else avisos).append(sc.Blocker(message=msg))
    elif fech is not None and fech.state != "fechado" and d.state not in EDITA_ENTREGA:
        avisos.append(
            sc.Blocker(
                message=f"O ponto de {_mm(mes)} foi reaberto depois da entrega. "
                "Se mudar algo, reabra a entrega.",
                link=sc.Link(texto="Ir para Fechamento do ponto", destino="ponto_fechamento"),
            )
        )
    if fech is None or fech.state != "fechado":
        fim = date.fromordinal(mes.replace(day=28).toordinal() + 4).replace(day=1)
        pedidos = ts.pedidos_pendentes(db, d.store_id, mes, date.fromordinal(fim.toordinal() - 1))
        if pedidos:
            avisos.append(
                sc.Blocker(
                    message=f"{pedidos} pedido{'s' if pedidos > 1 else ''} de ajuste do ponto "
                    "esperando decisão.",
                    link=sc.Link(texto="Ir para Pedidos de ajuste", destino="ponto_ocorrencias"),
                )
            )
    abertas = sum(1 for i in pendencias if i.state == "aberta")
    if abertas:
        bloq.append(
            sc.Blocker(
                message=f"{abertas} pendência{'s' if abertas > 1 else ''} aberta{'s' if abertas > 1 else ''}."
            )
        )
    cfg = sc.Link(texto="Ir para Códigos e acesso", destino="config_contabilidade")
    if _codigo(db, d.organization_id, "empresa", str(d.store_id)) is None:
        avisos.append(
            sc.Blocker(message=f"A {store.name} ainda não tem o código da empresa no Domínio.", link=cfg)
        )
    pessoas = list(
        db.scalars(
            select(WfEmployee.id).where(WfEmployee.store_id == d.store_id, WfEmployee.is_active.is_(True))
        )
    )
    com_codigo = (
        set(
            db.scalars(
                select(AcMapping.key).where(
                    AcMapping.organization_id == d.organization_id,
                    AcMapping.kind == "empregado",
                    AcMapping.destination == DESTINO,
                    AcMapping.key.in_([str(p) for p in pessoas]),
                )
            )
        )
        if pessoas
        else set()
    )
    sem = len(pessoas) - len(com_codigo)
    if sem:
        avisos.append(
            sc.Blocker(
                message=f"{sem} pessoa{'s' if sem > 1 else ''} da equipe sem código de empregado no Domínio.",
                link=cfg,
            )
        )
    if d.state not in EDITA_ENTREGA:
        bloq = []
    return bloq, avisos


def _arquivo_out(db: Session, f: AcFile, atual: bool, nomes: _Nomes) -> sc.FileOut:
    downs = db.scalars(select(AcDownload).where(AcDownload.file_id == f.id).order_by(AcDownload.created_at))
    return sc.FileOut(
        id=f.id,
        kind=f.kind,
        kind_label=TIPOS_ARQUIVO.get(f.kind, f.kind),
        version=f.version,
        filename=f.filename,
        content_hash=f.content_hash,
        size_bytes=f.size_bytes,
        source_label=f.source_label,
        generated_by=nomes(f.generated_by),
        generated_at=f.generated_at,
        current=atual,
        downloads=[sc.DownloadOut(user=nomes(x.user_id), at=x.created_at) for x in downs],
    )


def _dias(d: date | None) -> int | None:
    return None if d is None else (d - hoje()).days


def _resumo(db: Session, d: AcDelivery, p: AcPeriod, nomes: _Nomes) -> sc.DeliverySummary:
    store = db.get(Store, d.store_id)
    arquivos = _arquivos(db, d)
    pend = _pendencias(db, d)
    bloq, _ = _bloqueios(db, d, p.month, store, arquivos, pend)
    atual = _atual(arquivos)
    return sc.DeliverySummary(
        id=d.id,
        area=d.area,
        month=_txt(p.month),
        store_id=d.store_id,
        store_name=store.name,
        state=d.state,
        due_date=d.due_date,
        days_left=_dias(d.due_date),
        open_issues=sum(1 for i in pend if i.state == "aberta"),
        blockers=len(bloq),
        latest_file=_arquivo_out(db, atual, True, nomes) if atual else None,
    )


def _entregas(db: Session, user: User, p: AcPeriod) -> list[AcDelivery]:
    return list(
        db.scalars(
            _visiveis(user, select(AcDelivery))
            .where(AcDelivery.period_id == p.id)
            .join(Store, Store.id == AcDelivery.store_id)
            .order_by(AcDelivery.area, Store.name)
        )
    )


def _situacao(p: AcPeriod, entregas: list[AcDelivery]) -> str:
    if p.state == "fechada":
        return "fechada"
    if entregas and all(e.state == "confirmada" for e in entregas):
        return "entregue"
    if any(e.state != "em_preparacao" for e in entregas):
        return "em_conferencia"
    return p.state  # aberta | reaberta


def _ajuste_estado(
    db: Session, actor: User, d: AcDelivery, para: str, nota: str | None, crid: str | None
) -> None:
    db.add(
        AcDeliveryEvent(
            organization_id=d.organization_id,
            delivery_id=d.id,
            from_state=d.state,
            to_state=para,
            note=nota,
            actor_id=actor.id,
            created_at=att.agora(),
            client_request_id=crid,
        )
    )
    _audit(db, actor, "ac.delivery.state", "ac_delivery", d.id, de=d.state, para=para)
    d.state = para
    d.state_changed_by = actor.id
    d.state_changed_at = att.agora()


# ---------- competências


def _garante_entregas(db: Session, p: AcPeriod) -> None:
    lojas = db.scalars(
        select(Store).where(Store.organization_id == p.organization_id, Store.is_active.is_(True))
    )
    existentes = {
        (e.area, e.store_id) for e in db.scalars(select(AcDelivery).where(AcDelivery.period_id == p.id))
    }
    for area in AREAS_ATIVAS:
        cfg = db.scalar(
            select(AcAreaSetting).where(
                AcAreaSetting.organization_id == p.organization_id, AcAreaSetting.area == area
            )
        )
        for loja in lojas:
            if (area, loja.id) not in existentes:
                db.add(
                    AcDelivery(
                        organization_id=p.organization_id,
                        period_id=p.id,
                        store_id=loja.id,
                        area=area,
                        state="em_preparacao",
                        due_date=_prazo(cfg, p.month),
                        state_changed_at=att.agora(),
                        created_at=att.agora(),
                    )
                )


def open_period(db: Session, actor: User, data: sc.PeriodIn) -> sc.PeriodOut:
    mes = _mes(data.month)
    p = db.scalar(
        select(AcPeriod).where(
            AcPeriod.organization_id == actor.organization_id,
            AcPeriod.client_request_id == data.client_request_id,
        )
    )
    if p is None:
        p = _periodo(db, actor, mes)
    if p is None:
        if mes > hoje().replace(day=1):
            raise ConflictError("Só dá para abrir a competência de um mês que já começou.")
        p = AcPeriod(
            organization_id=actor.organization_id,
            month=mes,
            state="aberta",
            created_by=actor.id,
            created_at=att.agora(),
            client_request_id=data.client_request_id,
        )
        db.add(p)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError(
                "Outra pessoa abriu esta competência agora há pouco. Recarregue a tela."
            ) from exc
        _audit(db, actor, "ac.period.opened", "ac_period", p.id, month=data.month)
    if p.state != "fechada":
        _garante_entregas(db, p)  # loja nova entra na competência ainda aberta
    db.commit()
    return period_view(db, actor, _txt(p.month))


def period_view(db: Session, user: User, texto: str) -> sc.PeriodOut:
    p = _periodo_ou_404(db, user, texto)
    nomes = _Nomes(db)
    entregas = _entregas(db, user, p)
    todas = list(db.scalars(select(AcDelivery).where(AcDelivery.period_id == p.id)))
    faltam: list[str] = []
    if p.state == "fechada":
        faltam.append("A competência já está fechada.")
    else:
        n = sum(1 for e in todas if e.state != "confirmada")
        if n:
            faltam.append(f"{n} entrega{'s' if n > 1 else ''} ainda sem confirmação da contabilidade.")
        abertas = (
            db.scalar(
                select(func.count())
                .select_from(AcIssue)
                .join(AcDelivery, AcDelivery.id == AcIssue.delivery_id)
                .where(AcDelivery.period_id == p.id, AcIssue.state == "aberta")
            )
            or 0
        )
        if abertas:
            faltam.append(
                f"{abertas} pendência{'s' if abertas > 1 else ''} aberta{'s' if abertas > 1 else ''}."
            )
        if not todas:
            faltam.append("Nenhuma entrega nesta competência.")
    return sc.PeriodOut(
        id=p.id,
        month=_txt(p.month),
        state=p.state,
        situation=_situacao(p, todas),
        closed_at=p.closed_at,
        reopened_at=p.reopened_at,
        reopen_reason=p.reopen_reason,
        deliveries=[_resumo(db, e, p, nomes) for e in entregas],
        can_close=user.role == Role.ADMIN and not faltam,
        close_blockers=faltam,
    )


def close_period(db: Session, actor: User, texto: str, data: sc.RequestIn) -> sc.PeriodOut:
    p = _periodo_ou_404(db, actor, texto)
    if p.last_request_id == data.client_request_id:
        return period_view(db, actor, texto)
    atual = period_view(db, actor, texto)
    if not atual.can_close:
        raise ConflictError("Ainda não dá para fechar: " + " ".join(atual.close_blockers))
    p.state = "fechada"
    p.closed_by = actor.id
    p.closed_at = att.agora()
    p.last_request_id = data.client_request_id
    _audit(db, actor, "ac.period.closed", "ac_period", p.id, month=texto)
    db.commit()
    return period_view(db, actor, texto)


def reopen_period(db: Session, actor: User, texto: str, data: sc.ReasonIn) -> sc.PeriodOut:
    p = _periodo_ou_404(db, actor, texto)
    if p.last_request_id == data.client_request_id:
        return period_view(db, actor, texto)
    if p.state != "fechada":
        raise ConflictError("Esta competência não está fechada.")
    p.state = "reaberta"
    p.reopened_by = actor.id
    p.reopened_at = att.agora()
    p.reopen_reason = data.reason
    p.last_request_id = data.client_request_id
    _audit(db, actor, "ac.period.reopened", "ac_period", p.id, month=texto)
    db.commit()
    return period_view(db, actor, texto)


# ---------- entrega


def _acoes(
    user: User,
    d: AcDelivery,
    p: AcPeriod,
    bloq: list[sc.Blocker],
    pend: list[AcIssue],
    ponto_fechado: bool = True,
) -> sc.Actions:
    aberta = p.state != "fechada"
    escreve = _escreve(user) and aberta
    contador = _contador(user) and aberta
    sem_pend = not any(i.state == "aberta" for i in pend)
    return sc.Actions(
        # Sem o ponto fechado não há o que gerar: a tela mostra o caminho até o fechamento.
        generate=escreve and d.area == "folha" and d.state in EDITA_ENTREGA and ponto_fechado,
        ready=escreve and d.state == "em_conferencia" and not bloq,
        downloaded=contador and d.state == "pronta",
        confirm=contador and d.state in ("pronta", "baixada") and sem_pend,
        reopen=user.role == Role.ADMIN and aberta and d.state in ("pronta", "baixada", "confirmada"),
        open_issue=(escreve or contador),
    )


def delivery_view(db: Session, user: User, delivery_id: UUID) -> sc.DeliveryOut:
    d = _entrega(db, user, delivery_id)
    p = db.get(AcPeriod, d.period_id)
    store = db.get(Store, d.store_id)
    nomes = _Nomes(db)
    arquivos = _arquivos(db, d)
    pend = _pendencias(db, d)
    bloq, avisos = _bloqueios(db, d, p.month, store, arquivos, pend)
    vistos: set[str] = set()
    files = []
    for f in arquivos:
        files.append(_arquivo_out(db, f, f.kind not in vistos, nomes))
        vistos.add(f.kind)
    issues = []
    for i in pend:
        msgs = db.scalars(
            select(AcIssueMessage).where(AcIssueMessage.issue_id == i.id).order_by(AcIssueMessage.created_at)
        )
        mensagens = []
        for m in msgs:
            autor = nomes(m.author_id)
            mensagens.append(
                sc.MessageOut(
                    id=m.id,
                    author=autor,
                    author_role=nomes.papel.get(m.author_id, ""),
                    text=m.text,
                    at=m.created_at,
                )
            )
        issues.append(
            sc.IssueOut(
                id=i.id,
                delivery_id=d.id,
                title=i.title,
                state=i.state,
                opened_by=nomes(i.opened_by),
                opened_at=i.opened_at,
                resolved_by=nomes(i.resolved_by),
                resolved_at=i.resolved_at,
                messages=mensagens,
            )
        )
    eventos = db.scalars(
        select(AcDeliveryEvent)
        .where(AcDeliveryEvent.delivery_id == d.id)
        .order_by(AcDeliveryEvent.created_at.desc())
    )
    base = _resumo(db, d, p, nomes)
    return sc.DeliveryOut(
        **base.model_dump(),
        period_state=p.state,
        blockers_list=bloq,
        warnings=avisos,
        files=files,
        issues=issues,
        events=[
            sc.EventOut(
                from_state=e.from_state,
                to_state=e.to_state,
                note=e.note,
                actor=nomes(e.actor_id),
                at=e.created_at,
            )
            for e in eventos
        ],
        actions=_acoes(user, d, p, bloq, pend, _ponto_fechado(db, d, p)),
    )


def _nome_arquivo(texto: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", texto).strip("-")[:30] or "loja"


def generate_file(db: Session, actor: User, delivery_id: UUID, data: sc.RequestIn) -> sc.DeliveryOut:
    d = _entrega(db, actor, delivery_id)
    ja = db.scalar(
        select(AcFile).where(
            AcFile.organization_id == actor.organization_id,
            AcFile.client_request_id == data.client_request_id,
        )
    )
    if ja is not None:
        return delivery_view(db, actor, d.id)
    p = db.get(AcPeriod, d.period_id)
    _aberta(p)
    if d.area != "folha":
        raise ConflictError(f"A área {AREAS[d.area]} ainda não tem arquivo para gerar.")
    if d.state not in EDITA_ENTREGA:
        raise ConflictError(
            "Esta entrega já foi marcada como pronta. Para mudar o arquivo, o administrador a reabre."
        )
    fech = _fechamento(db, d.store_id, p.month)
    if fech is None or fech.state != "fechado":
        raise ConflictError(f"Feche o ponto de {_mm(p.month)} desta loja antes de gerar a planilha.")
    texto, _ = ts.closing_csv(db, actor, d.store_id, _txt(p.month))
    assinatura = hashlib.sha256(texto.encode("utf-8")).hexdigest()
    anterior = _atual(_arquivos(db, d))
    if anterior is None or anterior.content_hash != assinatura:
        store = db.get(Store, d.store_id)
        versao = (anterior.version + 1) if anterior else 1
        f = AcFile(
            organization_id=d.organization_id,
            delivery_id=d.id,
            kind="conferencia_ponto",
            version=versao,
            filename=f"folha_{_txt(p.month)}_{_nome_arquivo(store.code)}_conferencia_v{versao}.csv",
            media_type="text/csv; charset=utf-8",
            content=texto,
            content_hash=assinatura,
            size_bytes=len(texto.encode("utf-8")),
            source_ref=_ref(fech),
            source_label=f"Fechamento do ponto de {_mm(p.month)}, versão {fech.version}",
            generated_by=actor.id,
            generated_at=att.agora(),
            client_request_id=data.client_request_id,
        )
        db.add(f)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError("Outra pessoa gerou o arquivo agora há pouco. Recarregue a tela.") from exc
        _audit(db, actor, "ac.file.generated", "ac_file", f.id, version=versao, kind=f.kind)
    if d.state == "em_preparacao":
        _ajuste_estado(db, actor, d, "em_conferencia", "Planilha gerada.", None)
    db.commit()
    return delivery_view(db, actor, d.id)


def transition(db: Session, actor: User, delivery_id: UUID, data: sc.TransitionIn) -> sc.DeliveryOut:
    d = _entrega(db, actor, delivery_id)
    if (
        db.scalar(
            select(AcDeliveryEvent.id).where(
                AcDeliveryEvent.organization_id == actor.organization_id,
                AcDeliveryEvent.client_request_id == data.client_request_id,
            )
        )
        is not None
    ):
        return delivery_view(db, actor, d.id)
    p = db.get(AcPeriod, d.period_id)
    _aberta(p)
    store = db.get(Store, d.store_id)
    pend = _pendencias(db, d)
    bloq, _ = _bloqueios(db, d, p.month, store, _arquivos(db, d), pend)
    acoes = _acoes(actor, d, p, bloq, pend)
    permitido = {
        "pronta": acoes.ready,
        "baixada": acoes.downloaded,
        "confirmada": acoes.confirm,
        "em_conferencia": acoes.reopen,
    }[data.to]
    if not permitido:
        if data.to == "pronta" and _escreve(actor) and d.state == "em_conferencia":
            raise ConflictError("Ainda não dá para marcar como pronta: " + " ".join(b.message for b in bloq))
        if data.to == "confirmada" and _contador(actor) and d.state in ("pronta", "baixada"):
            raise ConflictError("Resolva as pendências abertas antes de confirmar.")
        papel_ok = {
            "pronta": _escreve(actor),
            "baixada": _contador(actor),
            "confirmada": _contador(actor),
            "em_conferencia": actor.role == Role.ADMIN,
        }[data.to]
        if not papel_ok:
            raise Forbidden("Permissão insuficiente.")
        raise ConflictError("Esta mudança não vale para a situação atual da entrega. Recarregue a tela.")
    if data.to == "em_conferencia" and not data.reason:
        raise ConflictError("Informe o motivo para reabrir a entrega.")
    _ajuste_estado(db, actor, d, data.to, data.reason, data.client_request_id)
    if data.to == "pronta":
        automation.emit(
            db,
            d.organization_id,
            "entrega_contabil_pronta",
            d.store_id,
            {
                "loja": store.name if store else "",
                "competencia": f"{p.month:%Y-%m}",
                "area": d.area,
                "caminho": f"/contabilidade/entregas/{d.id}",
            },
        )
    db.commit()
    return delivery_view(db, actor, d.id)


def download(db: Session, user: User, file_id: UUID) -> tuple[str, str, str]:
    f = db.get(AcFile, file_id)
    if f is None or f.organization_id != user.organization_id:
        raise NotFoundError("Arquivo não encontrado.")
    d = _entrega(db, user, f.delivery_id)
    db.add(
        AcDownload(organization_id=f.organization_id, file_id=f.id, user_id=user.id, created_at=att.agora())
    )
    _audit(db, user, "ac.file.downloaded", "ac_file", f.id, version=f.version)
    p = db.get(AcPeriod, d.period_id)
    if _contador(user) and d.state == "pronta" and p.state != "fechada":
        _ajuste_estado(db, user, d, "baixada", "Arquivo baixado pela contabilidade.", None)
    db.commit()
    return f.content, f.filename, f.media_type


# ---------- pendências


def open_issue(db: Session, actor: User, delivery_id: UUID, data: sc.IssueIn) -> sc.DeliveryOut:
    d = _entrega(db, actor, delivery_id)
    if (
        db.scalar(
            select(AcIssue.id).where(
                AcIssue.organization_id == actor.organization_id,
                AcIssue.client_request_id == data.client_request_id,
            )
        )
        is not None
    ):
        return delivery_view(db, actor, d.id)
    _aberta(db.get(AcPeriod, d.period_id))
    i = AcIssue(
        organization_id=d.organization_id,
        delivery_id=d.id,
        title=data.title,
        state="aberta",
        opened_by=actor.id,
        opened_at=att.agora(),
        client_request_id=data.client_request_id,
    )
    db.add(i)
    db.flush()
    db.add(
        AcIssueMessage(
            organization_id=d.organization_id,
            issue_id=i.id,
            author_id=actor.id,
            text=data.text,
            created_at=att.agora(),
            client_request_id=f"{data.client_request_id}:m"[:64],
        )
    )
    _audit(db, actor, "ac.issue.opened", "ac_issue", i.id)
    if d.state in ("pronta", "baixada"):
        _ajuste_estado(db, actor, d, "em_conferencia", f"Devolvida com pendência: {data.title}"[:300], None)
    db.commit()
    return delivery_view(db, actor, d.id)


def _pendencia(db: Session, user: User, issue_id: UUID) -> tuple[AcIssue, AcDelivery]:
    i = db.get(AcIssue, issue_id)
    if i is None or i.organization_id != user.organization_id:
        raise NotFoundError("Pendência não encontrada.")
    d = _entrega(db, user, i.delivery_id)
    return i, d


def add_message(db: Session, actor: User, issue_id: UUID, data: sc.MessageIn) -> sc.DeliveryOut:
    i, d = _pendencia(db, actor, issue_id)
    if (
        db.scalar(
            select(AcIssueMessage.id).where(
                AcIssueMessage.organization_id == actor.organization_id,
                AcIssueMessage.client_request_id == data.client_request_id,
            )
        )
        is not None
    ):
        return delivery_view(db, actor, d.id)
    _aberta(db.get(AcPeriod, d.period_id))
    if i.state != "aberta":
        raise ConflictError("Esta pendência já foi resolvida.")
    db.add(
        AcIssueMessage(
            organization_id=d.organization_id,
            issue_id=i.id,
            author_id=actor.id,
            text=data.text,
            created_at=att.agora(),
            client_request_id=data.client_request_id,
        )
    )
    _audit(db, actor, "ac.issue.message", "ac_issue", i.id)
    db.commit()
    return delivery_view(db, actor, d.id)


def resolve_issue(db: Session, actor: User, issue_id: UUID, data: sc.RequestIn) -> sc.DeliveryOut:
    i, d = _pendencia(db, actor, issue_id)
    if i.state == "resolvida":
        return delivery_view(db, actor, d.id)
    _aberta(db.get(AcPeriod, d.period_id))
    i.state = "resolvida"
    i.resolved_by = actor.id
    i.resolved_at = att.agora()
    _audit(db, actor, "ac.issue.resolved", "ac_issue", i.id)
    db.commit()
    return delivery_view(db, actor, d.id)


# ---------- painel


def dashboard(db: Session, user: User, texto: str | None) -> sc.DashboardOut:
    periodos = list(
        db.scalars(
            select(AcPeriod)
            .where(AcPeriod.organization_id == user.organization_id)
            .order_by(AcPeriod.month.desc())
            .limit(12)
        )
    )
    if texto:
        mes = _mes(texto)
    elif periodos and periodos[0].state != "fechada":
        mes = periodos[0].month
    else:
        mes = _anterior(hoje().replace(day=1))
    p = next((x for x in periodos if x.month == mes), None) or _periodo(db, user, mes)
    nomes = _Nomes(db)
    entregas = _entregas(db, user, p) if p else []
    lojas = {e.store_id: db.get(Store, e.store_id) for e in entregas}

    cards: list[sc.AreaCard] = []
    pend_brief: list[sc.IssueBrief] = []
    bloq_brief: list[sc.BlockerBrief] = []
    for area, label in AREAS.items():
        if area not in AREAS_ATIVAS:
            cards.append(
                sc.AreaCard(
                    area=area,
                    label=label,
                    available=False,
                    due_date=None,
                    days_left=None,
                    counts={},
                    missing=[],
                )
            )
            continue
        doarea = [e for e in entregas if e.area == area]
        cont: dict[str, int] = {}
        faltas: list[str] = []
        for e in doarea:
            cont[e.state] = cont.get(e.state, 0) + 1
        if p is None:
            faltas.append(f"A competência {_mm(mes)} ainda não foi aberta.")
        sem_conf = sum(1 for e in doarea if e.state != "confirmada")
        if p is not None and sem_conf:
            faltas.append(
                f"{sem_conf} de {len(doarea)} entrega{'s' if len(doarea) > 1 else ''} sem confirmação."
            )
        prazos = [e.due_date for e in doarea if e.due_date and e.state != "confirmada"]
        prazo = min(prazos) if prazos else None
        if not doarea:  # competência ainda não aberta: mostra o prazo configurado
            prazo = _prazo(
                db.scalar(
                    select(AcAreaSetting).where(
                        AcAreaSetting.organization_id == user.organization_id, AcAreaSetting.area == area
                    )
                ),
                mes,
            )
        cards.append(
            sc.AreaCard(
                area=area,
                label=label,
                available=True,
                due_date=prazo,
                days_left=_dias(prazo),
                counts=cont,
                missing=faltas,
            )
        )
    for e in entregas:
        loja = lojas[e.store_id]
        pend = _pendencias(db, e)
        for i in pend:
            if i.state == "aberta":
                pend_brief.append(
                    sc.IssueBrief(
                        id=i.id, delivery_id=e.id, store_name=loja.name, title=i.title, opened_at=i.opened_at
                    )
                )
        if e.state in EDITA_ENTREGA:
            bloq, avisos = _bloqueios(db, e, p.month, loja, _arquivos(db, e), pend)
            for b in bloq + avisos:
                if "pendência" in b.message:
                    continue  # já aparece na lista de pendências
                bloq_brief.append(
                    sc.BlockerBrief(delivery_id=e.id, store_name=loja.name, message=b.message, link=b.link)
                )

    hist_q = (
        select(AcFile, AcDelivery, AcPeriod)
        .join(AcDelivery, AcDelivery.id == AcFile.delivery_id)
        .join(AcPeriod, AcPeriod.id == AcDelivery.period_id)
    )
    hist_q = _visiveis(user, hist_q).order_by(AcFile.generated_at.desc()).limit(10)
    historico = []
    for f, e, per in db.execute(hist_q):
        ultimo = db.scalar(
            select(func.max(AcFile.version)).where(AcFile.delivery_id == e.id, AcFile.kind == f.kind)
        )
        historico.append(
            sc.HistoryItem(
                delivery_id=e.id,
                store_name=db.get(Store, e.store_id).name,
                month=_txt(per.month),
                file=_arquivo_out(db, f, f.version == ultimo, nomes),
            )
        )

    def brief(x: AcPeriod) -> sc.PeriodBrief:
        todas = list(db.scalars(select(AcDelivery).where(AcDelivery.period_id == x.id)))
        return sc.PeriodBrief(month=_txt(x.month), state=x.state, situation=_situacao(x, todas))

    return sc.DashboardOut(
        month=_txt(mes),
        today=hoje(),
        period=brief(p) if p else None,
        can_open=p is None and _escreve(user) and mes <= hoje().replace(day=1),
        cards=cards,
        issues=pend_brief,
        blockers=bloq_brief,
        history=historico,
        periods=[brief(x) for x in periodos],
    )


# ---------- de-para, prazos e acesso (admin)


def mappings(db: Session, admin: User) -> sc.MappingsOut:
    org = admin.organization_id
    codigos = {
        (m.kind, m.key): m
        for m in db.scalars(
            select(AcMapping).where(
                AcMapping.organization_id == org, AcMapping.area == "folha", AcMapping.destination == DESTINO
            )
        )
    }
    lojas = list(
        db.scalars(
            select(Store).where(Store.organization_id == org, Store.is_active.is_(True)).order_by(Store.name)
        )
    )
    nome_loja = {s.id: s.name for s in db.scalars(select(Store).where(Store.organization_id == org))}
    pessoas = db.scalars(
        select(WfEmployee)
        .where(WfEmployee.organization_id == org, WfEmployee.is_active.is_(True))
        .order_by(WfEmployee.full_name)
    )
    cfgs = {c.area: c for c in db.scalars(select(AcAreaSetting).where(AcAreaSetting.organization_id == org))}
    contadores = db.scalars(
        select(User).where(User.organization_id == org, User.role == Role.ACCOUNTANT).order_by(User.full_name)
    )

    def cod(kind: str, key: str) -> str | None:
        m = codigos.get((kind, key))
        return m.code if m else None

    return sc.MappingsOut(
        destination=DESTINO,
        companies=[
            sc.StoreCode(store_id=s.id, store_name=s.name, cnpj=s.cnpj, code=cod("empresa", str(s.id)))
            for s in lojas
        ],
        employees=[
            sc.EmployeeCode(
                employee_id=e.id,
                full_name=e.full_name,
                store_name=nome_loja.get(e.store_id, ""),
                payroll_code=e.payroll_code,
                code=cod("empregado", str(e.id)),
            )
            for e in pessoas
        ],
        events=[
            sc.EventCode(
                key=k,
                label=lbl,
                code=cod("rubrica", k),
                unit=(codigos[("rubrica", k)].unit if ("rubrica", k) in codigos else None),
            )
            for k, lbl in RUBRICAS
        ],
        settings=[
            sc.SettingOut(
                area=a,
                due_day=cfgs[a].due_day if a in cfgs else None,
                due_next_month=cfgs[a].due_next_month if a in cfgs else False,
            )
            for a in AREAS_ATIVAS
        ],
        accountants=[
            sc.AccountantOut(
                id=u.id,
                full_name=u.full_name,
                email=u.email,
                is_active=u.is_active,
                store_name=nome_loja.get(u.store_id) if u.store_id else None,
            )
            for u in contadores
        ],
    )


def set_mapping(db: Session, admin: User, data: sc.MappingIn) -> sc.MappingsOut:
    org = admin.organization_id
    if data.kind == "empresa":
        ok = db.scalar(select(Store.id).where(Store.organization_id == org, Store.id == _uuid(data.key)))
    elif data.kind == "empregado":
        ok = db.scalar(
            select(WfEmployee.id).where(WfEmployee.organization_id == org, WfEmployee.id == _uuid(data.key))
        )
    else:
        ok = data.key in dict(RUBRICAS)
    if not ok:
        raise NotFoundError("Item não encontrado.")
    m = _codigo(db, org, data.kind, data.key)
    codigo = data.code.strip()
    if not codigo:
        if m is not None:
            db.delete(m)
            _audit(db, admin, "ac.mapping.removed", "ac_mapping", m.id, kind=data.kind)
    else:
        if m is None:
            m = AcMapping(
                organization_id=org,
                area="folha",
                destination=DESTINO,
                kind=data.kind,
                key=data.key,
                code=codigo,
                updated_by=admin.id,
            )
            db.add(m)
        m.code = codigo
        m.unit = data.unit if data.kind == "rubrica" else None
        m.updated_by = admin.id
        db.flush()
        _audit(db, admin, "ac.mapping.saved", "ac_mapping", m.id, kind=data.kind)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Outra pessoa salvou este código agora há pouco. Recarregue a tela.") from exc
    return mappings(db, admin)


def _uuid(texto: str) -> UUID | None:
    try:
        return UUID(texto)
    except ValueError:
        return None


def set_setting(db: Session, admin: User, area: str, data: sc.SettingIn) -> sc.MappingsOut:
    if area not in AREAS_ATIVAS:
        raise NotFoundError("Área não encontrada.")
    org = admin.organization_id
    s = db.scalar(
        select(AcAreaSetting).where(AcAreaSetting.organization_id == org, AcAreaSetting.area == area)
    )
    if s is None:
        s = AcAreaSetting(
            organization_id=org,
            area=area,
            due_day=data.due_day,
            due_next_month=data.due_next_month,
            updated_by=admin.id,
        )
        db.add(s)
    s.due_day = data.due_day
    s.due_next_month = data.due_next_month
    s.updated_by = admin.id
    # O novo prazo vale para as entregas ainda não confirmadas das competências que não foram fechadas.
    abertas = db.execute(
        select(AcDelivery, AcPeriod)
        .join(AcPeriod, AcPeriod.id == AcDelivery.period_id)
        .where(
            AcDelivery.organization_id == org,
            AcDelivery.area == area,
            AcPeriod.state != "fechada",
            AcDelivery.state != "confirmada",
        )
    )
    for d, p in abertas:
        d.due_date = _prazo(s, p.month)
    _audit(
        db,
        admin,
        "ac.setting.saved",
        "ac_area_setting",
        area,
        due_day=data.due_day,
        due_next_month=data.due_next_month,
    )
    db.commit()
    return mappings(db, admin)


# ---------- arquivo do Domínio: o botão já existe; o gerador entra com o layout oficial (etapa 7.2)

# Fica False até o layout oficial "Importação de lançamentos" do Domínio Folha, enviado pela contabilidade,
# ser implementado e conferido caractere a caractere com o arquivo de exemplo deles. O layout não é inventado.
LAYOUT_DOMINIO_INSTALADO = False


def _dominio_itens(db: Session, d: AcDelivery, p: AcPeriod) -> list[sc.DominioItem]:
    store = db.get(Store, d.store_id)
    cfg = sc.Link(texto="Ir para Códigos e acesso", destino="config_contabilidade")
    itens = [
        sc.DominioItem(
            label="Layout oficial do Domínio",
            ok=LAYOUT_DOMINIO_INSTALADO,
            message="Instalado." if LAYOUT_DOMINIO_INSTALADO else
            "A contabilidade envia o layout de importação de lançamentos e um arquivo de exemplo que já "
            "importou certo; com eles, o arquivo é instalado no sistema.",
        )
    ]
    fech = _fechamento(db, d.store_id, p.month)
    fechado = fech is not None and fech.state == "fechado"
    itens.append(sc.DominioItem(
        label="Ponto do mês fechado",
        ok=fechado,
        message="Fechado." if fechado else f"Feche o ponto de {_mm(p.month)} da {store.name}.",
        link=None if fechado else sc.Link(texto="Ir para Fechamento do ponto", destino="ponto_fechamento"),
    ))
    empresa = _codigo(db, d.organization_id, "empresa", str(d.store_id)) is not None
    itens.append(sc.DominioItem(
        label="Código da empresa no Domínio",
        ok=empresa,
        message="Informado." if empresa else f"Informe o código da {store.name} no Domínio.",
        link=None if empresa else cfg,
    ))
    pessoas = [
        str(x) for x in db.scalars(
            select(WfEmployee.id).where(WfEmployee.store_id == d.store_id, WfEmployee.is_active.is_(True))
        )
    ]
    com = {
        m for m in db.scalars(
            select(AcMapping.key).where(
                AcMapping.organization_id == d.organization_id,
                AcMapping.kind == "empregado",
                AcMapping.destination == DESTINO,
                AcMapping.key.in_(pessoas),
            )
        )
    } if pessoas else set()
    sem = len(pessoas) - len(com)
    itens.append(sc.DominioItem(
        label="Código de cada pessoa da equipe",
        ok=bool(pessoas) and sem == 0,
        message=(
            "Nenhuma pessoa ativa na equipe desta loja." if not pessoas
            else "Todas com código." if sem == 0
            else f"{sem} pessoa{'s' if sem > 1 else ''} sem código de empregado no Domínio."
        ),
        link=None if pessoas and sem == 0 else cfg,
    ))
    faltam = [rotulo for k, rotulo in RUBRICAS if _codigo(db, d.organization_id, "rubrica", k) is None]
    itens.append(sc.DominioItem(
        label="Códigos das rubricas",
        ok=not faltam,
        message="Todas com código." if not faltam else "Sem código: " + ", ".join(faltam) + ".",
        link=None if not faltam else cfg,
    ))
    return itens


def dominio_check(db: Session, user: User, delivery_id: UUID) -> sc.DominioCheck:
    d = _entrega(db, user, delivery_id)
    p = db.get(AcPeriod, d.period_id)
    itens = _dominio_itens(db, d, p)
    return sc.DominioCheck(
        layout_installed=LAYOUT_DOMINIO_INSTALADO,
        can_generate=all(i.ok for i in itens) and _escreve(user) and d.state in EDITA_ENTREGA,
        items=itens,
    )


def generate_dominio(db: Session, actor: User, delivery_id: UUID, data: sc.RequestIn) -> sc.DominioCheck:
    """Gerar o arquivo do Domínio. Sem o layout oficial instalado, responde 409 dizendo o que falta."""
    d = _entrega(db, actor, delivery_id)
    p = db.get(AcPeriod, d.period_id)
    _aberta(p)
    if d.area != "folha":
        raise ConflictError(f"A área {AREAS[d.area]} ainda não tem arquivo para gerar.")
    faltam = [i for i in _dominio_itens(db, d, p) if not i.ok]
    if faltam:
        raise ConflictError(
            "Ainda não dá para gerar o arquivo do Domínio. Falta: "
            + "; ".join(f"{i.label.lower()} ({i.message.rstrip('.')})" for i in faltam)
            + "."
        )
    raise ConflictError("O gerador do arquivo do Domínio ainda não está instalado.")  # pragma: no cover
