import { useState } from "react";

import { Badge, ErrorBox, Loaded, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import {
  NOMES_MODELO, dolar, limiteDigitado, usoDoLimite,
  type Automacoes, type ChaveServico, type SituacaoIA,
} from "../../lib/assistente";
import { quando } from "../../lib/contabilidade";

import { useAcao } from "../escalas/comum";

/** CFG-02 (admin): assistente de IA, automações do n8n (liga/desliga) e chaves de serviço. */
export function AutomacaoPage() {
  const ia = useLoad(() => api<SituacaoIA>("/assistant/status"), []);
  const auto = useLoad(() => api<Automacoes>("/automation/settings"), []);
  const acao = useAcao();
  const [nova, setNova] = useState<(ChaveServico & { key: string }) | null>(null);

  return (
    <Shell title="Automação e IA" subtitle="Assistente de IA e avisos pelo n8n" back="/configuracao" icon="configuracao"
      help="Tudo começa desligado. A IA só explica e resume; quem decide e publica é sempre uma pessoa.">
      {acao.erro && <ErrorBox message={acao.erro} />}
      <Loaded state={ia}>
        {(s) => (
          <AssistenteConfig s={s} ocupado={acao.ocupado}
            salvar={(enabled, limite) => acao.rodar(async () => {
              await api("/assistant/settings", { method: "PUT", body: { enabled, monthly_limit_usd: limite } });
              await ia.reload();
            })} />
        )}
      </Loaded>
      <Loaded state={auto}>
        {(a) => (
          <>
            <Secao marca={2} titulo="Avisos automáticos (n8n)"
              resumo={`${a.automations.filter((x) => x.enabled).length} de ${a.automations.length} ligado(s)`}>
              <p className="muted small">
                O n8n lê estes avisos pela API e manda a mensagem pelo canal que você escolher (e-mail, WhatsApp).
                Nada é enviado pelo MercadoPilot. Ligue só depois de montar o fluxo no n8n.
              </p>
              <ul className="plain stack-tight">
                {a.automations.map((x) => (
                  <li key={x.key} className="line linha-automacao">
                    <div className="grow">
                      <strong>{x.title}</strong>
                      <div className="muted small">{x.description}</div>
                      <code className="small">GET {x.feed}</code>
                    </div>
                    <label className="interruptor">
                      <input type="checkbox" role="switch" aria-label={x.title} checked={x.enabled} disabled={acao.ocupado}
                        onChange={(e) => acao.rodar(async () => {
                          await api(`/automation/settings/${x.key}`, { method: "PUT", body: { enabled: e.target.checked } });
                          await auto.reload();
                        })} />
                      <span>{x.enabled ? "Ligado" : "Desligado"}</span>
                    </label>
                  </li>
                ))}
              </ul>
            </Secao>

            <Secao marca={3} titulo="Chave do n8n"
              resumo={a.keys.filter((k) => !k.revoked_at).length ? `${a.keys.filter((k) => !k.revoked_at).length} chave(s) ativa(s)` : "Nenhuma chave"}>
              <p className="muted small">
                O n8n se identifica com esta chave no cabeçalho <code>{a.header}</code>. Ela só lê os avisos acima.
                Guarde-a direto na credencial do n8n: depois de fechar, não dá para ver de novo.
              </p>
              {nova && (
                <div className="notice ok">
                  <strong>Chave criada. Copie agora: ela não aparece de novo.</strong>
                  <code className="chave-servico">{nova.key}</code>
                  <div className="row">
                    <button type="button" className="secondary" onClick={() => void navigator.clipboard?.writeText(nova.key)}>Copiar</button>
                    <button type="button" className="link" onClick={() => setNova(null)}>Já guardei, fechar</button>
                  </div>
                </div>
              )}
              <NovaChave ocupado={acao.ocupado} criar={(nome) => acao.rodar(async () => {
                setNova(await api<ChaveServico & { key: string }>("/automation/keys", { method: "POST", body: { name: nome } }));
                await auto.reload();
              })} />
              <ul className="plain stack-tight">
                {a.keys.map((k) => (
                  <li key={k.id} className="line">
                    <div className="grow">
                      <strong>{k.name}</strong> <code className="small">{k.prefix}…</code>
                      <div className="muted small">
                        Criada {quando(k.created_at)} · {k.last_used_at ? `último uso ${quando(k.last_used_at)}` : "nunca usada"}
                      </div>
                    </div>
                    {k.revoked_at ? <Badge status="cancelled" label="Revogada" /> : (
                      <button type="button" className="link" disabled={acao.ocupado}
                        onClick={() => window.confirm(`Revogar a chave "${k.name}"? O n8n que usa esta chave para de funcionar.`)
                          && acao.rodar(async () => {
                            await api(`/automation/keys/${k.id}/revoke`, { method: "POST" });
                            await auto.reload();
                          })}>Revogar</button>
                    )}
                  </li>
                ))}
              </ul>
            </Secao>
          </>
        )}
      </Loaded>
    </Shell>
  );
}

function AssistenteConfig({ s, ocupado, salvar }: {
  s: SituacaoIA; ocupado: boolean; salvar: (enabled: boolean, limite: string) => Promise<boolean>;
}) {
  const [ligado, setLigado] = useState(s.enabled);
  const [limite, setLimite] = useState(Number(s.monthly_limit_usd) ? Number(s.monthly_limit_usd).toFixed(2).replace(".", ",") : "");
  const valor = limiteDigitado(limite || "0");
  const uso = usoDoLimite(s);
  return (
    <Secao marca={1} titulo="Assistente de IA" aberta={!s.available}
      resumo={s.available ? `Ligado · ${dolar(s.spent_month_usd)} de ${dolar(s.monthly_limit_usd)} no mês` : s.reason ?? "Desligado"}>
      <p className="muted small">
        Explica os conflitos da escala e resume a semana do ponto em português simples. Os nomes das pessoas
        não saem do servidor: a IA recebe "Pessoa 1", "Pessoa 2"… e só números. Nada muda sem você.
      </p>
      {!s.installed && (
        <div className="notice warn">
          Falta instalar a chave da API de IA no servidor (arquivo de segredos). Isso é feito por quem cuida do servidor,
          seguindo o passo "Assistente de IA" de docs/IMPLANTACAO.md. Depois, volte aqui para ligar.
        </div>
      )}
      <p className="small">Modelo: <strong>{NOMES_MODELO[s.model] ?? s.model}</strong></p>
      <label className="interruptor">
        <input type="checkbox" role="switch" aria-label="Assistente de IA" checked={ligado} disabled={ocupado} onChange={(e) => setLigado(e.target.checked)} />
        <span>{ligado ? "Assistente ligado" : "Assistente desligado"}</span>
      </label>
      <label>Limite de gasto por mês (US$)
        <input inputMode="decimal" value={limite} placeholder="Ex.: 10,00" onChange={(e) => setLimite(e.target.value)} />
      </label>
      {valor === null && <p className="notice warn small">Digite um valor entre 0 e 1000, com até 2 casas (ex.: 10,00).</p>}
      <p className="muted small">
        Gasto neste mês: <strong>{dolar(s.spent_month_usd)}</strong>
        {Number(s.monthly_limit_usd) > 0 && <> ({uso}% do limite)</>}. Ao chegar no limite, o assistente para até o mês seguinte.
        O valor é uma estimativa; a cobrança real vem da conta da API.
      </p>
      <button type="button" disabled={ocupado || valor === null} onClick={() => valor !== null && void salvar(ligado, valor)}>
        Salvar
      </button>
    </Secao>
  );
}

function NovaChave({ ocupado, criar }: { ocupado: boolean; criar: (nome: string) => Promise<boolean> }) {
  const [nome, setNome] = useState("");
  return (
    <form className="row" onSubmit={(e) => {
      e.preventDefault();
      void criar(nome.trim()).then((ok) => ok && setNome(""));
    }}>
      <input className="grow" value={nome} placeholder="Nome (ex.: n8n da VPS)" maxLength={60} onChange={(e) => setNome(e.target.value)} />
      <button type="submit" disabled={ocupado || nome.trim().length < 2}>Criar chave</button>
    </form>
  );
}
