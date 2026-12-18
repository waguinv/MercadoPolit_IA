"""Validador da escala (etapas 6.2 e 6.3): única fonte de verdade sobre as regras de uma escala inteira.

Funções puras, sem banco nem tela: o mesmo código serve à grade manual, ao motor de geração
e à publicação. O histórico de antes do período (dias trabalhados, folgas e domingos) entra nas contas
de dias seguidos, descanso entre jornadas e domingos; sem ele, a escala pode ser simulada mas não publicada.
Tempo numa linha única em minutos desde 00:00 do primeiro dia do período; intervalos com início incluído e fim
excluído; o turno que passa da meia-noite pertence ao dia em que começou.

O validador aponta conflitos; não certifica conformidade com a lei.
"""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from app.services import workforce_rules as wr

OBRIGATORIA = wr.OBRIGATORIA
ALERTA = wr.ALERTA
DIAS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")
DIAS_POR_REGIME = {"5x2": 5, "6x1": 6}
DESCANSO = ("folga", "compensa")  # dias de descanso marcados na grade
_ROTULO_AFASTAMENTO = {
    "ferias": "férias",
    "ferias_adiantadas": "férias adiantadas",
    "atestado": "atestado médico",
    "licenca": "licença",
    "outro": "afastamento",
}


@dataclass
class Contract:
    starts_on: date
    ends_on: date | None
    regime: str
    weekly_minutes: int


@dataclass
class Person:
    id: UUID
    sector_id: UUID
    skills: set[UUID]
    contracts: list[Contract]
    leave: dict[date, str] = field(default_factory=dict)  # dia -> tipo de afastamento (férias, atestado...)
    # Combinado fixo: turno (id e código) e dia da semana de folga (0 = segunda ... 6 = domingo).
    fixed_shift_id: UUID | None = None
    fixed_shift_code: str | None = None
    fixed_day_off: int | None = None
    # Banco de folgas de feriado: cada feriado trabalhado antes do período com a folga ainda não tirada.
    holiday_bank: list[date] = field(default_factory=list)
    fixed_day_off_2: int | None = None  # segunda folga fixa (opcional)

    def folgas_fixas(self) -> set[int]:
        """Dias da semana de folga fixa (0 = segunda ... 6 = domingo)."""
        return {d for d in (self.fixed_day_off, self.fixed_day_off_2) if d is not None}

    def contract_on(self, day: date) -> Contract | None:
        for c in self.contracts:
            if c.starts_on <= day and (c.ends_on is None or c.ends_on >= day):
                return c
        return None

    def can_cover(self, sector_id: UUID | None) -> bool:
        return sector_id is not None and (sector_id == self.sector_id or sector_id in self.skills)


@dataclass
class Cell:
    employee_id: UUID
    day: date
    kind: str  # "turno" | "folga" | "compensa" (folga do feriado trabalhado) | "afastamento"
    sector_id: UUID | None = None
    start: int | None = None
    end: int | None = None
    break_minutes: int = 0
    break_start: int | None = None
    shift_code: str | None = None
    approved: bool = False  # folga de feriado ("compensa") aprovada pelo gerente

    @property
    def span(self) -> int:
        return (self.end - self.start) % 1440 or 1440  # type: ignore[operator]

    @property
    def worked(self) -> int:
        return self.span - self.break_minutes

    def break_offset(self) -> int:
        """Minutos do início do turno até o intervalo. Sem horário marcado, fica no meio do turno."""
        if self.break_start is not None:
            return (self.break_start - self.start) % 1440  # type: ignore[operator]
        return (self.span - self.break_minutes) // 2


@dataclass
class Demand:
    sector_id: UUID
    weekdays: int  # bit 0 = segunda ... bit 6 = domingo
    on_date: date | None
    start: int
    end: int  # > start; 1440 = fim do dia
    min_people: int


@dataclass
class Issue:
    rule: str
    severity: str
    message: str
    employee_id: UUID | None = None
    day: date | None = None
    sector_id: UUID | None = None


@dataclass
class Gap:
    sector_id: UUID
    day: date
    start: int  # minuto do dia
    end: int
    required: int
    scheduled: int

    @property
    def minutes(self) -> int:
        return (self.end - self.start) * (self.required - self.scheduled)


@dataclass
class SectorCoverage:
    sector_id: UUID
    required_minutes: int = 0
    covered_minutes: int = 0

    @property
    def percent(self) -> float | None:
        return (
            None
            if self.required_minutes == 0
            else round(100 * self.covered_minutes / self.required_minutes, 1)
        )


@dataclass
class Summary:
    employee_id: UUID
    worked_days: int = 0
    off_days: int = 0
    empty_days: int = 0
    worked_minutes: int = 0
    sundays_worked: int = 0
    sundays_off: int = 0
    leave_days: int = 0
    holiday_off_days: int = 0  # feriados em que não trabalha (não contam como folga da semana)
    bank_days: int = 0  # folgas de feriado a tirar no fim do período (banco)


@dataclass
class Report:
    issues: list[Issue] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    coverage: list[SectorCoverage] = field(default_factory=list)
    summaries: list[Summary] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def blocking(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == OBRIGATORIA]


def dm(d: date) -> str:
    return d.strftime("%d/%m")


def hm(minute: int) -> str:
    minute %= 1440
    return f"{minute // 60:02d}:{minute % 60:02d}"


def periodo(days_from: date, days_to: date) -> list[date]:
    return [days_from + timedelta(days=i) for i in range((days_to - days_from).days + 1)]


def history_window(rules: dict[str, Any]) -> int:
    """Dias antes do período que precisam ser conhecidos (dias seguidos, descanso e domingos)."""
    dias = max(1, int(rules["dias_seguidos_max"]))
    if rules["domingo_folga_quinzenal"] or rules["domingo_folga_nao_seguida"]:
        dias = max(dias, 7)
    n = int(rules["domingo_folga_a_cada_semanas"])
    if n > 1:
        dias = max(dias, 7 * (n - 1))
    return dias


# ---------- célula ----------


def check_cell(
    person: Person,
    cell: Cell,
    rules: dict[str, Any],
    holidays: dict[date, str],
    day_limits: dict[date, tuple[int, str]],
) -> list[Issue]:
    """Regras que dependem só da célula: vínculo, habilitação, turno, feriado e saída máxima na data."""
    out: list[Issue] = []

    def add(rule: str, sev: str, msg: str) -> None:
        out.append(Issue(rule, sev, msg, person.id, cell.day, cell.sector_id))

    if person.contract_on(cell.day) is None:
        add("sem_vinculo", OBRIGATORIA, f"{dm(cell.day)}: sem vínculo em vigor nesta data.")
        return out
    if cell.kind != "turno":
        return out
    if not person.can_cover(cell.sector_id):
        add("habilitacao", OBRIGATORIA, f"{dm(cell.day)}: a pessoa não está habilitada neste setor.")
    try:
        chk = wr.check_shift(cell.start, cell.end, cell.break_minutes, rules, cell.break_start)  # type: ignore[arg-type]
        for p in chk.problems:
            add(p.rule, p.severity, f"{dm(cell.day)}: {p.message}")
    except wr.RuleValueError as exc:
        add("turno", OBRIGATORIA, f"{dm(cell.day)}: {exc}")
    if cell.day in holidays and rules["feriado_exige_autorizacao"]:
        add(
            "feriado_exige_autorizacao",
            OBRIGATORIA,
            f"{dm(cell.day)} é feriado ({holidays[cell.day]}): trabalho no comércio só com autorização em "
            "convenção coletiva (Lei 10.101/2000, art. 6º-A).",
        )
    if cell.day in day_limits:
        limite, motivo = day_limits[cell.day]
        if cell.start + cell.span > limite:  # type: ignore[operator]
            add(
                "saida_maxima_data",
                OBRIGATORIA,
                f"{dm(cell.day)}: a saída vai até {hm(limite)} ({motivo}); este turno sai às "
                f"{hm(cell.start + cell.span)}.",  # type: ignore[operator]
            )
    return out


# ---------- validação do período ----------


def validate(
    starts_on: date,
    ends_on: date,
    week_start: int,
    people: list[Person],
    cells: list[Cell],
    demands: list[Demand],
    holidays: dict[date, str],
    day_limits: dict[date, tuple[int, str]],
    rules_on: Callable[[date], dict[str, Any]],
    history: list[Cell] | None = None,
) -> Report:
    """Confere o período. `history` traz turnos e folgas de antes do início; `None` = histórico não carregado
    (conta a partir do primeiro dia e só avisa); lista = conferir e exigir os dias que faltarem."""
    days = periodo(starts_on, ends_on)
    janela = history_window(rules_on(starts_on))
    hist_days = periodo(starts_on - timedelta(days=janela), starts_on - timedelta(days=1))
    index = {d: i - janela for i, d in enumerate(hist_days + days)}
    report = Report()
    by_person: dict[UUID, dict[date, Cell]] = defaultdict(dict)
    for c in cells:
        if starts_on <= c.day <= ends_on:
            by_person[c.employee_id][c.day] = c
    hist_by_person: dict[UUID, dict[date, Cell]] = defaultdict(dict)
    for c in history or []:
        if c.day in index and c.day < starts_on:
            hist_by_person[c.employee_id][c.day] = c
    people_by_id = {p.id: p for p in people}

    for person in people:
        grid = by_person.get(person.id, {})
        hist = hist_by_person.get(person.id, {})
        if history is not None:
            _missing_history(report, person, hist, hist_days, starts_on)
        report.summaries.append(
            _person(
                report,
                person,
                {**hist, **grid},
                days,
                hist_days + days,
                index,
                week_start,
                holidays,
                day_limits,
                rules_on,
            )
        )

    _coverage(report, days, {d: index[d] for d in days}, by_person, people_by_id, demands)

    if history is None:
        report.notes.append(
            "Histórico de antes do período não carregado: dias seguidos, descanso e domingos contam a partir "
            "do primeiro dia."
        )
    if starts_on.weekday() != week_start or (ends_on.weekday() + 1) % 7 != week_start:
        report.notes.append(
            f"As semanas da escala começam na {DIAS[week_start]}; semanas incompletas nas pontas do período "
            "não "
            "entram na conta de dias de trabalho e de carga semanal."
        )
    return report


_DIA_SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def _missing_history(
    report: Report, person: Person, hist: dict[date, Cell], hist_days: list[date], starts_on: date
) -> None:
    faltam = [
        d for d in hist_days if d not in hist and d not in person.leave and person.contract_on(d) is not None
    ]
    if faltam:
        report.issues.append(
            Issue(
                "historico_incompleto",
                OBRIGATORIA,
                f"Faltam {len(faltam)} dia(s) do histórico antes de {dm(starts_on)} ("
                + ", ".join(dm(d) for d in faltam[:4])
                + ("…" if len(faltam) > 4 else "")
                + "): sem eles não dá para conferir dias seguidos, descanso e domingos.",
                person.id,
                faltam[0],
            )
        )


def _person(
    report: Report,
    person: Person,
    grid: dict[date, Cell],
    days: list[date],
    ext_days: list[date],
    index: dict[date, int],
    week_start: int,
    holidays: dict[date, str],
    day_limits: dict[date, tuple[int, str]],
    rules_on: Callable[[date], dict[str, Any]],
) -> Summary:
    s = Summary(person.id)
    issues = report.issues

    def add(rule: str, sev: str, msg: str, day: date | None = None) -> None:
        issues.append(Issue(rule, sev, msg, person.id, day))

    # Afastamento (férias, atestado...): o dia conta como ausência; turno marcado nele bloqueia.
    grid = dict(grid)
    for d in ext_days:
        if d not in person.leave:
            continue
        cell = grid.get(d)
        if cell is not None and cell.kind == "turno":
            if d >= days[0]:
                add(
                    "afastamento",
                    OBRIGATORIA,
                    f"{dm(d)}: a pessoa está de {_ROTULO_AFASTAMENTO.get(person.leave[d], 'afastamento')} "
                    "e não pode ser escalada.",
                    d,
                )
        else:
            grid[d] = Cell(person.id, d, "afastamento")

    empty: list[date] = []
    for d in days:
        cell = grid.get(d)
        if cell is None:
            if person.contract_on(d) is not None:
                empty.append(d)
            continue
        if cell.kind != "afastamento":
            issues.extend(check_cell(person, cell, rules_on(d), holidays, day_limits))
        if cell.kind == "turno":
            s.worked_days += 1
            s.worked_minutes += cell.worked
        elif cell.kind == "afastamento":
            s.leave_days += 1
        elif d in holidays:
            s.holiday_off_days += 1
        else:
            s.off_days += 1
        if d.weekday() == 6:
            if cell.kind == "turno":
                s.sundays_worked += 1
            else:
                s.sundays_off += 1
    s.empty_days = len(empty)
    # Combinado fixo da pessoa: preferência da loja, alerta (o gestor pode abrir exceção).
    fixas = person.folgas_fixas()
    em_folga_fixa = [
        d for d in days
        if d.weekday() in fixas and grid.get(d) is not None and grid[d].kind == "turno"
    ]
    if em_folga_fixa:
        nomes = " e ".join(_DIA_SEMANA[i] for i in sorted({d.weekday() for d in em_folga_fixa}))
        add(
            "combinado_folga_fixa",
            ALERTA,
            f"Trabalha no dia da folga fixa ({nomes}): " + ", ".join(dm(d) for d in em_folga_fixa[:6]),
            em_folga_fixa[0],
        )
    fora_do_turno = [
        d for d in days
        if person.fixed_shift_code and grid.get(d) is not None and grid[d].kind == "turno"
        and grid[d].shift_code != person.fixed_shift_code
    ]
    if fora_do_turno:
        add(
            "combinado_turno_fixo",
            ALERTA,
            f"Fora do turno fixo {person.fixed_shift_code}: " + ", ".join(dm(d) for d in fora_do_turno[:6]),
            fora_do_turno[0],
        )
    if empty:
        add(
            "dia_sem_definicao",
            OBRIGATORIA,
            f"{len(empty)} dia(s) sem turno nem folga: "
            + ", ".join(dm(d) for d in empty[:6])
            + ("…" if len(empty) > 6 else ""),
            empty[0],
        )

    inicio = days[0]
    worked = [grid[d] for d in ext_days if d in grid and grid[d].kind == "turno"]

    # Descanso entre jornadas (CLT art. 66): do fim de um turno ao início do seguinte, pela linha do tempo.
    for prev, nxt in zip(worked, worked[1:], strict=False):
        fim = index[prev.day] * 1440 + prev.start + prev.span  # type: ignore[operator]
        comeco = index[nxt.day] * 1440 + nxt.start  # type: ignore[operator]
        minimo = rules_on(nxt.day)["descanso_entre_jornadas_min"]
        if nxt.day >= days[0] and comeco - fim < minimo:
            add(
                "descanso_entre_jornadas_min",
                OBRIGATORIA,
                f"{dm(nxt.day)}: descanso de {wr.hhmm(max(comeco - fim, 0))} desde a saída de {dm(prev.day)} "
                f"às {hm(prev.start + prev.span)}; o mínimo é {wr.hhmm(minimo)}.",  # type: ignore[operator]
                nxt.day,
            )

    # Dias seguidos sem folga (CLT art. 67).
    seguidos = 0
    for d in ext_days:
        cell = grid.get(d)
        seguidos = seguidos + 1 if cell is not None and cell.kind == "turno" else 0
        maximo = rules_on(d)["dias_seguidos_max"]
        if d >= inicio and (seguidos == maximo + 1 or (d == inicio and seguidos > maximo)):
            add(
                "dias_seguidos_max",
                OBRIGATORIA,
                f"{dm(d)}: {seguidos} dias seguidos de trabalho; o máximo é {maximo} sem folga.",
                d,
            )

    # Combinado da loja: duas folgas em dias seguidos (ex.: quarta e quinta) não podem.
    for ontem, d in zip(ext_days, ext_days[1:], strict=False):
        a, b = grid.get(ontem), grid.get(d)
        if (
            d >= inicio
            and a is not None
            and b is not None
            and a.kind in DESCANSO
            and b.kind in DESCANSO
            and ontem not in holidays
            and d not in holidays
            and rules_on(d)["folgas_nao_seguidas"]
        ):
            add(
                "folgas_nao_seguidas",
                wr.BY_KEY["folgas_nao_seguidas"].severity,
                f"Folgas em dias seguidos: {DIAS[ontem.weekday()]} {dm(ontem)} e "
                f"{DIAS[d.weekday()]} {dm(d)}.",
                d,
            )

    # Semanas completas: dias de trabalho do regime e carga semanal do vínculo.
    for semana in _weeks(days, week_start):
        contrato = person.contract_on(semana[0])
        if contrato is None or person.contract_on(semana[-1]) is None:
            continue
        cels = [grid.get(d) for d in semana]
        trabalhados = [c for c in cels if c is not None and c.kind == "turno"]
        dias_regime = DIAS_POR_REGIME.get(contrato.regime, 6)
        rotulo = f"semana de {dm(semana[0])} a {dm(semana[-1])}"
        if len(trabalhados) > dias_regime:
            add(
                "regime",
                OBRIGATORIA,
                f"Na {rotulo}: {len(trabalhados)} dias de trabalho; no {contrato.regime} são no máximo "
                f"{dias_regime}.",
                semana[0],
            )
        minutos = sum(c.worked for c in trabalhados)
        # Feriado sem trabalho e folga de feriado não são folga da semana: tiram um dia da carga.
        dias_fora = sum(
            1
            for d, c in zip(semana, cels, strict=True)
            if c is not None and ((c.kind == "folga" and d in holidays) or c.kind == "compensa")
        )
        carga = contrato.weekly_minutes - dias_fora * (contrato.weekly_minutes // dias_regime)
        if dias_fora and len(trabalhados) > dias_regime - dias_fora:
            add(
                "feriado_conta_como_folga",
                ALERTA,
                f"Na {rotulo}: {len(trabalhados)} dias de trabalho; com feriado ou folga de feriado na "
                f"semana seriam {dias_regime - dias_fora}, para o feriado não tomar o lugar de uma folga.",
                semana[0],
            )
        if minutos > carga:
            add(
                "carga_semanal",
                ALERTA,
                f"Na {rotulo}: {wr.hhmm(minutos)} de trabalho, {wr.hhmm(minutos - carga)} "
                f"além da carga de {wr.hhmm(carga)} da semana (horas extras).",
                semana[0],
            )
        elif (
            minutos < carga
            and all(c is not None for c in cels)
            and not any(c.kind == "afastamento" for c in cels if c is not None)
        ):
            add(
                "carga_semanal",
                ALERTA,
                f"Na {rotulo}: {wr.hhmm(minutos)} de trabalho, abaixo da carga de "
                f"{wr.hhmm(carga)} da semana.",
                semana[0],
            )

    # Banco de folgas de feriado: cada folga de feriado precisa de um feriado trabalhado antes (fila: a mais
    # antiga sai primeiro); folga devida há mais dias que o aviso da loja vira alerta.
    # Combinados opcionais da loja: só de segunda a sexta e só a partir da semana seguinte à do feriado.
    devidas = list(person.holiday_bank)
    sem_saldo: list[date] = []
    fim_de_semana: list[date] = []
    mesma_semana: list[date] = []
    cedo_demais: list[date] = []
    sem_aprovacao: list[date] = []
    for d in days:
        cell = grid.get(d)
        if cell is None:
            continue
        if cell.kind == "turno" and d in holidays:
            devidas.append(d)
        elif cell.kind == "compensa":
            regras = rules_on(d)
            if regras["folga_feriado_dias_uteis"] and d.weekday() >= 5:
                fim_de_semana.append(d)
            if regras["folga_feriado_exige_aprovacao"] and not cell.approved:
                sem_aprovacao.append(d)
            prontas = devidas
            if regras["folga_feriado_semana_seguinte"]:
                prontas = [h for h in prontas if semana_n(h, week_start) < semana_n(d, week_start)]
            na_semana = bool(prontas)
            minimo = regras["folga_feriado_dias_minimos"]
            if minimo:
                prontas = [h for h in prontas if (d - h).days >= minimo]
            if prontas:
                devidas.remove(prontas[0])
            elif not devidas:
                sem_saldo.append(d)
            elif na_semana:
                cedo_demais.append(d)
            else:
                mesma_semana.append(d)
    if fim_de_semana:
        add(
            "folga_feriado_dias_uteis",
            OBRIGATORIA,
            "Folga do feriado no fim de semana (a loja só aceita de segunda a sexta): "
            + ", ".join(f"{DIAS[d.weekday()]} {dm(d)}" for d in fim_de_semana[:6]),
            fim_de_semana[0],
        )
    if mesma_semana:
        add(
            "folga_feriado_semana_seguinte",
            OBRIGATORIA,
            "Folga do feriado na mesma semana do feriado (só a partir da semana seguinte): "
            + ", ".join(dm(d) for d in mesma_semana[:6]),
            mesma_semana[0],
        )
    if cedo_demais:
        minimo = rules_on(cedo_demais[0])["folga_feriado_dias_minimos"]
        add(
            "folga_feriado_dias_minimos",
            OBRIGATORIA,
            f"Folga do feriado antes de {minimo} dias do feriado: "
            + ", ".join(dm(d) for d in cedo_demais[:6]),
            cedo_demais[0],
        )
    if sem_aprovacao:
        add(
            "folga_feriado_exige_aprovacao",
            OBRIGATORIA,
            "Folga do feriado aguardando aprovação do gerente: "
            + ", ".join(dm(d) for d in sem_aprovacao[:6]),
            sem_aprovacao[0],
        )
    if sem_saldo:
        add(
            "folga_feriado_sem_saldo",
            OBRIGATORIA,
            "Folga de feriado sem feriado trabalhado no banco: " + ", ".join(dm(d) for d in sem_saldo[:6]),
            sem_saldo[0],
        )
    s.bank_days = len(devidas)
    aviso = rules_on(days[-1])["folga_feriado_aviso_dias"]
    atrasadas = [d for d in devidas if (days[-1] - d).days > aviso]
    if atrasadas:
        add(
            "folga_feriado_aviso_dias",
            ALERTA,
            f"Folga do feriado trabalhado em {', '.join(dm(d) for d in atrasadas[:4])} ainda não tirada "
            f"(mais de {aviso} dias).",
            days[-1],
        )

    # Domingos: revezamento quinzenal (CLT art. 386) e 1 folga a cada N semanas (Lei 10.101/2000).
    domingos = [(d, grid[d].kind == "turno") for d in ext_days if d.weekday() == 6 and d in grid]
    for (d1, t1), (d2, t2) in zip(domingos, domingos[1:], strict=False):
        if d2 >= inicio and t1 and t2 and (d2 - d1).days == 7 and rules_on(d2)["domingo_folga_quinzenal"]:
            add(
                "domingo_folga_quinzenal",
                OBRIGATORIA,
                f"Trabalha nos domingos {dm(d1)} e {dm(d2)}: os domingos de folga precisam ser alternados.",
                d2,
            )
    # Combinado da loja: dois domingos seguidos de folga (férias e afastamentos não contam como folga).
    folgas_dom = [d for d in ext_days if d.weekday() == 6 and d in grid and grid[d].kind in DESCANSO]
    for d1, d2 in zip(folgas_dom, folgas_dom[1:], strict=False):
        if (
            d2 >= inicio
            and (d2 - d1).days == 7
            and rules_on(d2)["domingo_folga_nao_seguida"]
            and 6 not in fixas  # quem tem folga fixa no domingo (acordo com a empresa) fica fora da regra
        ):
            add(
                "domingo_folga_nao_seguida",
                OBRIGATORIA,
                f"Folga nos domingos {dm(d1)} e {dm(d2)}: a loja não aceita dois domingos seguidos de folga.",
                d2,
            )
    for i in range(len(domingos)):
        n = rules_on(domingos[i][0])["domingo_folga_a_cada_semanas"]
        janela = domingos[i : i + n]
        if (
            len(janela) == n
            and janela[-1][0] >= inicio
            and (janela[-1][0] - janela[0][0]).days == 7 * (n - 1)
            and all(t for _, t in janela)
        ):
            add(
                "domingo_folga_a_cada_semanas",
                OBRIGATORIA,
                f"Trabalha {n} domingos seguidos ({dm(janela[0][0])} a {dm(janela[-1][0])}): precisa de "
                f"1 domingo de folga a cada {n} semanas.",
                janela[-1][0],
            )
    return s


def semana_n(d: date, week_start: int) -> int:
    """Número da semana de d (a semana começa em week_start, 0 = segunda), para comparar semanas."""
    return (d.toordinal() - 1 - week_start) // 7


def _weeks(days: list[date], week_start: int) -> list[list[date]]:
    """Semanas completas do período, começando no dia da semana de referência."""
    out: list[list[date]] = []
    for i, d in enumerate(days):
        if d.weekday() == week_start and i + 7 <= len(days):
            out.append(days[i : i + 7])
    return out


# ---------- cobertura por faixa ----------


def demands_for(day: date, demands: list[Demand]) -> dict[UUID, list[Demand]]:
    """Faixas que valem na data, por setor: as cadastradas para a data substituem as do dia da semana."""
    by_date: dict[UUID, list[Demand]] = defaultdict(list)
    by_week: dict[UUID, list[Demand]] = defaultdict(list)
    for dmd in demands:
        if dmd.on_date == day:
            by_date[dmd.sector_id].append(dmd)
        elif dmd.on_date is None and dmd.weekdays & (1 << day.weekday()):
            by_week[dmd.sector_id].append(dmd)
    return {s: by_date.get(s) or by_week.get(s, []) for s in set(by_date) | set(by_week)}


def _coverage(
    report: Report,
    days: list[date],
    index: dict[date, int],
    by_person: dict[UUID, dict[date, Cell]],
    people: dict[UUID, Person],
    demands: list[Demand],
) -> None:
    # Exigência: (início, fim, mínimo) na linha do tempo, por setor.
    required: dict[UUID, list[tuple[int, int, int]]] = defaultdict(list)
    for d in days:
        base = index[d] * 1440
        for sector_id, lista in demands_for(d, demands).items():
            for dmd in lista:
                required[sector_id].append((base + dmd.start, base + dmd.end, dmd.min_people))
    # Presença: quem está no setor, fora do intervalo. Só conta quem está habilitado e com vínculo.
    presence: dict[UUID, list[tuple[int, int]]] = defaultdict(list)
    for emp_id, grid in by_person.items():
        person = people.get(emp_id)
        if person is None:
            continue
        for d, c in grid.items():
            if c.kind != "turno" or not person.can_cover(c.sector_id) or person.contract_on(d) is None:
                continue
            ini = index[d] * 1440 + c.start  # type: ignore[operator]
            fim = ini + c.span
            if c.break_minutes > 0:
                b = ini + c.break_offset()
                presence[c.sector_id].extend([(ini, b), (b + c.break_minutes, fim)])  # type: ignore[index]
            else:
                presence[c.sector_id].append((ini, fim))  # type: ignore[index]

    for sector_id in sorted(required, key=str):
        cov = SectorCoverage(sector_id)
        faixas = required[sector_id]
        estadias = presence.get(sector_id, [])
        cortes = sorted({x for a, b, _ in faixas for x in (a, b)} | {x for a, b in estadias for x in (a, b)})
        abertas: list[Gap] = []
        for a, b in zip(cortes, cortes[1:], strict=False):
            exigido = max((m for s, e, m in faixas if s <= a and b <= e), default=0)
            if exigido == 0:
                continue
            presentes = sum(1 for s, e in estadias if s <= a and b <= e)
            cov.required_minutes += (b - a) * exigido
            cov.covered_minutes += (b - a) * min(presentes, exigido)
            if presentes >= exigido:
                continue
            dia = days[a // 1440]
            ini, fim = a - (a // 1440) * 1440, b - (a // 1440) * 1440
            ultimo = abertas[-1] if abertas else None
            if (
                ultimo is not None
                and ultimo.day == dia
                and ultimo.end == ini
                and (ultimo.required, ultimo.scheduled) == (exigido, presentes)
            ):
                ultimo.end = fim
            else:
                abertas.append(Gap(sector_id, dia, ini, fim, exigido, presentes))
        report.gaps.extend(abertas)
        report.coverage.append(cov)
