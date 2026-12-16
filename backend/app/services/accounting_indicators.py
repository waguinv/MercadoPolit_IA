"""Indicadores da folha no painel da Contabilidade (etapa 7.3).

Por loja: o mês escolhido e a tendência dos 6 meses até ele. Mês com o ponto fechado usa os números da versão
fechada (os mesmos da planilha entregue); o mês escolhido, se ainda aberto, é apurado na hora e aparece como
parcial; meses anteriores sem fechamento aparecem como "não fechado", sem número (não se mistura parcial com
fechado na tendência). Só quantidades: nenhuma pessoa é nomeada e nada de valores em dinheiro.
"""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import Store
from app.models.user import User
from app.models.workforce import WfMonthClosing
from app.schemas import accounting as sc
from app.services import workforce_attendance as att
from app.services import workforce_timesheet as ts
from app.services.accounting import _anterior, _mes, _txt

MESES_TENDENCIA = 6
CAMPOS = [c for c in sc.PayrollTotals.model_fields if c not in ("people", "people_pending")]
NOTAS = [
    "Mês fechado usa os números da versão fechada do ponto; mês aberto é parcial e pode mudar.",
    "Além do previsto (dia normal) e em folga ou feriado são as horas apuradas no ponto; a rubrica de "
    "cada uma (50%, 100%...) é definida com a contabilidade nos códigos do Domínio.",
    "Só quantidades: a contabilidade calcula os valores da folha.",
]


def _de_pessoas(linhas: list[dict]) -> sc.PayrollTotals:
    t = sc.PayrollTotals(people=len(linhas))
    for p in linhas:
        for c in CAMPOS:
            setattr(t, c, getattr(t, c) + int(p.get(c, 0) or 0))
        if int(p.get("pending", 0) or 0):
            t.people_pending += 1
    t.pending_days = sum(int(p.get("pending", 0) or 0) for p in linhas)
    return t


def _soma(alvo: sc.PayrollTotals, t: sc.PayrollTotals) -> None:
    for c in sc.PayrollTotals.model_fields:
        setattr(alvo, c, getattr(alvo, c) + getattr(t, c))


def _fechado(db: Session, store_id, mes: date) -> WfMonthClosing | None:
    ultimo = db.scalar(
        select(WfMonthClosing)
        .where(WfMonthClosing.store_id == store_id, WfMonthClosing.month == mes)
        .order_by(WfMonthClosing.version.desc())
        .limit(1)
    )
    return ultimo if ultimo is not None and ultimo.state == "fechado" else None


def _mes_loja(db: Session, store: Store, mes: date, ao_vivo: bool) -> sc.PayrollMonth:
    texto = _txt(mes)
    fech = _fechado(db, store.id, mes)
    if fech is not None:
        return sc.PayrollMonth(
            month=texto, state="fechado", version=fech.version, totals=_de_pessoas(fech.totals)
        )
    if mes > att._hoje(store).replace(day=1):
        return sc.PayrollMonth(month=texto, state="nao_iniciado")
    if not ao_vivo:
        return sc.PayrollMonth(month=texto, state="aberto")
    resumo = ts._resumo(db, store, texto)[0]
    linhas = [p.totals.model_dump() for p in resumo.people]
    return sc.PayrollMonth(month=texto, state="aberto", totals=_de_pessoas(linhas))


def payroll(db: Session, user: User, texto: str | None) -> sc.PayrollIndicatorsOut:
    lojas_q = select(Store).where(Store.organization_id == user.organization_id, Store.is_active.is_(True))
    if user.store_id is not None:
        lojas_q = lojas_q.where(Store.id == user.store_id)
    lojas = list(db.scalars(lojas_q.order_by(Store.name)))
    if texto:
        mes = _mes(texto)
    else:
        hoje = min((att._hoje(s) for s in lojas), default=date.today())
        mes = hoje.replace(day=1)
    meses = [mes]
    while len(meses) < MESES_TENDENCIA:
        meses.insert(0, _anterior(meses[0]))
    fim_mes = date.fromordinal(mes.replace(day=28).toordinal() + 4).replace(day=1)

    saida: list[sc.PayrollStore] = []
    total = sc.PayrollTotals()
    estados: set[str] = set()
    for loja in lojas:
        atual = _mes_loja(db, loja, mes, ao_vivo=True)
        tendencia = [_mes_loja(db, loja, m, ao_vivo=False) for m in meses[:-1]] + [atual]
        pedidos = ts.pedidos_pendentes(db, loja.id, mes, fim_mes - timedelta(days=1))
        if atual.totals is not None:
            _soma(total, atual.totals)
        estados.add(atual.state)
        saida.append(sc.PayrollStore(
            store_id=loja.id, store_name=loja.name, current=atual, trend=tendencia,
            adjustments_pending=pedidos,
        ))
    estado_total = (
        "fechado" if estados == {"fechado"} else "nao_iniciado" if estados <= {"nao_iniciado"} else "aberto"
    )
    return sc.PayrollIndicatorsOut(
        month=_txt(mes),
        stores=saida,
        total=sc.PayrollMonth(
            month=_txt(mes),
            state=estado_total,
            totals=total if any(s.current.totals for s in saida) else None,
        ),
        notes=NOTAS,
    )
