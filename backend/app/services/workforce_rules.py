"""Regras trabalhistas do módulo Escalas e Ponto: catálogo, valores em vigor e validação de turnos.

Funções puras (sem banco nem tela): o mesmo código vale para cadastro, geração, edição e publicação.
Os valores são pontos de partida da CLT para o DP validar; o sistema aponta conflitos,
não certifica conformidade.
Durações em minutos inteiros.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

OBRIGATORIA = "obrigatoria"
ALERTA = "alerta"


@dataclass(frozen=True)
class RuleDef:
    key: str
    label: str
    kind: str  # "minutes" | "count" | "bool"
    default: Any
    origin: str
    reference: str
    severity: str
    min_value: int | None = None
    max_value: int | None = None


CATALOG: tuple[RuleDef, ...] = (
    RuleDef(
        "jornada_diaria_normal_min",
        "Jornada diária normal",
        "minutes",
        480,
        "clt",
        "CLT art. 58; CF art. 7º, XIII",
        OBRIGATORIA,
        60,
        720,
    ),
    RuleDef(
        "jornada_semanal_max_min",
        "Jornada semanal máxima",
        "minutes",
        2640,
        "clt",
        "CF art. 7º, XIII (44 horas)",
        OBRIGATORIA,
        60,
        3600,
    ),
    RuleDef(
        "horas_extras_max_dia_min",
        "Horas extras por dia, no máximo",
        "minutes",
        120,
        "clt",
        "CLT art. 59",
        OBRIGATORIA,
        0,
        240,
    ),
    RuleDef(
        "descanso_entre_jornadas_min",
        "Descanso mínimo entre jornadas",
        "minutes",
        660,
        "clt",
        "CLT art. 66 (11 horas)",
        OBRIGATORIA,
        0,
        1440,
    ),
    RuleDef(
        "dias_seguidos_max",
        "Dias seguidos de trabalho, no máximo",
        "count",
        6,
        "clt",
        "CLT art. 67 (descanso semanal)",
        OBRIGATORIA,
        1,
        13,
    ),
    RuleDef(
        "intervalo_acima_6h_min",
        "Intervalo em jornada acima de 6h",
        "minutes",
        60,
        "clt",
        "CLT art. 71",
        OBRIGATORIA,
        0,
        120,
    ),
    RuleDef(
        "intervalo_max_min",
        "Intervalo máximo",
        "minutes",
        120,
        "clt",
        "CLT art. 71 (até 2 horas, salvo acordo)",
        OBRIGATORIA,
        60,
        600,
    ),
    RuleDef(
        "intervalo_4_a_6h_min",
        "Intervalo em jornada de 4h a 6h",
        "minutes",
        15,
        "clt",
        "CLT art. 71, § 1º",
        OBRIGATORIA,
        0,
        60,
    ),
    RuleDef(
        "domingo_folga_a_cada_semanas",
        "Domingo de folga a cada N semanas (comércio)",
        "count",
        3,
        "lei",
        "Lei 10.101/2000, art. 6º, parágrafo único",
        OBRIGATORIA,
        1,
        7,
    ),
    RuleDef(
        "domingo_folga_quinzenal",
        "Domingos de folga alternados (revezamento quinzenal)",
        "bool",
        True,
        "clt",
        "CLT art. 386 (aplicado a todos por precaução, até o DP decidir)",
        OBRIGATORIA,
    ),
    RuleDef(
        "domingo_folga_nao_seguida",
        "Nunca folgar dois domingos seguidos",
        "bool",
        False,
        "empresa",
        "Combinado da loja (desligado até a loja escolher)",
        OBRIGATORIA,
    ),
    RuleDef(
        "feriado_exige_autorizacao",
        "Trabalho em feriado só com autorização em convenção coletiva",
        "bool",
        True,
        "lei",
        "Lei 10.101/2000, art. 6º-A",
        OBRIGATORIA,
    ),
    RuleDef(
        "folgas_nao_seguidas",
        "Folgas em dias não seguidos (duas folgas nunca encostadas)",
        "bool",
        False,
        "empresa",
        "Combinado da loja (desligado até a loja escolher)",
        OBRIGATORIA,
    ),
    RuleDef(
        "folga_feriado_dias_uteis",
        "Folga do feriado trabalhado só de segunda a sexta",
        "bool",
        False,
        "empresa",
        "Combinado da loja (desligado até a loja escolher)",
        OBRIGATORIA,
    ),
    RuleDef(
        "folga_feriado_semana_seguinte",
        "Folga do feriado trabalhado só a partir da semana seguinte à do feriado",
        "bool",
        False,
        "empresa",
        "Combinado da loja (desligado até a loja escolher)",
        OBRIGATORIA,
    ),
    RuleDef(
        "folga_feriado_dias_minimos",
        "Folga do feriado trabalhado só depois de N dias do feriado (0 = sem mínimo)",
        "count",
        0,
        "empresa",
        "Combinado da loja (desligado até a loja escolher)",
        OBRIGATORIA,
        0,
        90,
    ),
    RuleDef(
        "folga_feriado_exige_aprovacao",
        "Folga do feriado trabalhado só vale com aprovação do gerente (não trava a publicação)",
        "bool",
        False,
        "empresa",
        "Combinado da loja (desligado até a loja escolher)",
        ALERTA,
    ),
    RuleDef(
        "folga_feriado_aviso_dias",
        "Avisar quando a folga de feriado trabalhado passar de N dias sem ser tirada",
        "count",
        60,
        "empresa",
        "Combinado da loja (banco de folgas de feriado)",
        ALERTA,
        1,
        365,
    ),
    RuleDef(
        "tolerancia_marcacao_min",
        "Tolerância por marcação",
        "minutes",
        5,
        "clt",
        "CLT art. 58, § 1º",
        ALERTA,
        0,
        15,
    ),
    RuleDef(
        "tolerancia_diaria_min",
        "Tolerância total por dia",
        "minutes",
        10,
        "clt",
        "CLT art. 58, § 1º",
        ALERTA,
        0,
        30,
    ),
)
BY_KEY = {r.key: r for r in CATALOG}


class RuleValueError(ValueError):
    pass


def check_value(key: str, value: Any) -> Any:
    """Confere o tipo e a faixa do valor de uma regra do catálogo."""
    rd = BY_KEY.get(key)
    if rd is None:
        raise RuleValueError("Regra desconhecida.")
    if rd.kind == "bool":
        if not isinstance(value, bool):
            raise RuleValueError("Esta regra aceita apenas sim ou não.")
        return value
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuleValueError("Esta regra aceita apenas número inteiro.")
    if (rd.min_value is not None and value < rd.min_value) or (
        rd.max_value is not None and value > rd.max_value
    ):
        raise RuleValueError(f"Valor fora da faixa permitida ({rd.min_value} a {rd.max_value}).")
    return value


@dataclass
class RuleRow:
    """Linha gravada de regra (ou o padrão do catálogo, com store_id/valid_from vazios)."""

    key: str
    value: Any
    origin: str
    reference: str
    severity: str
    store_id: object | None
    valid_from: date | None
    valid_to: date | None
    source: str  # "padrao" | "organizacao" | "loja"
    id: object | None = None
    validated: bool = False


def effective_rules(rows: list[RuleRow], on: date) -> dict[str, RuleRow]:
    """Valor em vigor de cada regra na data: loja > organização > padrão da CLT.

    Entre linhas do mesmo nível válidas na data, vale a de início mais recente.
    """
    result: dict[str, RuleRow] = {
        r.key: RuleRow(
            r.key, r.default, r.origin, r.reference, r.severity, None, None, None, "padrao", None, False
        )
        for r in CATALOG
    }
    rank = {"organizacao": 1, "loja": 2}
    chosen: dict[str, tuple[int, date]] = {}
    for row in rows:
        if row.key not in result or row.valid_from is None:
            continue
        if row.valid_from > on or (row.valid_to is not None and row.valid_to < on):
            continue
        k = (rank[row.source], row.valid_from)
        if row.key not in chosen or k > chosen[row.key]:
            chosen[row.key] = k
            result[row.key] = row
    return result


# ---------- turnos ----------


@dataclass
class Problem:
    rule: str
    severity: str
    message: str


@dataclass
class ShiftCheck:
    span_minutes: int
    worked_minutes: int
    crosses_midnight: bool
    problems: list[Problem] = field(default_factory=list)

    @property
    def blocking(self) -> list[Problem]:
        return [p for p in self.problems if p.severity == OBRIGATORIA]


def hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}h{minutes % 60:02d}"


def check_shift(
    start: int, end: int, break_minutes: int, rules: dict[str, Any], break_start: int | None = None
) -> ShiftCheck:
    """Valida um turno modelo. `rules` traz o valor em vigor de cada chave do catálogo.

    end <= start significa que o turno termina no dia seguinte (a jornada pertence ao dia em que começou).
    """
    if not (0 <= start < 1440 and 0 <= end < 1440):
        raise RuleValueError("Horário inválido.")
    span = (end - start) % 1440
    if span == 0:
        raise RuleValueError("O turno precisa ter duração.")
    if break_minutes < 0 or break_minutes >= span:
        raise RuleValueError("O intervalo precisa ser menor que o turno.")
    worked = span - break_minutes
    chk = ShiftCheck(span, worked, end <= start)

    def sev(key: str) -> str:
        return BY_KEY[key].severity

    if worked > 360 and break_minutes < rules["intervalo_acima_6h_min"]:
        chk.problems.append(
            Problem(
                "intervalo_acima_6h_min",
                sev("intervalo_acima_6h_min"),
                f"Jornada de {hhmm(worked)} exige intervalo de pelo menos "
                f"{rules['intervalo_acima_6h_min']} min.",
            )
        )
    elif 240 < worked <= 360 and break_minutes < rules["intervalo_4_a_6h_min"]:
        chk.problems.append(
            Problem(
                "intervalo_4_a_6h_min",
                sev("intervalo_4_a_6h_min"),
                f"Jornada de {hhmm(worked)} exige intervalo de pelo menos "
                f"{rules['intervalo_4_a_6h_min']} min.",
            )
        )
    if break_minutes > rules["intervalo_max_min"]:
        chk.problems.append(
            Problem(
                "intervalo_max_min",
                sev("intervalo_max_min"),
                f"Intervalo acima de {rules['intervalo_max_min']} min.",
            )
        )
    limite = rules["jornada_diaria_normal_min"] + rules["horas_extras_max_dia_min"]
    if worked > limite:
        chk.problems.append(
            Problem(
                "horas_extras_max_dia_min",
                sev("horas_extras_max_dia_min"),
                f"Jornada de {hhmm(worked)} passa do máximo diário de {hhmm(limite)} "
                "(jornada normal mais horas extras).",
            )
        )
    if break_start is not None and break_minutes > 0:
        dentro = (break_start - start) % 1440
        if dentro <= 0 or dentro + break_minutes >= span:
            chk.problems.append(
                Problem(
                    "intervalo_posicao",
                    OBRIGATORIA,
                    "O intervalo precisa começar e terminar dentro do turno.",
                )
            )
    return chk


# ---------- feriados ----------

# Feriados nacionais de data fixa: Lei 662/1949 (com a Lei 10.607/2002), Lei 6.802/1980 (12/10)
# e Lei 14.759/2023 (20/11). Sexta-feira da Paixão, Carnaval e feriados locais não entram:
# são municipais, estaduais ou ponto facultativo.
NATIONAL_FIXED = (
    (1, 1, "Confraternização Universal"),
    (4, 21, "Tiradentes"),
    (5, 1, "Dia do Trabalho"),
    (9, 7, "Independência do Brasil"),
    (10, 12, "Nossa Senhora Aparecida"),
    (11, 2, "Finados"),
    (11, 15, "Proclamação da República"),
    (11, 20, "Dia Nacional de Zumbi e da Consciência Negra"),
    (12, 25, "Natal"),
)


def national_holidays(year: int) -> list[tuple[date, str]]:
    return [(date(year, m, d), nome) for m, d, nome in NATIONAL_FIXED]


def easter(year: int) -> date:
    """Domingo de Páscoa (calendário gregoriano, algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m_ = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m_) // 451
    mes = (h + m_ - 7 * n + 114) // 31
    dia = (h + m_ - 7 * n + 114) % 31 + 1
    return date(year, mes, dia)


def holiday_rule_day(rule: str, year: int) -> date | None:
    """Data de uma regra de repetição no ano: "fixa:MM-DD" ou "pascoa:±N". Regra inválida = None."""
    try:
        tipo, valor = rule.split(":", 1)
        if tipo == "fixa":
            mes, dia = valor.split("-")
            return date(year, int(mes), int(dia))
        if tipo == "pascoa":
            return easter(year) + timedelta(days=int(valor))
    except (ValueError, TypeError):
        return None
    return None


def fixed_rule(day: date) -> str:
    return f"fixa:{day.month:02d}-{day.day:02d}"


# Entram sozinhos em todo ano, sem ninguém digitar: os nacionais de data fixa.
DEFAULT_HOLIDAY_RULES: tuple[tuple[str, str, str], ...] = tuple(
    (f"fixa:{m:02d}-{d:02d}", nome, "nacional") for m, d, nome in NATIONAL_FIXED
)

# Dependem de lei municipal ou estadual (Lei 9.093/1995) ou são ponto facultativo:
# a loja confirma com um toque,
# e daí em diante repetem sozinhos, com a data móvel recalculada a cada ano.
SUGGESTED_HOLIDAY_RULES: tuple[tuple[str, str, str], ...] = (
    ("pascoa:-2", "Sexta-feira da Paixão", "municipal"),
    ("pascoa:+60", "Corpus Christi", "municipal"),
    ("pascoa:-48", "Carnaval (segunda-feira)", "outro"),
    ("pascoa:-47", "Carnaval (terça-feira)", "outro"),
)
