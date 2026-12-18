"""Motor de geração da escala (etapa 6.3): otimização por restrições com Google OR-Tools (CP-SAT).

Funções puras, sem banco nem tela. O motor **gera**; quem confere é o validador
(`workforce_check`), que roda de novo sobre o resultado antes de gravar e de publicar.
Quem publica é o gestor.

- Restrições obrigatórias são duras: o motor nunca as afrouxa. As combinações pessoa × dia × turno × setor
  permitidas são as que o próprio validador aceita na célula (vínculo, habilitação, turno, feriado, saída
  máxima na data); por cima delas: um turno por dia, descanso entre jornadas, dias seguidos, dias do regime
  por semana e domingos, contando o histórico de antes do período. Folgas em dias seguidos (combinado da loja)
  pesam acima de tudo no objetivo, para nunca tornar a geração impossível.
- Ordem de prioridade do objetivo: cobertura mínima → dias do regime cumpridos (carga) → menos horas além
  da carga → mesmo turno nos dias seguidos (estabilidade) → equilíbrio de domingos entre as pessoas.
- Células "mantidas" (preenchidas à mão) entram fixas.
- Nunca usa faltas nem outro histórico de comportamento para distribuir turnos.
"""

import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from ortools.sat.python import cp_model

from app.services import workforce_check as wc

# Pesos do objetivo (a ordem de grandeza separa as prioridades).
PESO_COBERTURA = 100  # por minuto-pessoa abaixo do mínimo
PESO_DIA_REGIME = 30_000  # por dia de trabalho que falta para o regime numa semana completa
PESO_MINUTO_EXTRA = 2  # por minuto além da carga semanal do vínculo
PESO_TROCA_TURNO = 300  # por troca de turno entre dois dias seguidos de trabalho
PESO_DOMINGO = 500  # por domingo de diferença entre quem mais e quem menos trabalha aos domingos
# Folgas em dias seguidos, quando a loja liga a regra: acima de tudo, mas sem tornar a geração impossível
# quando as células mantidas já trazem duas folgas encostadas (o validador aponta e bloqueia a publicação).
PESO_FOLGA_SEGUIDA = 10_000_000
PESO_DOMINGO_FOLGA_SEGUIDO = 10_000_000  # dois domingos seguidos de folga (combinado da loja)
# Feriado sem trabalho e folga de feriado não tomam o lugar de uma folga da semana (mesma prioridade).
PESO_FERIADO_COMO_FOLGA = 10_000_000
# Folga de feriado trabalhado ainda no banco: acima de um dia inteiro de cobertura, para o motor tirar a folga
# no dia em que ela faz menos falta, em vez de deixá-la acumulando.
PESO_FOLGA_FERIADO = 60_000

STATUS = {
    cp_model.OPTIMAL: "otima",
    cp_model.FEASIBLE: "viavel",
    cp_model.INFEASIBLE: "impossivel",
    cp_model.UNKNOWN: "sem_tempo",
    cp_model.MODEL_INVALID: "erro",
}
MENSAGEM = {
    "otima": "O motor achou a melhor escala possível com estas regras, demandas e células mantidas.",
    "viavel": (
        "O motor achou uma escala que respeita as regras obrigatórias, mas o tempo acabou antes de "
        "provar que é a melhor. Gerar de novo com mais tempo pode melhorar a cobertura."
    ),
    "impossivel": (
        "Impossível com estas regras: as células mantidas, o histórico ou os vínculos deixam as "
        "regras obrigatórias incompatíveis. Nada foi alterado. Tente gerar sem manter as células "
        "preenchidas ou confira o histórico."
    ),
    "sem_tempo": (
        "O tempo acabou antes de achar qualquer escala válida. Nada foi alterado. Tente de novo com "
        "mais tempo ou com menos células mantidas."
    ),
    "erro": "O motor recusou os dados montados. Nada foi alterado. Informe o suporte com o código da tela.",
}


@dataclass
class Shift:
    id: UUID
    code: str
    start: int
    end: int
    break_minutes: int
    break_start: int | None


@dataclass
class Result:
    status: str
    message: str
    seconds: float
    cells: list[wc.Cell] = field(default_factory=list)
    uncovered_minutes: int | None = None

    @property
    def ok(self) -> bool:
        return self.status in ("otima", "viavel")


def _cell(person: wc.Person, day: date, sh: Shift, sector_id: UUID) -> wc.Cell:
    return wc.Cell(
        person.id, day, "turno", sector_id, sh.start, sh.end, sh.break_minutes, sh.break_start, sh.code
    )


def _presence(c: wc.Cell) -> list[tuple[int, int]]:
    """Trechos em que a pessoa está no posto, em minutos desde 00:00 do dia do turno (sem o intervalo)."""
    ini, fim = c.start, c.start + c.span  # type: ignore[operator]
    if c.break_minutes <= 0:
        return [(ini, fim)]
    b = ini + c.break_offset()
    return [(ini, b), (b + c.break_minutes, fim)]


def generate(
    starts_on: date,
    ends_on: date,
    week_start: int,
    people: list[wc.Person],
    shifts: list[Shift],
    active_sectors: set[UUID],
    demands: list[wc.Demand],
    holidays: dict[date, str],
    day_limits: dict[date, tuple[int, str]],
    rules_on: Callable[[date], dict[str, Any]],
    history: list[wc.Cell],
    fixed: list[wc.Cell],
    time_limit_s: float = 20.0,
    workers: int = 4,
) -> Result:
    t0 = time.monotonic()
    days = wc.periodo(starts_on, ends_on)
    janela = wc.history_window(rules_on(starts_on))
    hist_days = wc.periodo(starts_on - timedelta(days=janela), starts_on - timedelta(days=1))
    ext = hist_days + days
    pos = {d: i - janela for i, d in enumerate(ext)}  # dia 0 = início do período
    hist = {(c.employee_id, c.day): c for c in history if c.day in pos and c.day < starts_on}
    fixos = {(c.employee_id, c.day): c for c in fixed if starts_on <= c.day <= ends_on}

    m = cp_model.CpModel()
    # x[(p, d, i_turno, setor)] -> variável booleana; o código do turno fixado fora da lista vira turno extra.
    turnos = list(shifts)
    x: dict[tuple[UUID, date, int, UUID], Any] = {}
    work: dict[tuple[UUID, date], Any] = {}  # 1 = trabalha no dia (variável ou constante 0/1)

    def worked_const(p: UUID, d: date) -> int | None:
        c = hist.get((p, d))
        return None if c is None else int(c.kind == "turno")

    ids_turnos = {t.id for t in shifts}
    compensa: dict[tuple[UUID, date], Any] = {}
    feriados_periodo = [d for d in days if d in holidays]

    def pode_compensar(person: wc.Person) -> bool:
        return bool(person.holiday_bank) or bool(feriados_periodo)
    for person in people:
        setores = [s for s in {person.sector_id, *person.skills} if s in active_sectors]
        # Combinado fixo: só o turno combinado e só no setor principal (se o turno ainda existir).
        turno_fixo = person.fixed_shift_id if person.fixed_shift_id in ids_turnos else None
        if turno_fixo is not None:
            setores = [s for s in setores if s == person.sector_id]
        for d in days:
            if person.contract_on(d) is None or d in person.leave:
                continue  # sem vínculo ou afastado (férias, atestado...): não trabalha nem recebe folga
            rules = rules_on(d)
            fixo = fixos.get((person.id, d))
            opcoes: list[Any] = []
            if fixo is not None and fixo.kind == "turno":
                idx = next(
                    (
                        i
                        for i, t in enumerate(turnos)
                        if (t.code, t.start, t.end, t.break_minutes, t.break_start)
                        == (fixo.shift_code, fixo.start, fixo.end, fixo.break_minutes, fixo.break_start)
                    ),
                    None,
                )
                if idx is None:
                    turnos.append(
                        Shift(
                            UUID(int=len(turnos)),
                            fixo.shift_code or "?",
                            fixo.start,  # type: ignore[arg-type]
                            fixo.end,  # type: ignore[arg-type]
                            fixo.break_minutes,
                            fixo.break_start,
                        )
                    )
                    idx = len(turnos) - 1
                v = m.new_bool_var("")
                m.add(v == 1)
                x[(person.id, d, idx, fixo.sector_id)] = v  # type: ignore[index]
                opcoes.append(v)
            elif fixo is None and d.weekday() not in person.folgas_fixas():
                for i, sh in enumerate(shifts):
                    if turno_fixo is not None and sh.id != turno_fixo:
                        continue
                    for setor in setores:
                        cel = _cell(person, d, sh, setor)
                        if any(
                            p.severity == wc.OBRIGATORIA
                            for p in wc.check_cell(person, cel, rules, holidays, day_limits)
                        ):
                            continue
                        v = m.new_bool_var("")
                        x[(person.id, d, i, setor)] = v
                        opcoes.append(v)
            w = m.new_bool_var("")
            if opcoes:
                m.add(sum(opcoes) == w)
            else:
                m.add(w == 0)
            work[(person.id, d)] = w
            # Folga de feriado trabalhado ("compensa"): mantida à mão, ou o motor escolhe num dia que daria
            # para trabalhar (nunca no próprio feriado nem no dia da folga fixa).
            if fixo is not None and fixo.kind == "compensa":
                compensa[(person.id, d)] = 1
            elif (
                fixo is None
                and opcoes
                and d not in holidays
                and pode_compensar(person)
                and not (rules["folga_feriado_dias_uteis"] and d.weekday() >= 5)
            ):
                c = m.new_bool_var("")
                m.add(c + w <= 1)
                compensa[(person.id, d)] = c

    def w_of(p: UUID, d: date) -> Any:
        if d < starts_on:
            return worked_const(p, d) or 0
        return work.get((p, d), 0)

    by_pd: dict[tuple[UUID, date], list[tuple[int, Any]]] = defaultdict(list)
    for (p, d, i, _s), v in x.items():
        by_pd[(p, d)].append((i, v))

    custo: list[Any] = []
    for person in people:
        pid = person.id
        # Descanso entre jornadas: pares de turnos em dias seguidos com descanso abaixo do mínimo.
        for d in days:
            ontem = d - timedelta(days=1)
            minimo = rules_on(d)["descanso_entre_jornadas_min"]
            hoje = by_pd.get((pid, d), [])
            if ontem < starts_on:
                c = hist.get((pid, ontem))
                if c is not None and c.kind == "turno":
                    saida = c.start + c.span - 1440  # type: ignore[operator]
                    for i, v in hoje:
                        if turnos[i].start - saida < minimo:
                            m.add(v == 0)
                continue
            for i, v in by_pd.get((pid, ontem), []):
                saida = turnos[i].start + ((turnos[i].end - turnos[i].start) % 1440 or 1440) - 1440
                for j, u in hoje:
                    if turnos[j].start - saida < minimo:
                        m.add_bool_or([v.Not(), u.Not()])

        # Dias seguidos: em qualquer janela de máximo+1 dias que toque o período, pelo menos uma folga.
        for k, d in enumerate(ext):
            maximo = rules_on(d)["dias_seguidos_max"]
            ini = k - maximo
            if d < starts_on or ini < 0:
                continue
            janela_dias = ext[ini : k + 1]
            m.add(sum(w_of(pid, x_) for x_ in janela_dias) <= maximo)

        # Semanas do regime (alinhadas ao dia de referência), contando o histórico na semana do início.
        semanas: dict[date, list[date]] = defaultdict(list)
        for d in ext:
            semanas[d - timedelta(days=(d.weekday() - week_start) % 7)].append(d)
        for ini_sem, lista in semanas.items():
            no_periodo = [d for d in lista if d >= starts_on]
            if not no_periodo:
                continue
            contrato = person.contract_on(no_periodo[0]) or person.contract_on(no_periodo[-1])
            if contrato is None:
                continue
            dias_regime = wc.DIAS_POR_REGIME.get(contrato.regime, 6)
            total = sum(w_of(pid, d) for d in lista)
            m.add(total <= dias_regime)
            # Feriado sem trabalho e folga de feriado: dias fora que não são folga da semana.
            fora = sum(1 - work[(pid, d)] for d in lista if d in holidays and (pid, d) in work) + sum(
                compensa.get((pid, d), 0) for d in lista
            )
            if not isinstance(fora, int) or fora:
                excesso = m.new_int_var(0, 7, "")
                m.add(excesso >= total + fora - dias_regime)
                custo.append(PESO_FERIADO_COMO_FOLGA * excesso)
            completa = (
                ini_sem >= starts_on
                and ini_sem + timedelta(days=6) <= ends_on
                and all(person.contract_on(d) is not None for d in lista)
            )
            if completa:
                # Dia afastado (férias, atestado...) conta como dia do regime cumprido: não força o resto.
                alvo = max(dias_regime - sum(1 for d in lista if d in person.leave), 0)
                falta = m.new_int_var(0, 7, "")
                m.add(falta >= alvo - total - fora)
                custo.append(PESO_DIA_REGIME * falta)
                minutos = sum(
                    v * (((turnos[i].end - turnos[i].start) % 1440 or 1440) - turnos[i].break_minutes)
                    for d in lista
                    for i, v in by_pd[(pid, d)]
                )
                extra = m.new_int_var(0, 7 * 1440, "")
                por_dia = contrato.weekly_minutes // dias_regime
                m.add(extra >= minutos - contrato.weekly_minutes + fora * por_dia)
                custo.append(PESO_MINUTO_EXTRA * extra)

        # Domingos.
        domingos = [d for d in ext if d.weekday() == 6]
        for a, b in zip(domingos, domingos[1:], strict=False):
            if b >= starts_on and rules_on(b)["domingo_folga_quinzenal"]:
                m.add(w_of(pid, a) + w_of(pid, b) <= 1)
        # Combinado da loja: nunca dois domingos seguidos de folga (afastado ou sem vínculo não conta).
        def folga_dom(d: date, pid: UUID = pid) -> Any:
            if d < starts_on:
                c = hist.get((pid, d))
                return 1 if c is not None and c.kind in wc.DESCANSO else None
            return None if (pid, d) not in work else 1 - work[(pid, d)]

        for a, b in zip(domingos, domingos[1:], strict=False):
            # Folga fixa no domingo (acordo com a empresa) fica fora da regra.
            if b < starts_on or not rules_on(b)["domingo_folga_nao_seguida"] or 6 in person.folgas_fixas():
                continue
            fa, fb = folga_dom(a), folga_dom(b)
            if fa is None or fb is None:
                continue
            duas = m.new_bool_var("")
            m.add(duas >= fa + fb - 1)
            custo.append(PESO_DOMINGO_FOLGA_SEGUIDO * duas)
        for k in range(len(domingos)):
            n = rules_on(domingos[k])["domingo_folga_a_cada_semanas"]
            seq = domingos[k : k + n]
            if len(seq) == n and seq[-1] >= starts_on:
                m.add(sum(w_of(pid, d) for d in seq) <= n - 1)

        # Combinado da loja: duas folgas em dias seguidos.
        for d in days:
            ontem = d - timedelta(days=1)
            if not rules_on(d)["folgas_nao_seguidas"] or (pid, d) not in work:
                continue
            if d in holidays or ontem in holidays:
                continue  # feriado sem trabalho não é folga da semana
            if ontem < starts_on:
                c = hist.get((pid, ontem))
                if c is None or c.kind not in wc.DESCANSO:
                    continue
                w_ontem: Any = 0
            elif (pid, ontem) in work:
                w_ontem = work[(pid, ontem)]
            else:
                continue  # sem vínculo ou afastado na véspera: não é folga
            seguida = m.new_bool_var("")
            m.add(seguida >= 1 - w_ontem - work[(pid, d)])
            custo.append(PESO_FOLGA_SEGUIDA * seguida)

        # Banco de folgas de feriado: só tira folga que já ganhou (feriado trabalhado antes do dia); o que
        # sobrar no banco no fim do período pesa no objetivo.
        if any(k[0] == pid for k in compensa):
            # Folga de feriado mantida à mão sem saldo é erro de quem marcou (o validador aponta): folga
            # o bastante para ela nunca tornar a geração impossível.
            folga_manual, possiveis, fixas = 0, len(person.holiday_bank), 0
            for d in days:
                possiveis += d in holidays and (pid, d) in work
                fixas += isinstance(compensa.get((pid, d)), int) and compensa[(pid, d)] == 1
                folga_manual = max(folga_manual, fixas - possiveis)
            # Cada feriado trabalhado (ou já no banco) e o dia a partir do qual a folga dele pode ser tirada.
            ganhos: list[tuple[date, Any]] = [(h, 1) for h in person.holiday_bank] + [
                (h, work[(pid, h)]) for h in days if h in holidays and (pid, h) in work
            ]
            ganhas: Any = folga_manual + sum(g for _, g in ganhos)
            tiradas: Any = 0
            for d in days:
                tiradas = tiradas + compensa.get((pid, d), 0)
                if (pid, d) in compensa and not isinstance(compensa[(pid, d)], int):
                    regras = rules_on(d)
                    semana = wc.semana_n(d, week_start)
                    so_semana_seguinte = regras["folga_feriado_semana_seguinte"]
                    minimo = max(1, regras["folga_feriado_dias_minimos"])
                    prontas = [
                        g
                        for h, g in ganhos
                        if (d - h).days >= minimo
                        and (not so_semana_seguinte or wc.semana_n(h, week_start) < semana)
                    ]
                    m.add(tiradas <= folga_manual + sum(prontas))
            sobra = m.new_int_var(0, len(days) + len(person.holiday_bank), "")
            m.add(sobra >= ganhas - tiradas)
            custo.append(PESO_FOLGA_FERIADO * sobra)

        # Estabilidade: troca de turno entre dois dias seguidos de trabalho.
        for d in days[1:]:
            ontem = d - timedelta(days=1)
            if (pid, ontem) not in work or (pid, d) not in work:
                continue
            y_ontem: dict[int, list[Any]] = defaultdict(list)
            y_hoje: dict[int, list[Any]] = defaultdict(list)
            for i, v in by_pd[(pid, ontem)]:
                y_ontem[i].append(v)
            for i, v in by_pd[(pid, d)]:
                y_hoje[i].append(v)
            for i, vs in y_ontem.items():
                troca = m.new_bool_var("")
                m.add(troca >= sum(vs) + work[(pid, d)] - sum(y_hoje.get(i, [])) - 1)
                custo.append(PESO_TROCA_TURNO * troca)

    # Equilíbrio de domingos entre as pessoas com vínculo em todos os domingos do período.
    domingos_periodo = [d for d in days if d.weekday() == 6]
    if domingos_periodo:
        contagens = [
            sum(work[(p.id, d)] for d in domingos_periodo)
            for p in people
            if all((p.id, d) in work for d in domingos_periodo)
        ]
        if len(contagens) > 1:
            mais = m.new_int_var(0, len(domingos_periodo), "")
            menos = m.new_int_var(0, len(domingos_periodo), "")
            for c in contagens:
                m.add(mais >= c)
                m.add(menos <= c)
            custo.append(PESO_DOMINGO * (mais - menos))

    # Cobertura mínima por setor e faixa, na linha do tempo do período (com o turno da véspera que passa da
    # meia-noite).
    falta_total = _cobertura(m, days, pos, people, turnos, x, demands, custo)

    m.minimize(sum(custo))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_s)
    solver.parameters.num_workers = workers
    solver.parameters.random_seed = 7
    st = STATUS.get(solver.solve(m), "erro")
    res = Result(st, MENSAGEM[st], round(time.monotonic() - t0, 1))
    if not res.ok:
        return res
    res.uncovered_minutes = int(solver.value(falta_total)) if falta_total is not None else 0
    pessoas = {p.id: p for p in people}
    escolhidos: dict[tuple[UUID, date], wc.Cell] = {}
    for (p, d, i, setor), v in x.items():
        if solver.boolean_value(v):
            escolhidos[(p, d)] = _cell(pessoas[p], d, turnos[i], setor)
    for (p, d), _w in work.items():
        cp = compensa.get((p, d), 0)
        tirou = (cp == 1) if isinstance(cp, int) else solver.boolean_value(cp)
        res.cells.append(escolhidos.get((p, d)) or wc.Cell(p, d, "compensa" if tirou else "folga"))
    return res


def _cobertura(
    m: cp_model.CpModel,
    days: list[date],
    pos: dict[date, int],
    people: list[wc.Person],
    turnos: list[Shift],
    x: dict[tuple[UUID, date, int, UUID], Any],
    demands: list[wc.Demand],
    custo: list[Any],
) -> Any:
    exig: dict[UUID, list[tuple[int, int, int]]] = defaultdict(list)
    for d in days:
        base = pos[d] * 1440
        for setor, lista in wc.demands_for(d, demands).items():
            for dmd in lista:
                if dmd.min_people > 0:
                    exig[setor].append((base + dmd.start, base + dmd.end, dmd.min_people))
    if not exig:
        return None
    presenca: dict[UUID, list[tuple[int, int, Any]]] = defaultdict(list)
    pessoas = {p.id: p for p in people}
    for (p, d, i, setor), v in x.items():
        if setor not in exig:
            continue
        base = pos[d] * 1440
        cel = _cell(pessoas[p], d, turnos[i], setor)
        for a, b in _presence(cel):
            presenca[setor].append((base + a, base + b, v))
    faltas: list[Any] = []
    for setor, faixas in exig.items():
        estadias = presenca.get(setor, [])
        cortes = sorted(
            {t for a, b, _ in faixas for t in (a, b)} | {t for a, b, _ in estadias for t in (a, b)}
        )
        for a, b in zip(cortes, cortes[1:], strict=False):
            exigido = max((n for s, e, n in faixas if s <= a and b <= e), default=0)
            if exigido == 0:
                continue
            quem = [v for s, e, v in estadias if s <= a and b <= e]
            falta = m.new_int_var(0, exigido, "")
            m.add(falta >= exigido - sum(quem))
            faltas.append((b - a) * falta)
            custo.append(PESO_COBERTURA * (b - a) * falta)
    return sum(faltas)
