"""Etapa 6.4: assiduidade — marcação pelo celular, o dia da loja (tela Hoje), ocorrências e cobertura.

- Controle interno: não é registro de ponto oficial (Portaria MTP 671/2021, sem REP, AFD nem AEJ).
- Marcação com a hora do servidor, idempotente, nunca alterada nem apagada. Da localização ficam só a
  distância até a loja e a situação (dentro, fora, sem localização); as coordenadas da pessoa não são
  gravadas.
- Escala publicada, marcações e decisões do gestor ficam separadas. Marcação ausente vira pendência, nunca
  falta: só uma pessoa classifica (atraso, falta, correção de ponto). Nada vai para a folha daqui.
- Buscar cobertura passa pelo validador: quem está de folga só aparece como possível se a jornada extra não
  quebrar regra obrigatória, e remanejar quem deixa o próprio setor abaixo do mínimo é recusado.
- Horários em minutos desde 00:00 da data da jornada, no fuso da loja (depois da meia-noite passa de 1439).
"""

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.organization import Store
from app.models.user import User
from app.models.workforce import (
    WfDemand,
    WfEmployee,
    WfMonthClosing,
    WfOccurrence,
    WfPunch,
    WfSchedule,
    WfScheduleRevision,
    WfSector,
    WfSubstitution,
)
from app.schemas import workforce as sc
from app.services import workforce as base
from app.services import workforce_check as wc
from app.services import workforce_rules as wr
from app.services import workforce_schedule as ws
from app.services.locations import NotFoundError, get_accessible_store

ConflictError = base.ConflictError

AVISO = "Controle interno. Não substitui o registro de ponto oficial."

ROTULO_MARCACAO = {
    "entrada": "Entrada",
    "saida_intervalo": "Saída para o intervalo",
    "volta_intervalo": "Volta do intervalo",
    "saida": "Saída",
}
SEGUINTES: dict[str | None, tuple[str, ...]] = {
    None: ("entrada",),
    "entrada": ("saida_intervalo", "saida"),
    "saida_intervalo": ("volta_intervalo",),
    "volta_intervalo": ("saida",),
    "saida": ("entrada",),
}
# Depois disso, uma jornada sem saída é dada como encerrada (esqueceu de marcar): a próxima é entrada.
JORNADA_ABERTA = timedelta(hours=18)

ROTULO_OCORRENCIA = {
    "atraso": "Atraso",
    "saida_antecipada": "Saída antecipada",
    "falta_em_analise": "Falta em análise",
    "falta_justificada": "Falta justificada",
    "falta_injustificada": "Falta injustificada",
    "correcao_ponto": "Correção de ponto",
    "sem_ocorrencia": "Sem ocorrência",
}
FALTAS = {"falta_em_analise", "falta_justificada", "falta_injustificada"}
MAX_DIAS_LISTA = 31


def agora() -> datetime:
    """Hora do servidor (os testes trocam esta função)."""
    return datetime.now(UTC)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _hoje(store: Store) -> date:
    return agora().astimezone(ZoneInfo(store.timezone)).date()


def _minuto(store: Store, at: datetime, day: date) -> int:
    tz = ZoneInfo(store.timezone)
    meia_noite = datetime.combine(day, time(0), tz)
    return int((_aware(at).astimezone(tz) - meia_noite).total_seconds() // 60)


def _distancia_m(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    r = 6_371_000
    f1, f2 = math.radians(lat1), math.radians(lat2)
    df, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)))


def _dur(m: int) -> str:
    h, mm = divmod(abs(m), 60)
    return f"{h}h{mm:02d}" if h else f"{mm} min"


def _linked(db: Session, user: User) -> WfEmployee | None:
    return db.scalar(
        select(WfEmployee).where(
            WfEmployee.user_id == user.id, WfEmployee.organization_id == user.organization_id
        )
    )


def _published_on(db: Session, store_id: UUID, day: date) -> tuple[WfSchedule, WfScheduleRevision] | None:
    """Escala publicada que cobre o dia (publicadas não se sobrepõem) e a revisão que vale."""
    s = db.scalar(
        select(WfSchedule).where(
            WfSchedule.store_id == store_id,
            WfSchedule.status.in_(ws.PUBLICADAS),
            WfSchedule.starts_on <= day,
            WfSchedule.ends_on >= day,
        )
    )
    if s is None:
        return None
    rev = ws.latest_revision(db, s.id)
    return (s, rev) if rev is not None else None


def mes_fechado(db: Session, store_id: UUID, day: date) -> WfMonthClosing | None:
    """Fechamento em vigor do mês do dia (a última versão, se estiver fechada)."""
    ultimo = db.scalar(
        select(WfMonthClosing)
        .where(WfMonthClosing.store_id == store_id, WfMonthClosing.month == day.replace(day=1))
        .order_by(WfMonthClosing.version.desc())
        .limit(1)
    )
    return ultimo if ultimo is not None and ultimo.state == "fechado" else None


def exige_mes_aberto(db: Session, store_id: UUID, day: date) -> None:
    if mes_fechado(db, store_id, day) is not None:
        raise ConflictError(
            f"O ponto de {day:%m/%Y} está fechado. "
            "Para mudar algo desse mês, reabra o fechamento (com motivo)."
        )


def _punch_out(store: Store, p: WfPunch) -> sc.PunchOut:
    return sc.PunchOut(
        id=p.id,
        kind=p.kind,
        at=_aware(p.at),
        journey_day=p.journey_day,
        minute=_minuto(store, p.at, p.journey_day),
        location_status=p.location_status,
        distance_m=p.distance_m,
    )


def _last_punch(db: Session, employee_id: UUID) -> WfPunch | None:
    return db.scalar(
        select(WfPunch).where(WfPunch.employee_id == employee_id).order_by(WfPunch.at.desc()).limit(1)
    )


def _jornada_aberta(last: WfPunch | None, now: datetime) -> bool:
    return last is not None and last.kind != "saida" and now - _aware(last.at) < JORNADA_ABERTA


# ---------- marcação (PON-01) ----------


def punch(db: Session, user: User, data: sc.PunchIn) -> WfPunch:
    emp = _linked(db, user)
    if emp is None:
        raise NotFoundError(
            "Seu usuário não está ligado a uma pessoa da equipe. Peça ao administrador para fazer a ligação."
        )
    existente = db.scalar(
        select(WfPunch).where(WfPunch.user_id == user.id, WfPunch.client_request_id == data.client_request_id)
    )
    if existente is not None:
        if existente.kind != data.kind:
            raise ConflictError("Este pedido já foi usado para outra marcação.")
        return existente
    if not emp.is_active:
        raise ws._violation("Pessoa desligada da equipe: não marca ponto.")
    store = db.get(Store, emp.store_id)
    assert store is not None
    now = agora()
    last = _last_punch(db, emp.id)
    aberta = _jornada_aberta(last, now)
    permitidas = SEGUINTES[last.kind] if aberta and last is not None else SEGUINTES[None]
    if data.kind not in permitidas:
        opcoes = " ou ".join(ROTULO_MARCACAO[k].lower() for k in permitidas)
        if aberta and last is not None:
            hora = wc.hm(_minuto(store, last.at, last.journey_day))
            raise ws._violation(
                f"A última marcação foi {ROTULO_MARCACAO[last.kind].lower()} às {hora}. Agora vale: {opcoes}."
            )
        raise ws._violation("A jornada começa pela entrada.")
    journey = last.journey_day if aberta and last is not None else _hoje(store)
    if last is not None and now <= _aware(last.at):
        now = _aware(last.at) + timedelta(microseconds=1)  # duas marcações no mesmo instante: mantém a ordem

    distancia: int | None = None
    if store.latitude is None or store.longitude is None:
        situacao = "loja_sem_coordenadas"
    elif data.latitude is None or data.longitude is None:
        situacao = "sem_localizacao"
    else:
        distancia = _distancia_m(float(store.latitude), float(store.longitude), data.latitude, data.longitude)
        situacao = "dentro" if distancia <= store.clock_radius_m else "fora"

    p = WfPunch(
        organization_id=emp.organization_id,
        store_id=emp.store_id,
        employee_id=emp.id,
        user_id=user.id,
        kind=data.kind,
        at=now,
        journey_day=journey,
        source="app",
        location_status=situacao,
        distance_m=distancia,
        client_request_id=data.client_request_id,
    )
    db.add(p)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existente = db.scalar(
            select(WfPunch).where(
                WfPunch.user_id == user.id, WfPunch.client_request_id == data.client_request_id
            )
        )
        if existente is None:
            raise
        return existente
    base._audit(db, user, "wf.punch.created", "wf_punch", p.id, kind=p.kind, location=situacao)
    db.commit()
    return p


def my_day(db: Session, user: User) -> sc.MyPunchDay:
    emp = _linked(db, user)
    if emp is None:
        return sc.MyPunchDay(linked=False)
    store = db.get(Store, emp.store_id)
    assert store is not None
    now = agora()
    hoje = _hoje(store)
    last = _last_punch(db, emp.id)
    aberta = _jornada_aberta(last, now)
    journey = last.journey_day if aberta and last is not None else hoje
    marcacoes = list(
        db.scalars(
            select(WfPunch)
            .where(WfPunch.employee_id == emp.id, WfPunch.journey_day == journey)
            .order_by(WfPunch.at)
        )
    )
    esperado, folga = None, False
    pub = _published_on(db, store.id, journey)
    if pub is not None:
        cel = _cells_of(pub[1], journey).get(emp.id)
        if cel is not None and cel.kind == "turno":
            setor = db.get(WfSector, cel.sector_id) if cel.sector_id else None
            esperado = sc.ExpectedShift(
                shift_code=cel.shift_code,
                sector_name=setor.name if setor else None,
                start_minute=cel.start or 0,
                end_minute=(cel.start or 0) + cel.span,
                break_minutes=cel.break_minutes,
            )
        folga = cel is not None and cel.kind in ("folga", "compensa")
    permitidas = SEGUINTES[last.kind] if aberta and last is not None else SEGUINTES[None]
    return sc.MyPunchDay(
        linked=True,
        full_name=emp.full_name,
        store_name=store.name,
        store_has_location=store.latitude is not None and store.longitude is not None,
        clock_radius_m=store.clock_radius_m,
        today=hoje,
        now_minute=_minuto(store, now, journey),
        journey_day=journey,
        expected=esperado,
        day_off=folga,
        punches=[_punch_out(store, p) for p in marcacoes],
        allowed=list(permitidas) if emp.is_active else [],
    )


# ---------- o dia da loja (PON-02) ----------


def _cells_of(rev: WfScheduleRevision, day: date) -> dict[UUID, wc.Cell]:
    out: dict[UUID, wc.Cell] = {}
    for d in rev.cells:
        c = ws.cell_from_json(d)
        if c.day == day:
            out[c.employee_id] = c
    return out


@dataclass
class _Pessoa:
    emp: WfEmployee
    cell: wc.Cell | None
    punches: list[WfPunch]
    occs: list[WfOccurrence]
    status: str = ""
    text: str = ""
    late: int = 0
    early: int = 0
    needs: list[str] = field(default_factory=list)
    stays: list[tuple[UUID, int, int]] = field(default_factory=list)  # (setor, início, fim)


@dataclass
class _Dia:
    store: Store
    day: date
    today: date
    now_min: int | None  # None quando o dia não é hoje
    pub: tuple[WfSchedule, WfScheduleRevision] | None
    cells: dict[UUID, wc.Cell]
    emps: dict[UUID, WfEmployee]
    sectors: dict[UUID, str]
    demands: list[wc.Demand]
    rules: dict[str, object]
    pessoas: dict[UUID, _Pessoa]
    subs: list[WfSubstitution]

    @property
    def tol(self) -> int:
        return int(self.rules["tolerancia_marcacao_min"])  # type: ignore[call-overload]

    def agora_ou_fim(self) -> int:
        """Minuto de "agora" para decidir pendências: dia passado = tudo já aconteceu; dia futuro = nada."""
        if self.now_min is not None:
            return self.now_min
        return 10**6 if self.day < self.today else -(10**6)


def _efetivo(p: _Pessoa, kind: str, store: Store) -> int | None:
    """Horário que vale para a marcação: a correção do gestor, se houver; senão a marcação recebida."""
    for o in p.occs:
        if o.kind == "correcao_ponto" and o.corrected_kind == kind and o.corrected_minute is not None:
            return o.corrected_minute
    lista = [x for x in p.punches if x.kind == kind]
    if not lista:
        return None
    alvo = lista[0] if kind in ("entrada", "saida_intervalo") else lista[-1]
    return _minuto(store, alvo.at, alvo.journey_day)


def _decidido(p: _Pessoa, need: str) -> bool:
    kinds = {o.kind for o in p.occs}
    if "sem_ocorrencia" in kinds:
        return True
    if need == "sem_entrada":
        return bool(kinds & FALTAS)
    return need in kinds


def _situacao(dia: _Dia, p: _Pessoa) -> None:
    c, store, agora_m, tol = p.cell, dia.store, dia.agora_ou_fim(), dia.tol
    entrada = _efetivo(p, "entrada", store)
    saida = _efetivo(p, "saida", store)
    faltas = [o for o in p.occs if o.kind in FALTAS]
    if c is None or c.kind != "turno":
        p.status = "sem_turno"
        if c is not None and c.kind == "afastamento":
            p.text = f"{c.shift_code or 'Afastamento'}." + (" Marcou ponto mesmo assim." if p.punches else "")
        else:
            p.text = "Marcou ponto sem turno na escala publicada." if p.punches else "Folga."
        return
    ini = c.start or 0
    fim = ini + c.span
    if faltas:
        p.status, p.text = "falta", ROTULO_OCORRENCIA[faltas[0].kind]
    elif entrada is None:
        if agora_m <= ini + tol:
            p.status, p.text = "aguardando", f"Entra às {wc.hm(ini)}."
        else:
            p.status = "entrada_pendente"
            p.text = (
                "Sem marcação de entrada neste dia."
                if dia.now_min is None
                else f"Entrada pendente: o turno começou às {wc.hm(ini)}."
            )
            p.needs.append("sem_entrada")
    else:
        ultima = p.punches[-1].kind if p.punches else "entrada"
        p.status = {"saida_intervalo": "em_intervalo", "saida": "saiu"}.get(ultima, "trabalhando")
        p.late = max(0, entrada - ini)
        p.text = f"Entrou às {wc.hm(entrada)}"
        if p.late > tol:
            p.text += f", {_dur(p.late)} depois do início"
            p.needs.append("atraso")
        if saida is not None:
            p.early = max(0, fim - saida)
            p.text += f"; saiu às {wc.hm(saida)}"
            if p.early > tol:
                p.text += f", {_dur(p.early)} antes do fim"
                p.needs.append("saida_antecipada")
        p.text += "."
    p.needs = [n for n in p.needs if not _decidido(p, n)]

    # Presença no setor, para a cobertura do dia: falta ou entrada pendente não contam.
    if p.status in ("falta", "entrada_pendente"):
        return
    a = max(ini, entrada) if entrada is not None else ini
    b = min(fim, saida) if saida is not None else fim
    bi = _efetivo(p, "saida_intervalo", store)
    if bi is not None:
        bv = _efetivo(p, "volta_intervalo", store)
        bf = bv if bv is not None else max(bi + c.break_minutes, min(agora_m, fim))
    else:
        bi = ini + c.break_offset() if c.break_minutes else None
        bf = bi + c.break_minutes if bi is not None else None
    trechos = [(a, b)] if bi is None or bf is None else [(a, min(b, bi)), (max(a, bf), b)]
    p.stays = [(c.sector_id, x, y) for x, y in trechos if y > x and c.sector_id is not None]


def _corta(
    stays: list[tuple[UUID, int, int]], setor: UUID | None, a: int, b: int
) -> list[tuple[UUID, int, int]]:
    """Tira o trecho [a, b) das estadias no setor (pessoa remanejada para cobrir outro setor)."""
    out: list[tuple[UUID, int, int]] = []
    for s, x, y in stays:
        if (setor is not None and s != setor) or y <= a or x >= b:
            out.append((s, x, y))
            continue
        if x < a:
            out.append((s, x, a))
        if y > b:
            out.append((s, b, y))
    return out


def _carregar(db: Session, store: Store, day: date) -> _Dia:
    hoje = _hoje(store)
    now_min = _minuto(store, agora(), day) if day == hoje else None
    pub = _published_on(db, store.id, day)
    cells = _cells_of(pub[1], day) if pub else {}
    # Afastamento lançado (férias, atestado...) vale sobre a escala publicada: o ponto não cobra esse dia.
    for emp_id, dias in base.leave_days(db, store.id, day, day).items():
        rotulo = base.LEAVE_LABEL.get(dias[day], "Afastamento")
        cells[emp_id] = wc.Cell(emp_id, day, "afastamento", shift_code=rotulo)
    emps = {e.id: e for e in db.scalars(select(WfEmployee).where(WfEmployee.store_id == store.id))}
    sectors = {s.id: s.name for s in db.scalars(select(WfSector).where(WfSector.store_id == store.id))}
    demands = [
        wc.Demand(d.sector_id, d.weekdays, d.on_date, d.start_minute, d.end_minute, d.min_people)
        for d in db.scalars(select(WfDemand).where(WfDemand.store_id == store.id))
    ]
    rows = base._rule_rows(db, store.organization_id, store.id)
    rules = {k: v.value for k, v in wr.effective_rules(rows, day).items()}
    punches: dict[UUID, list[WfPunch]] = defaultdict(list)
    for p in db.scalars(
        select(WfPunch).where(WfPunch.store_id == store.id, WfPunch.journey_day == day).order_by(WfPunch.at)
    ):
        punches[p.employee_id].append(p)
    occs: dict[UUID, list[WfOccurrence]] = defaultdict(list)
    for o in db.scalars(
        select(WfOccurrence)
        .where(WfOccurrence.store_id == store.id, WfOccurrence.day == day, WfOccurrence.superseded.is_(False))
        .order_by(WfOccurrence.decided_at.desc())
    ):
        occs[o.employee_id].append(o)
    subs = list(
        db.scalars(
            select(WfSubstitution)
            .where(WfSubstitution.store_id == store.id, WfSubstitution.day == day)
            .order_by(WfSubstitution.created_at)
        )
    )
    dia = _Dia(store, day, hoje, now_min, pub, cells, emps, sectors, demands, rules, {}, subs)
    for emp_id in set(cells) | set(punches):
        emp = emps.get(emp_id)
        if emp is None:
            continue
        p = _Pessoa(emp, cells.get(emp_id), punches.get(emp_id, []), occs.get(emp_id, []))
        _situacao(dia, p)
        dia.pessoas[emp_id] = p
    for s in subs:
        p = dia.pessoas.get(s.substitute_id)
        if p is None:
            p = _Pessoa(emps[s.substitute_id], cells.get(s.substitute_id), [], [], "sem_turno", "Cobertura.")
            dia.pessoas[s.substitute_id] = p
        p.stays = _corta(p.stays, s.from_sector_id, s.start_minute, s.end_minute)
        p.stays.append((s.sector_id, s.start_minute, s.end_minute))
    return dia


def _presenca(dia: _Dia, sem: UUID | None = None) -> dict[UUID, list[tuple[int, int]]]:
    out: dict[UUID, list[tuple[int, int]]] = defaultdict(list)
    for emp_id, p in dia.pessoas.items():
        if emp_id == sem:
            continue
        for s, a, b in p.stays:
            out[s].append((a, b))
    return out


def _lacunas(dia: _Dia, presenca: dict[UUID, list[tuple[int, int]]]) -> list[tuple[UUID, int, int, int, int]]:
    """Faixas do dia abaixo do mínimo: (setor, início, fim, exigido, presentes).

    Excesso de gente numa faixa não compensa a falta em outra."""
    out: list[tuple[UUID, int, int, int, int]] = []
    for setor, lista in sorted(wc.demands_for(dia.day, dia.demands).items(), key=lambda x: str(x[0])):
        faixas = [(d.start, d.end, d.min_people) for d in lista]
        estadias = presenca.get(setor, [])
        cortes = sorted({x for a, b, _ in faixas for x in (a, b)} | {x for a, b in estadias for x in (a, b)})
        abertas: list[list[int]] = []
        for a, b in zip(cortes, cortes[1:], strict=False):
            exigido = max((m for s, e, m in faixas if s <= a and b <= e), default=0)
            presentes = sum(1 for s, e in estadias if s <= a and b <= e)
            if exigido == 0 or presentes >= exigido:
                continue
            if abertas and abertas[-1][1] == a and abertas[-1][2:] == [exigido, presentes]:
                abertas[-1][1] = b
            else:
                abertas.append([a, b, exigido, presentes])
        out.extend((setor, a, b, r, p) for a, b, r, p in abertas)
    return out


def _falta_minutos(lacunas: list[tuple[UUID, int, int, int, int]], setor: UUID) -> int:
    return sum((b - a) * (r - p) for s, a, b, r, p in lacunas if s == setor)


def _occ_out(o: WfOccurrence) -> sc.OccurrenceOut:
    return sc.OccurrenceOut(
        id=o.id,
        employee_id=o.employee_id,
        day=o.day,
        kind=o.kind,
        label=ROTULO_OCORRENCIA[o.kind],
        minutes=o.minutes,
        corrected_kind=o.corrected_kind,
        corrected_minute=o.corrected_minute,
        note=o.note,
        decided_at=_aware(o.decided_at),
        superseded=o.superseded,
        supersedes_id=o.supersedes_id,
    )


def _sub_out(dia: _Dia, s: WfSubstitution) -> sc.SubstitutionOut:
    return sc.SubstitutionOut(
        id=s.id,
        day=s.day,
        sector_id=s.sector_id,
        sector_name=dia.sectors.get(s.sector_id, ""),
        start_minute=s.start_minute,
        end_minute=s.end_minute,
        substitute_id=s.substitute_id,
        substitute_name=dia.emps[s.substitute_id].full_name,
        absent_employee_id=s.absent_employee_id,
        kind=s.kind,
        extra_minutes=s.extra_minutes,
        note=s.note,
        created_at=_aware(s.created_at),
    )


def day_view(db: Session, user: User, store_id: UUID, day: date | None) -> sc.DayOut:
    store = get_accessible_store(db, user, store_id)
    dia = _carregar(db, store, day or _hoje(store))
    agora_m = dia.agora_ou_fim()
    gaps = []
    # Sem escala publicada não há o que comparar: nenhuma faixa em risco é inventada.
    for setor, a, b, r, p in _lacunas(dia, _presenca(dia)) if dia.pub else []:
        quando = "passado" if b <= agora_m else "agora" if a <= agora_m else "depois"
        gaps.append(
            sc.DayGap(
                sector_id=setor,
                sector_name=dia.sectors.get(setor, ""),
                start_minute=a,
                end_minute=b,
                required=r,
                present=p,
                when=quando,
            )
        )
    pessoas = sorted(
        (p for p in dia.pessoas.values() if p.cell is not None and p.cell.kind == "turno" or p.punches),
        key=lambda p: ((p.cell.start or 0) if p.cell and p.cell.kind == "turno" else 9999, p.emp.full_name),
    )
    return sc.DayOut(
        store_id=store.id,
        store_name=store.name,
        day=dia.day,
        today=dia.today,
        now_minute=dia.now_min,
        published=dia.pub is not None,
        schedule_id=dia.pub[0].id if dia.pub else None,
        revision=dia.pub[1].number if dia.pub else None,
        tolerance_minutes=dia.tol,
        people=[
            sc.DayPerson(
                employee_id=p.emp.id,
                full_name=p.emp.full_name,
                sector_id=p.cell.sector_id if p.cell else None,
                sector_name=dia.sectors.get(p.cell.sector_id) if p.cell and p.cell.sector_id else None,
                shift_code=p.cell.shift_code if p.cell else None,
                start_minute=p.cell.start if p.cell and p.cell.kind == "turno" else None,
                end_minute=(p.cell.start or 0) + p.cell.span if p.cell and p.cell.kind == "turno" else None,
                status=p.status,
                status_text=p.text,
                late_minutes=p.late,
                early_minutes=p.early,
                punches=[_punch_out(store, x) for x in p.punches],
                occurrences=[_occ_out(o) for o in p.occs],
                needs_decision=p.needs,
            )
            for p in pessoas
        ],
        gaps=gaps,
        substitutions=[_sub_out(dia, s) for s in dia.subs],
    )


# ---------- buscar cobertura e substituição ----------


def _intervalo(start: int, end: int) -> None:
    if end <= start:
        raise ws._violation("O fim precisa ser depois do início.")


def _candidatos(db: Session, dia: _Dia, setor: UUID, ini: int, fim: int) -> list[sc.CoverageCandidate]:
    assert dia.pub is not None
    s, rev = dia.pub
    ctx = ws.context(db, s)
    celulas = [ws.cell_from_json(d) for d in rev.cells]
    base_rep = ctx.report(celulas)
    antes: dict[UUID, set[str]] = defaultdict(set)
    for i in base_rep.issues:
        if i.severity == wr.OBRIGATORIA and i.employee_id is not None:
            antes[i.employee_id].add(i.message)
    lacunas = _lacunas(dia, _presenca(dia))
    out: list[sc.CoverageCandidate] = []
    for emp_id, pessoa in ctx.people.items():
        emp = dia.emps.get(emp_id)
        if (
            emp is None
            or not emp.is_active
            or pessoa.contract_on(dia.day) is None
            or not pessoa.can_cover(setor)
        ):
            continue
        p = dia.pessoas.get(emp_id)
        cel = dia.cells.get(emp_id)
        if cel is not None and cel.kind == "turno":
            if p is None or p.status in ("falta", "entrada_pendente") or cel.sector_id == setor:
                continue
            origem = cel.sector_id
            if not any(s_ == origem and a <= ini and fim <= b for s_, a, b in p.stays):
                continue  # em intervalo ou fora do turno nesse horário
            depois = _presenca(dia, sem=emp_id)
            for s_, a, b in _corta(p.stays, origem, ini, fim):
                depois[s_].append((a, b))
            novas = _lacunas(dia, depois)
            nome_origem = dia.sectors.get(origem, "") if origem else ""
            piora = (
                [x for x in novas if x[0] == origem and x[1] < fim and x[2] > ini]
                if origem is not None and _falta_minutos(novas, origem) > _falta_minutos(lacunas, origem)
                else []
            )
            if piora:
                _, a, b, r, pr = piora[0]
                texto = f"Deixaria {nome_origem} abaixo do mínimo das {wc.hm(a)} às {wc.hm(b)} ({pr} de {r})."
            else:
                texto = f"Está em {nome_origem} e pode ir para lá sem descobrir {nome_origem}."
            out.append(
                sc.CoverageCandidate(
                    employee_id=emp_id,
                    full_name=emp.full_name,
                    kind="remanejar",
                    ok=not piora,
                    text=texto,
                    from_sector_id=origem,
                    from_sector_name=nome_origem,
                )
            )
            continue
        # De folga (ou sem célula no dia): vira uma jornada extra, conferida pelo validador.
        span = fim - ini
        intervalo = 0 if span <= 240 else 15 if span <= 360 else 60
        nova = wc.Cell(emp_id, dia.day, "turno", setor, ini, fim % 1440, intervalo, None, "COB")
        outras = [c for c in celulas if not (c.employee_id == emp_id and c.day == dia.day)]
        rep = ctx.report([*outras, nova])
        novos = [
            i.message
            for i in rep.issues
            if i.severity == wr.OBRIGATORIA and i.employee_id == emp_id and i.message not in antes[emp_id]
        ]
        out.append(
            sc.CoverageCandidate(
                employee_id=emp_id,
                full_name=emp.full_name,
                kind="chamar_de_folga",
                ok=not novos,
                text=" ".join(dict.fromkeys(novos[:3]))
                if novos
                else f"De folga: cobrir soma {_dur(nova.worked)} além da escala (horas adicionais).",
                extra_minutes=nova.worked,
            )
        )
    out.sort(key=lambda c: (not c.ok, c.kind != "remanejar", c.full_name))
    return out


def _dia_para_cobrir(db: Session, user: User, store_id: UUID, day: date) -> _Dia:
    store = get_accessible_store(db, user, store_id)
    if day < _hoje(store):
        raise ws._violation("Só dá para buscar cobertura de hoje em diante.")
    dia = _carregar(db, store, day)
    if dia.pub is None:
        raise ws._violation("Não há escala publicada neste dia.")
    return dia


def candidates(
    db: Session, user: User, store_id: UUID, day: date, sector_id: UUID, start: int, end: int
) -> sc.CandidatesOut:
    _intervalo(start, end)
    dia = _dia_para_cobrir(db, user, store_id, day)
    ws._sector_of_store(db, dia.store.id, sector_id)
    return sc.CandidatesOut(
        day=day,
        sector_id=sector_id,
        sector_name=dia.sectors.get(sector_id, ""),
        start_minute=start,
        end_minute=end,
        candidates=_candidatos(db, dia, sector_id, start, end),
        note="Combine com a pessoa antes de registrar. Horas adicionais seguem o contrato e o banco de "
        "horas; "
        "o cálculo fica para o fechamento.",
    )


def substitute(db: Session, actor: User, store_id: UUID, data: sc.SubstitutionIn) -> WfSubstitution:
    existente = db.scalar(
        select(WfSubstitution).where(
            WfSubstitution.organization_id == actor.organization_id,
            WfSubstitution.client_request_id == data.client_request_id,
        )
    )
    if existente is not None:
        return existente
    _intervalo(data.start_minute, data.end_minute)
    if not data.accepted:
        raise ws._violation("Confirme que a pessoa aceitou cobrir antes de registrar.")
    dia = _dia_para_cobrir(db, actor, store_id, data.day)
    exige_mes_aberto(db, dia.store.id, data.day)
    ws._sector_of_store(db, dia.store.id, data.sector_id)
    if data.absent_employee_id is not None and data.absent_employee_id not in dia.emps:
        raise NotFoundError("Pessoa não encontrada.")
    lacunas = _lacunas(dia, _presenca(dia))
    falta = sum(
        (min(b, data.end_minute) - max(a, data.start_minute)) * (r - p)
        for s, a, b, r, p in lacunas
        if s == data.sector_id and a < data.end_minute and b > data.start_minute
    )
    if falta <= 0:
        raise ws._violation(f"Não há falta de gente em {dia.sectors[data.sector_id]} nesse horário.")
    cand = next(
        (
            c
            for c in _candidatos(db, dia, data.sector_id, data.start_minute, data.end_minute)
            if c.employee_id == data.substitute_id
        ),
        None,
    )
    if cand is None:
        raise ws._violation(
            "Esta pessoa não pode cobrir este horário: sem habilitação no setor, sem vínculo, ausente ou "
            "fora do turno."
        )
    if not cand.ok:
        raise ws._violation(cand.text)
    sub = WfSubstitution(
        organization_id=actor.organization_id,
        store_id=dia.store.id,
        day=data.day,
        sector_id=data.sector_id,
        start_minute=data.start_minute,
        end_minute=data.end_minute,
        substitute_id=data.substitute_id,
        from_sector_id=cand.from_sector_id,
        absent_employee_id=data.absent_employee_id,
        kind=cand.kind,
        extra_minutes=cand.extra_minutes,
        accepted=True,
        note=data.note,
        created_by=actor.id,
        created_at=agora(),
        client_request_id=data.client_request_id,
    )
    db.add(sub)
    db.flush()
    base._audit(
        db,
        actor,
        "wf.substitution.created",
        "wf_substitution",
        sub.id,
        kind=sub.kind,
        minutes=sub.extra_minutes,
    )
    db.commit()
    return sub


def substitution_view(db: Session, user: User, sub: WfSubstitution) -> sc.SubstitutionOut:
    store = get_accessible_store(db, user, sub.store_id)
    return _sub_out(_carregar(db, store, sub.day), sub)


# ---------- ocorrências (PON-03) ----------


def _grupo(kind: str, corrected_kind: str | None) -> str:
    if kind in FALTAS:
        return "falta"
    if kind == "correcao_ponto":
        return f"correcao:{corrected_kind}"
    return kind


def decide(db: Session, actor: User, store_id: UUID, data: sc.OccurrenceIn) -> WfOccurrence:
    store = get_accessible_store(db, actor, store_id)
    existente = db.scalar(
        select(WfOccurrence).where(
            WfOccurrence.organization_id == actor.organization_id,
            WfOccurrence.client_request_id == data.client_request_id,
        )
    )
    if existente is not None:
        return existente
    emp = db.get(WfEmployee, data.employee_id)
    if emp is None or emp.organization_id != actor.organization_id or emp.store_id != store.id:
        raise NotFoundError("Pessoa não encontrada.")
    exige_mes_aberto(db, store.id, data.day)
    if data.day > _hoje(store):
        raise ws._violation("Não dá para registrar ocorrência de um dia que ainda não chegou.")
    if data.kind in ("atraso", "saida_antecipada") and data.minutes is None:
        raise ws._violation("Informe quantos minutos.")
    if data.kind == "correcao_ponto" and (data.corrected_kind is None or data.corrected_minute is None):
        raise ws._violation("Informe qual marcação e o horário correto.")
    if data.kind == "falta_justificada" and not data.note:
        raise ws._violation("Informe a justificativa da falta.")
    dia = _carregar(db, store, data.day)
    cel = dia.cells.get(emp.id)
    tem_marcacao = emp.id in dia.pessoas and bool(dia.pessoas[emp.id].punches)
    if (cel is None or cel.kind != "turno") and not tem_marcacao:
        raise ws._violation("Esta pessoa não tem turno publicado nem marcação neste dia.")

    grupo = _grupo(data.kind, data.corrected_kind)
    atuais = list(
        db.scalars(
            select(WfOccurrence).where(
                WfOccurrence.employee_id == emp.id,
                WfOccurrence.day == data.day,
                WfOccurrence.superseded.is_(False),
            )
        )
    )
    anterior: WfOccurrence | None = None
    if data.supersedes_id is not None:
        anterior = next((o for o in atuais if o.id == data.supersedes_id), None)
        if anterior is None:
            raise ConflictError("A decisão que você quer alterar já foi alterada. Recarregue a tela.")
    mesmo = [o for o in atuais if _grupo(o.kind, o.corrected_kind) == grupo and o is not anterior]
    if mesmo:
        raise ConflictError(
            f'Já existe a decisão "{ROTULO_OCORRENCIA[mesmo[0].kind]}" para esta pessoa neste dia. '
            "Use Alterar decisão."
        )
    if anterior is not None:
        anterior.superseded = True
    occ = WfOccurrence(
        organization_id=actor.organization_id,
        store_id=store.id,
        employee_id=emp.id,
        day=data.day,
        kind=data.kind,
        minutes=data.minutes if data.kind in ("atraso", "saida_antecipada") else None,
        corrected_kind=data.corrected_kind if data.kind == "correcao_ponto" else None,
        corrected_minute=data.corrected_minute if data.kind == "correcao_ponto" else None,
        note=data.note,
        decided_by=actor.id,
        decided_at=agora(),
        supersedes_id=anterior.id if anterior else None,
        superseded=False,
        client_request_id=data.client_request_id,
    )
    db.add(occ)
    db.flush()
    base._audit(
        db,
        actor,
        "wf.occurrence.decided",
        "wf_occurrence",
        occ.id,
        kind=occ.kind,
        replaces=anterior is not None,
    )
    db.commit()
    return occ


def occurrences(db: Session, user: User, store_id: UUID, ini: date, fim: date) -> sc.OccurrencesOut:
    store = get_accessible_store(db, user, store_id)
    hoje = _hoje(store)
    fim = min(fim, hoje)
    if fim < ini:
        raise ws._violation("O período termina antes de começar (ou começa depois de hoje).")
    if (fim - ini).days + 1 > MAX_DIAS_LISTA:
        raise ws._violation(f"Escolha no máximo {MAX_DIAS_LISTA} dias.")
    pendentes: list[sc.PendingItem] = []
    textos = {
        "sem_entrada": "Sem marcação de entrada",
        "atraso": "Entrou depois do início",
        "saida_antecipada": "Saiu antes do fim",
    }
    for d in wc.periodo(ini, fim):
        dia = _carregar(db, store, d)
        for p in dia.pessoas.values():
            for n in p.needs:
                minutos = p.late if n == "atraso" else p.early if n == "saida_antecipada" else None
                pendentes.append(
                    sc.PendingItem(
                        employee_id=p.emp.id,
                        full_name=p.emp.full_name,
                        day=d,
                        reason=n,
                        text=textos[n] + (f" ({_dur(minutos)})" if minutos else "") + ".",
                        minutes=minutos,
                    )
                )
    decisoes = list(
        db.scalars(
            select(WfOccurrence)
            .where(WfOccurrence.store_id == store.id, WfOccurrence.day >= ini, WfOccurrence.day <= fim)
            .order_by(WfOccurrence.decided_at.desc())
        )
    )
    nomes = {
        str(e.id): e.full_name for e in db.scalars(select(WfEmployee).where(WfEmployee.store_id == store.id))
    }
    pendentes.sort(key=lambda x: (x.day, x.full_name), reverse=False)
    return sc.OccurrencesOut(pending=pendentes, decisions=[_occ_out(o) for o in decisoes], names=nomes)


def occurrence_view(o: WfOccurrence) -> sc.OccurrenceOut:
    return _occ_out(o)


def punch_view(db: Session, p: WfPunch) -> sc.PunchOut:
    store = db.get(Store, p.store_id)
    assert store is not None
    return _punch_out(store, p)
