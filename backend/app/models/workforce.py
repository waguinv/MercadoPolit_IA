"""Módulo Escalas e Ponto: tabelas próprias (prefixo wf_), sem depender de estoque, recebimento ou ERP.

Durações sempre em minutos inteiros. Horários do dia em minutos desde 00:00 da data local da loja.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class WfSector(IdMixin, TimestampMixin, Base):
    """Setor ou posto da loja (Caixa, Padaria, Reposição...). Base da cobertura e das habilitações."""

    __tablename__ = "wf_sectors"
    __table_args__ = (UniqueConstraint("store_id", "name", name="uq_wf_sector_store_name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class WfEmployee(IdMixin, TimestampMixin, Base):
    """Pessoa da equipe. Dados pessoais mínimos: nome, função e código na folha (sem CPF nem contato)."""

    __tablename__ = "wf_employees"
    __table_args__ = (
        UniqueConstraint("organization_id", "client_request_id", name="uq_wf_employee_idem"),
        UniqueConstraint("user_id", name="uq_wf_employee_user"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    job_title: Mapped[str] = mapped_column(String(100))
    sector_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_sectors.id"), index=True)
    payroll_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # Usuário do app ligado à pessoa: vê só a própria escala publicada ("Minha escala").
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", name="fk_wf_employees_user_id"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Combinado fixo da pessoa: o gerador só usa este turno (no setor principal) e sempre dá folga neste dia
    # da semana (0 = segunda ... 6 = domingo). O validador alerta quando a grade foge do combinado.
    fixed_shift_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("wf_shift_templates.id", name="fk_wf_employees_fixed_shift_id"), nullable=True
    )
    fixed_day_off: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Segunda folga fixa (opcional), ex.: acordo de folga no domingo e na terça.
    fixed_day_off_2: Mapped[int | None] = mapped_column(Integer, nullable=True)
    client_request_id: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))


class WfEmployeeSkill(IdMixin, Base):
    """Habilitação: setores que a pessoa pode cobrir além da lotação."""

    __tablename__ = "wf_employee_skills"
    __table_args__ = (UniqueConstraint("employee_id", "sector_id", name="uq_wf_skill"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_employees.id"), index=True)
    sector_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_sectors.id"), index=True)


class WfContract(IdMixin, TimestampMixin, Base):
    """Vínculo com vigência: regime, carga semanal e intervalo. Mudança de regime = novo vínculo."""

    __tablename__ = "wf_contracts"

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_employees.id"), index=True)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)  # inclusive; None = em vigor
    regime: Mapped[str] = mapped_column(String(10))  # "5x2" | "6x1"
    weekly_minutes: Mapped[int] = mapped_column(Integer)
    daily_break_minutes: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))


class WfLeave(IdMixin, TimestampMixin, Base):
    """Férias e afastamentos de uma pessoa (datas inclusivas). Nunca apagados: cancelar guarda quem e quando.

    Férias adiantadas = dias tirados antes de completar o período; ficam a descontar das próximas férias
    (advance_days_deducted, só em férias). O sistema não calcula direito a férias nem valores.
    """

    __tablename__ = "wf_leaves"
    __table_args__ = (UniqueConstraint("organization_id", "client_request_id", name="uq_wf_leave_request"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_employees.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # ferias | ferias_adiantadas | atestado | licenca | outro
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    advance_days_deducted: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    client_request_id: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)


class WfShiftTemplate(IdMixin, TimestampMixin, Base):
    """Turno modelo. end_minute <= start_minute significa que termina no dia seguinte."""

    __tablename__ = "wf_shift_templates"
    __table_args__ = (UniqueConstraint("store_id", "code", name="uq_wf_shift_store_code"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    code: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(100))
    start_minute: Mapped[int] = mapped_column(Integer)
    end_minute: Mapped[int] = mapped_column(Integer)
    break_minutes: Mapped[int] = mapped_column(Integer)
    break_start_minute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class WfHoliday(IdMixin, TimestampMixin, Base):
    __tablename__ = "wf_holidays"
    __table_args__ = (UniqueConstraint("store_id", "day", name="uq_wf_holiday_store_day"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(100))
    scope: Mapped[str] = mapped_column(String(20))  # nacional | estadual | municipal | outro
    # Repetição: "fixa:MM-DD" ou "pascoa:±N". Nulo = só neste ano.
    rule: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Falso = a loja dispensou este feriado neste ano (não volta a ser gerado sozinho).
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())


class WfRule(IdMixin, TimestampMixin, Base):
    """Valor de regra com origem, vigência e severidade. Nunca editado: troca de valor = nova linha.

    store_id nulo = vale para toda a organização. Sem linha válida, vale o padrão da CLT do catálogo.
    """

    __tablename__ = "wf_rules"

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("stores.id"), index=True, nullable=True
    )
    key: Mapped[str] = mapped_column(String(50), index=True)
    value: Mapped[Any] = mapped_column(JSON)
    origin: Mapped[str] = mapped_column(String(20))  # clt | lei | cct | acordo | empresa
    reference: Mapped[str] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(20))  # obrigatoria | alerta
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    validated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------- etapa 6.2: cobertura, exceções de calendário e escala em rascunho ----------


class WfDemand(IdMixin, TimestampMixin, Base):
    """Cobertura mínima de um setor numa faixa de horário.

    `weekdays` é uma máscara de dias da semana (bit 0 = segunda ... bit 6 = domingo). Com `on_date`, a linha
    vale só naquela data e substitui, para o setor, as linhas por dia da semana.
    Faixa dentro do dia: end_minute > start_minute
    (1440 = meia-noite do fim do dia).
    """

    __tablename__ = "wf_demands"

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    sector_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_sectors.id"), index=True)
    weekdays: Mapped[int] = mapped_column(Integer, default=127)
    on_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    start_minute: Mapped[int] = mapped_column(Integer)
    end_minute: Mapped[int] = mapped_column(Integer)
    min_people: Mapped[int] = mapped_column(Integer)


class WfDayLimit(IdMixin, TimestampMixin, Base):
    """Exceção de calendário: horário máximo de saída numa data (ex.: 24 e 31/12), com a fonte."""

    __tablename__ = "wf_day_limits"
    __table_args__ = (UniqueConstraint("store_id", "day", name="uq_wf_day_limit_store_day"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    latest_end_minute: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(200))


class WfSchedule(IdMixin, TimestampMixin, Base):
    """Escala de um período da loja; `version` detecta edição concorrente.

    Estados: `rascunho` (nunca publicada), `publicada` (vale a última revisão) e `em_correcao` (a última
    revisão continua valendo enquanto a correção é feita na grade)."""

    __tablename__ = "wf_schedules"
    __table_args__ = (UniqueConstraint("organization_id", "client_request_id", name="uq_wf_schedule_idem"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)  # inclusive
    week_start: Mapped[int] = mapped_column(Integer)  # 0 = segunda ... 6 = domingo
    status: Mapped[str] = mapped_column(String(20), default="rascunho")
    version: Mapped[int] = mapped_column(Integer, default=1)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    client_request_id: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    # Células antes da última geração automática (para "Desfazer geração") e o resultado do motor.
    undo_cells: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    generation: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class WfScheduleRevision(IdMixin, Base):
    """Revisão publicada: imutável. Guarda as células, os parâmetros usados e o motivo da correção."""

    __tablename__ = "wf_schedule_revisions"
    __table_args__ = (UniqueConstraint("schedule_id", "number", name="uq_wf_revision_number"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    schedule_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_schedules.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    alert_decision: Mapped[str | None] = mapped_column(String(500), nullable=True)
    alerts: Mapped[int] = mapped_column(Integer, default=0)
    uncovered_minutes: Mapped[int] = mapped_column(Integer, default=0)
    cells: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    params: Mapped[dict[str, Any]] = mapped_column(JSON)


class WfHistoryDay(IdMixin, TimestampMixin, Base):
    """Dia de antes do sistema (turno ou folga) informado pelo gestor, para a transição 6x1 → 5x2.

    Dias cobertos por escala publicada vêm dela, não daqui."""

    __tablename__ = "wf_history_days"
    __table_args__ = (UniqueConstraint("employee_id", "day", name="uq_wf_history_day"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_employees.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(10))  # turno | folga
    shift_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    sector_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("wf_sectors.id"), nullable=True)
    start_minute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_minute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    break_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    break_start_minute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))


class WfAssignment(IdMixin, TimestampMixin, Base):
    """Célula da grade: turno ou folga de uma pessoa num dia.

    Horários copiados do turno modelo na hora da escolha,
    para a escala não mudar se o modelo mudar depois."""

    __tablename__ = "wf_assignments"
    __table_args__ = (UniqueConstraint("schedule_id", "employee_id", "day", name="uq_wf_assignment_cell"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    schedule_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_schedules.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_employees.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(10))  # turno | folga
    shift_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("wf_shift_templates.id"), nullable=True
    )
    shift_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    sector_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("wf_sectors.id"), nullable=True)
    start_minute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_minute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    break_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    break_start_minute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    # Folga de feriado ("compensa"): quem aprovou e quando (vazio = aguardando o gerente).
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------- etapa 6.4: assiduidade ----------


class WfPunch(IdMixin, Base):
    """Marcação feita pela própria pessoa no celular. Nunca é alterada nem apagada.

    Hora do servidor. Da localização só ficam a distância até a loja e a situação (dentro, fora, sem
    localização): as coordenadas da pessoa não são guardadas."""

    __tablename__ = "wf_punches"
    __table_args__ = (UniqueConstraint("user_id", "client_request_id", name="uq_wf_punch_idem"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_employees.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(20))  # entrada | saida_intervalo | volta_intervalo | saida
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    journey_day: Mapped[date] = mapped_column(Date, index=True)  # data local da jornada
    source: Mapped[str] = mapped_column(String(20), default="app")
    # dentro | fora | sem_localizacao | loja_sem_coordenadas
    location_status: Mapped[str] = mapped_column(String(30))
    distance_m: Mapped[int | None] = mapped_column(Integer, nullable=True)
    client_request_id: Mapped[str] = mapped_column(String(64))


class WfOccurrence(IdMixin, Base):
    """Decisão do gestor sobre a jornada de um dia (atraso, saída antecipada, falta, correção de ponto).

    Não altera a escala nem as marcações. Mudar a decisão grava outra linha e marca a anterior como
    substituída: o histórico fica."""

    __tablename__ = "wf_occurrences"
    __table_args__ = (UniqueConstraint("organization_id", "client_request_id", name="uq_wf_occurrence_idem"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_employees.id"), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(30))
    minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    corrected_kind: Mapped[str | None] = mapped_column(String(20), nullable=True)
    corrected_minute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    decided_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("wf_occurrences.id", name="fk_wf_occurrences_supersedes_id"), nullable=True
    )
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)
    client_request_id: Mapped[str] = mapped_column(String(64))


class WfSubstitution(IdMixin, Base):
    """Cobertura combinada pelo gestor: quem cobre, em que setor e de que hora a que hora.

    Não muda a escala publicada; entra na cobertura do dia (tela Hoje)."""

    __tablename__ = "wf_substitutions"
    __table_args__ = (
        UniqueConstraint("organization_id", "client_request_id", name="uq_wf_substitution_idem"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    sector_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_sectors.id"))
    start_minute: Mapped[int] = mapped_column(Integer)
    end_minute: Mapped[int] = mapped_column(Integer)
    substitute_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_employees.id"))
    from_sector_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("wf_sectors.id", name="fk_wf_substitutions_from_sector_id"), nullable=True
    )
    absent_employee_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("wf_employees.id", name="fk_wf_substitutions_absent_employee_id"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(20))  # remanejar | chamar_de_folga
    extra_minutes: Mapped[int] = mapped_column(Integer, default=0)
    accepted: Mapped[bool] = mapped_column(Boolean)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    client_request_id: Mapped[str] = mapped_column(String(64))


class WfMonthClosing(IdMixin, Base):
    """Fechamento do mês do ponto de uma loja (etapa 6.5): fotografia dos totais apurados por pessoa.

    Nunca é apagado nem sobrescrito. Reabrir marca a versão como reaberta (com motivo); fechar de novo grava
    outra versão. Com o mês fechado, decisões, coberturas e correções de escala daqueles dias
    são recusadas."""

    __tablename__ = "wf_month_closings"
    __table_args__ = (
        UniqueConstraint("store_id", "month", "version", name="uq_wf_closing_version"),
        UniqueConstraint("organization_id", "client_request_id", name="uq_wf_closing_idem"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    month: Mapped[date] = mapped_column(Date, index=True)  # primeiro dia do mês
    version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20))  # fechado | reaberto
    people: Mapped[int] = mapped_column(Integer)
    totals: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    content_hash: Mapped[str] = mapped_column(String(64))
    closed_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reopened_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", name="fk_wf_month_closings_reopened_by"), nullable=True
    )
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reopen_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    reopen_request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    client_request_id: Mapped[str] = mapped_column(String(64))


class WfAdjustmentRequest(IdMixin, Base):
    """Pedido de ajuste feito pela própria pessoa: corrigir uma marcação ou justificar uma falta.

    Não muda marcação nem escala. Aprovado, vira uma decisão em Ocorrências (correção de ponto ou falta
    justificada), registrada por quem aprovou; recusado, fica só o histórico com o motivo."""

    __tablename__ = "wf_adjustment_requests"
    __table_args__ = (UniqueConstraint("organization_id", "client_request_id", name="uq_wf_adjustment_idem"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("stores.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wf_employees.id"), index=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    day: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(30))  # corrigir_marcacao | justificar_falta
    punch_kind: Mapped[str | None] = mapped_column(String(20), nullable=True)
    minute: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), index=True)  # pendente | aprovado | recusado | cancelado
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", name="fk_wf_adjustment_decided_by"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    occurrence_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("wf_occurrences.id", name="fk_wf_adjustment_occurrence"), nullable=True
    )
    client_request_id: Mapped[str] = mapped_column(String(64))
