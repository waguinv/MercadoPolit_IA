"""Assistente de IA (etapa 6.4b): explica os conflitos do validador e resume a semana do ponto.

Regras:
- A IA só explica e sugere em texto: não decide, não grava, não publica. Quem publica é o gestor e toda
  mudança passa pelo validador.
- Nenhum nome de pessoa sai do servidor: as pessoas viram "Pessoa 1", "Pessoa 2"..., e os nomes voltam só
  na resposta mostrada na tela. O resumo da semana usa só números.
- Desligado por padrão. Só funciona com a chave no servidor, o assistente ligado pelo admin e um limite de
  gasto do mês acima do já gasto. Cada chamada grava tokens e custo estimado, nunca o texto.
- A única chamada de rede fica em `_chamar_claude` (os testes a substituem; nenhum teste chama a API real)."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import SecretsError, decrypt_secret, encrypt_secret
from app.models.automation import AiSetting, AiUsage
from app.models.user import Role, User
from app.schemas import assistant as sc
from app.services import audit
from app.services import workforce_check as wc
from app.services import workforce_schedule as sched
from app.services import workforce_timesheet as ts
from app.services.locations import ConflictError

# Preço por milhão de tokens (entrada, saída), em dólares. Modelo fora da tabela (ex.: substituto após recusa)
# usa o maior preço, para a estimativa nunca ficar abaixo do real.
PRECOS: dict[str, tuple[Decimal, Decimal]] = {
    "claude-opus-5-5": (Decimal("4"), Decimal("20")),
    "claude-sonnet-5-5": (Decimal("2"), Decimal("10")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
}
_PRECO_MAXIMO = (Decimal("10"), Decimal("50"))
MAX_TOKENS = 8000
LIMITE_MAXIMO_USD = Decimal("1000")
MAX_CONFLITOS = 150

AVISO = (
    "Texto gerado por IA a partir do validador. Ela pode errar: sugestões só valem depois de feitas na "
    "grade e conferidas pelo validador, e quem decide e publica é você."
)
AVISO_RESUMO = "Resumo gerado por IA só com os números do sistema. Confira nos indicadores antes de agir."


class AssistantError(Exception):
    """A IA não respondeu (rede, chave recusada, recusa, limite): vira 409 com a explicação."""


@dataclass
class Resposta:
    texto: str
    modelo: str
    entrada: int
    saida: int
    desfecho: str  # ok | recusa | corte


def agora() -> datetime:
    return datetime.now(UTC)


# ---------- chamada à API (único ponto de rede) ----------


def _chamar_claude(system: str, prompt: str, api_key: str) -> Resposta:
    import anthropic

    cfg = get_settings()
    client = anthropic.Anthropic(api_key=api_key, timeout=cfg.ia_timeout_seconds, max_retries=2)
    try:
        msg = client.beta.messages.create(
            model=cfg.ia_model,
            max_tokens=MAX_TOKENS,
            # Se o modelo recusar por política, a própria API tenta o substituto padrão.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            thinking={"type": "adaptive"},
            output_config={"effort": "low"},
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        raise AssistantError(
            "A chave da IA foi recusada pela Anthropic. Troque a chave em Configuração › Automação e IA."
        ) from exc
    except anthropic.RateLimitError as exc:
        raise AssistantError("A IA está com pedidos demais agora. Tente de novo em alguns minutos.") from exc
    except anthropic.APIStatusError as exc:
        raise AssistantError(
            f"A IA não respondeu (erro {exc.status_code}). Se repetir, confira os créditos da conta da API."
        ) from exc
    except anthropic.APIConnectionError as exc:
        raise AssistantError("Sem conexão com a IA agora. Tente de novo em alguns minutos.") from exc
    u = msg.usage
    entrada = (u.input_tokens or 0) + (u.cache_creation_input_tokens or 0) + (u.cache_read_input_tokens or 0)
    texto = "".join(b.text for b in msg.content if b.type == "text").strip()
    desfecho = {"refusal": "recusa", "max_tokens": "corte"}.get(msg.stop_reason or "", "ok")
    saida = u.output_tokens or 0
    return Resposta(texto=texto, modelo=msg.model, entrada=entrada, saida=saida, desfecho=desfecho)


def _testar_chave(api_key: str) -> None:
    """Confere a chave com uma leitura que não gasta tokens (lista de modelos). Único outro ponto de rede."""
    import anthropic

    client = anthropic.Anthropic(api_key=api_key, timeout=20, max_retries=1)
    try:
        client.models.list(limit=1)
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        raise ConflictError(
            "A Anthropic recusou esta chave. Confira se copiou a chave inteira "
            "e se ela não foi apagada no Console."
        ) from exc
    except anthropic.APIStatusError as exc:
        raise ConflictError(
            f"Não deu para conferir a chave agora (erro {exc.status_code}). Tente de novo."
        ) from exc
    except anthropic.APIConnectionError as exc:
        raise ConflictError("O servidor não conseguiu falar com a Anthropic agora. Tente de novo.") from exc


# ---------- configuração, limite e situação ----------


def custo(modelo: str, entrada: int, saida: int) -> Decimal:
    pe, ps = PRECOS.get(modelo, _PRECO_MAXIMO)
    valor = (pe * entrada + ps * saida) / Decimal(1_000_000)
    return valor.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _setting(db: Session, org_id: UUID) -> AiSetting | None:
    return db.scalar(select(AiSetting).where(AiSetting.organization_id == org_id))


def _inicio_mes() -> datetime:
    t = agora()
    return datetime(t.year, t.month, 1, tzinfo=UTC)


def gasto_mes(db: Session, org_id: UUID) -> Decimal:
    total = db.scalar(
        select(func.coalesce(func.sum(AiUsage.cost_usd), 0)).where(
            AiUsage.organization_id == org_id, AiUsage.created_at >= _inicio_mes()
        )
    )
    return Decimal(str(total or 0)).quantize(Decimal("0.0001"))


def _chave(s: AiSetting | None) -> tuple[str | None, str | None]:
    """(chave, origem). A colada na tela vale antes da do arquivo de segredos do servidor."""
    if s is not None and s.api_key_encrypted:
        try:
            return decrypt_secret(s.api_key_encrypted), "tela"
        except SecretsError:
            return None, None
    chave = get_settings().anthropic_api_key
    return (chave, "servidor") if chave else (None, None)


def status(db: Session, user: User) -> sc.AssistantStatus:
    cfg = get_settings()
    s = _setting(db, user.organization_id)
    chave, origem = _chave(s)
    ligado = bool(s and s.enabled)
    limite = s.monthly_limit_usd if s else Decimal("0")
    gasto = gasto_mes(db, user.organization_id)
    admin = user.role == Role.ADMIN
    config = sc.Link(texto="Ir para Automação e IA", destino="/configuracao/automacao") if admin else None
    motivo, link = None, None
    fale = " Fale com o administrador."
    if not chave:
        motivo = "Falta a chave da IA." + (" Cole a chave em Automação e IA." if admin else fale)
        link = config
    elif not ligado:
        motivo = "O assistente de IA está desligado." + ("" if admin else " Quem liga é o administrador.")
        link = config
    elif limite <= 0:
        motivo = "Falta definir o limite de gasto do mês do assistente." + ("" if admin else fale)
        link = config
    elif gasto >= limite:
        motivo = "O limite de gasto do mês do assistente foi atingido." + ("" if admin else fale)
        link = config
    return sc.AssistantStatus(
        available=motivo is None,
        reason=motivo,
        link=link,
        installed=bool(chave),
        enabled=ligado,
        monthly_limit_usd=limite,
        spent_month_usd=gasto,
        model=cfg.ia_model,
        can_configure=admin,
        key_source=origem if admin else None,
        key_hint=(s.api_key_hint if s and origem == "tela" else None) if admin else None,
        key_set_at=(s.api_key_set_at if s and origem == "tela" else None) if admin else None,
    )


def set_key(db: Session, admin: User, data: sc.AssistantKeyIn) -> sc.AssistantStatus:
    """Guarda a chave colada pelo admin: confere com a Anthropic, cifra e nunca a devolve nem registra."""
    chave = "".join(data.api_key.split())
    if not chave.startswith("sk-ant-"):
        raise ConflictError("A chave da API da Anthropic começa com sk-ant-. Copie de novo no Console.")
    try:
        cifrada = encrypt_secret(chave)
    except SecretsError as exc:
        raise ConflictError(
            "O servidor ainda não tem a chave de cifragem. "
            "Ela é criada sozinha na próxima atualização do sistema."
        ) from exc
    _testar_chave(chave)
    s = _setting(db, admin.organization_id)
    if s is None:
        s = AiSetting(organization_id=admin.organization_id, updated_by=admin.id)
        db.add(s)
    s.api_key_encrypted, s.api_key_hint, s.api_key_set_at = cifrada, chave[-4:], agora()
    s.updated_by, s.updated_at = admin.id, agora()
    audit.record(
        db, action="ai.key.set", organization_id=admin.organization_id, actor_user_id=admin.id,
        entity_type="ai_settings", entity_id=admin.organization_id, details={},
    )
    db.commit()
    return status(db, admin)


def remove_key(db: Session, admin: User) -> sc.AssistantStatus:
    s = _setting(db, admin.organization_id)
    if s is not None and s.api_key_encrypted:
        s.api_key_encrypted, s.api_key_hint, s.api_key_set_at = None, None, None
        s.updated_by, s.updated_at = admin.id, agora()
        audit.record(
            db, action="ai.key.removed", organization_id=admin.organization_id, actor_user_id=admin.id,
            entity_type="ai_settings", entity_id=admin.organization_id, details={},
        )
        db.commit()
    return status(db, admin)


def update_settings(db: Session, admin: User, data: sc.AssistantSettingsIn) -> sc.AssistantStatus:
    if data.monthly_limit_usd < 0 or data.monthly_limit_usd > LIMITE_MAXIMO_USD:
        raise ConflictError(f"O limite do mês deve ficar entre 0 e {LIMITE_MAXIMO_USD} dólares.")
    s = _setting(db, admin.organization_id)
    if s is None:
        s = AiSetting(organization_id=admin.organization_id, updated_by=admin.id)
        db.add(s)
    s.enabled = data.enabled
    s.monthly_limit_usd = data.monthly_limit_usd
    s.updated_by = admin.id
    s.updated_at = agora()
    audit.record(
        db,
        action="ai.settings.updated",
        organization_id=admin.organization_id,
        actor_user_id=admin.id,
        entity_type="ai_settings",
        entity_id=admin.organization_id,
        details={"enabled": data.enabled, "monthly_limit_usd": str(data.monthly_limit_usd)},
    )
    db.commit()
    return status(db, admin)


def _perguntar(db: Session, user: User, recurso: str, system: str, prompt: str) -> Resposta:
    """Confere se pode, chama a IA, grava uso e custo (sem o texto) e devolve a resposta."""
    st = status(db, user)
    if not st.available:
        raise AssistantError(st.reason or "Assistente indisponível.")
    chave, _ = _chave(_setting(db, user.organization_id))
    r = _chamar_claude(system, prompt, chave or "")
    valor = custo(r.modelo, r.entrada, r.saida)
    db.add(
        AiUsage(
            organization_id=user.organization_id,
            user_id=user.id,
            feature=recurso,
            model=r.modelo[:60],
            outcome=r.desfecho,
            input_tokens=r.entrada,
            output_tokens=r.saida,
            cost_usd=valor,
        )
    )
    audit.record(
        db,
        action="ai.used",
        organization_id=user.organization_id,
        actor_user_id=user.id,
        entity_type="ai_usage",
        details={
            "feature": recurso,
            "outcome": r.desfecho,
            "tokens": r.entrada + r.saida,
            "cost_usd": str(valor),
        },
    )
    db.commit()
    if r.desfecho == "recusa" or not r.texto:
        raise AssistantError("A IA não respondeu a este pedido. Use o relatório do validador na tela.")
    return r


# ---------- explicar a escala ----------

SYSTEM_ESCALA = """Você ajuda o gestor de uma loja de supermercado a entender a escala de trabalho do mês.
Recebe o resultado de um validador de regras trabalhistas (CLT e regras configuradas pela empresa)
já calculado pelo sistema. O validador é a fonte de verdade: você não confere a legalidade por conta própria.

Escreva em português do Brasil simples, para quem não é especialista em legislação:
- Agrupe por problema e diga, para cada um, o que está errado, por que a regra existe (em uma frase) e uma
  sugestão concreta de ajuste na grade (trocar folga, trocar turno, chamar outra pessoa do setor).
- Comece pelo que bloqueia a publicação (obrigatória); depois os alertas (preferência) e as faixas
  descobertas.
- Use só os dados recebidos. Não invente pessoas, horários, causas nem números.
- Chame as pessoas exatamente como vieram ("Pessoa 3"). Não peça nomes.
- Nunca diga que a escala está "legal", "conforme" ou "aprovada": diga que as sugestões precisam ser feitas na
  grade e conferidas de novo pelo validador antes de publicar.
- Sem tabelas. Títulos curtos e listas são bem-vindos. No máximo umas 400 palavras."""

_PESSOA = re.compile(r"\bPessoa (\d+)\b")


def _minutos(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _texto_escala(grid) -> tuple[str, dict[int, str]]:  # noqa: ANN001 - sc.GridOut do módulo de escalas
    apelido: dict[UUID, int] = {}
    nomes: dict[int, str] = {}
    for i, p in enumerate(grid.people, start=1):
        apelido[p.id] = i
        nomes[i] = p.full_name
    setores = {s.id: s.name for s in grid.sectors}
    pessoas = {p.id: p for p in grid.people}
    linhas = [
        f"Escala de {grid.schedule.starts_on:%d/%m/%Y} a {grid.schedule.ends_on:%d/%m/%Y}.",
        "",
        "Pessoas (função, setor, jornada semanal):",
    ]
    for p in grid.people:
        carga = f"{p.weekly_minutes // 60}h por semana" if p.weekly_minutes else "jornada não informada"
        setor = setores.get(p.sector_id, "?")
        linhas.append(f"- Pessoa {apelido[p.id]}: {p.job_title}, setor {setor}, {carga}")
    rep = grid.report
    linhas += ["", f"Conflitos apontados pelo validador ({len(rep.issues)}):"]
    for i in rep.issues[:MAX_CONFLITOS]:
        tipo = "OBRIGATÓRIA (bloqueia)" if i.severity == wc.OBRIGATORIA else "preferência (alerta)"
        quem = f"Pessoa {apelido[i.employee_id]}" if i.employee_id in apelido else "Geral"
        if i.employee_id in pessoas:
            quem += f" ({pessoas[i.employee_id].job_title})"
        setor = f", setor {setores[i.sector_id]}" if i.sector_id in setores else ""
        linhas.append(f"- [{tipo}] regra {i.rule}; {quem}{setor}: {i.message}")
    if len(rep.issues) > MAX_CONFLITOS:
        linhas.append(f"- ... e mais {len(rep.issues) - MAX_CONFLITOS} conflitos (não listados).")
    linhas += ["", f"Faixas abaixo da cobertura mínima ({len(rep.gaps)}):"]
    for g in rep.gaps[:MAX_CONFLITOS]:
        linhas.append(
            f"- {g.day:%d/%m} {_minutos(g.start_minute)}-{_minutos(g.end_minute)}, setor "
            f"{setores.get(g.sector_id, '?')}: precisa de {g.required}, escaladas {g.scheduled}"
        )
    if len(rep.gaps) > MAX_CONFLITOS:
        linhas.append(f"- ... e mais {len(rep.gaps) - MAX_CONFLITOS} faixas.")
    if rep.notes:
        linhas += ["", "Observações do validador:"] + [f"- {n}" for n in rep.notes]
    return "\n".join(linhas), nomes


def _devolve_nomes(texto: str, nomes: dict[int, str]) -> str:
    return _PESSOA.sub(lambda m: nomes.get(int(m.group(1)), m.group(0)), texto)


def explain_schedule(db: Session, user: User, schedule_id: UUID) -> sc.AssistantAnswer:
    grid = sched.grid(db, user, schedule_id)  # confere organização e loja
    if not grid.report.issues and not grid.report.gaps:
        return sc.AssistantAnswer(
            text="O validador não apontou conflitos nem faixas descobertas nesta escala. Nada para explicar.",
            notice=AVISO,
            used_ai=False,
        )
    prompt, nomes = _texto_escala(grid)
    r = _perguntar(db, user, "explicar_escala", SYSTEM_ESCALA, prompt)
    return sc.AssistantAnswer(
        text=_devolve_nomes(r.texto, nomes),
        notice=AVISO,
        used_ai=True,
        cut=r.desfecho == "corte",
        cost_usd=custo(r.modelo, r.entrada, r.saida),
    )


# ---------- resumo da semana ----------

SYSTEM_RESUMO = """Você resume a semana de ponto de uma loja de supermercado para o gestor.
Recebe só números já calculados pelo sistema (cobertura, pontualidade, faltas, pendências, horas).
Escreva em português do Brasil simples, no máximo 150 palavras:
- Os 2 ou 3 pontos que mais pedem atenção, com o número que mostra isso.
- Use só os números recebidos. Não invente causas, pessoas nem tendências.
- Se um indicador vier sem dados, diga que não há base para ele.
- Não fale de punição, desconto ou folha de pagamento: isso não é decidido aqui."""


def _ind(i) -> dict:  # noqa: ANN001 - sc.Indicator
    return {"valor": i.value, "numerador": i.numerator, "denominador": i.denominator, "formula": i.formula}


def weekly_summary(db: Session, user: User, store_id: UUID, ini: date, fim: date) -> sc.AssistantAnswer:
    ind = ts.indicators(db, user, store_id, ini, fim)  # confere organização e loja
    if ind.coverage_planned.denominator == 0 and ind.totals.planned_minutes == 0:
        return sc.AssistantAnswer(
            text="Sem dados neste período: não há escala publicada nem marcações para resumir.",
            notice=AVISO_RESUMO,
            used_ai=False,
        )
    dados = {
        "periodo": f"{ind.start:%d/%m/%Y} a {ind.end:%d/%m/%Y}",
        "dias_em_meses_fechados": ind.closed_days,
        "cobertura_planejada": _ind(ind.coverage_planned),
        "cobertura_realizada": _ind(ind.coverage_actual),
        "pontualidade": _ind(ind.punctuality),
        "minutos_descobertos": ind.uncovered_minutes,
        "pendencias": ind.pending,
        "coberturas_combinadas": ind.substitutions,
        "totais": ind.totals.model_dump(),
        "setores": [
            {
                "setor": s.sector_name,
                "cobertura_planejada": _ind(s.coverage_planned),
                "cobertura_realizada": _ind(s.coverage_actual),
                "minutos_descobertos": s.uncovered_minutes,
            }
            for s in ind.sectors
        ],
        "observacoes": ind.notes,
    }
    prompt = "Indicadores da semana (JSON):\n" + json.dumps(dados, ensure_ascii=False, indent=1)
    r = _perguntar(db, user, "resumo_semana", SYSTEM_RESUMO, prompt)
    return sc.AssistantAnswer(
        text=r.texto,
        notice=AVISO_RESUMO,
        used_ai=True,
        cut=r.desfecho == "corte",
        cost_usd=custo(r.modelo, r.entrada, r.saida),
    )
