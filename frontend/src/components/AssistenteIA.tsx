import { useState } from "react";
import { Link } from "react-router-dom";

import { api, errorMessage } from "../lib/api";
import { dolar, type RespostaIA, type SituacaoIA } from "../lib/assistente";
import { useUser } from "../lib/auth";
import { podeEditarEscalas } from "../lib/escalas";
import { Secao, useLoad } from "./ui";

/**
 * Botão do assistente de IA (etapa 6.4b). Só para admin e gerente. Quando não dá para usar (sem chave no
 * servidor, desligado, sem limite ou limite atingido) mostra o motivo e, para o admin, o caminho para ligar.
 */
export function AssistenteIA({ titulo, explicacao, botao, pedir }: {
  titulo: string;
  explicacao: string;
  botao: string;
  pedir: () => Promise<RespostaIA>;
}) {
  const user = useUser();
  const situacao = useLoad(
    () => (podeEditarEscalas(user) ? api<SituacaoIA>("/assistant/status") : Promise.resolve(null)),
    [user.id],
  );
  const [resposta, setResposta] = useState<RespostaIA | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const s = situacao.data;
  if (!podeEditarEscalas(user) || !s) return null;

  async function rodar() {
    setOcupado(true);
    setErro(null);
    try {
      setResposta(await pedir());
    } catch (e) {
      setErro(errorMessage(e));
    } finally {
      setOcupado(false);
      void situacao.reload();
    }
  }

  return (
    <Secao marca="ia" titulo={titulo} aberta={!!resposta}
      resumo={s.available ? "Explicação em português simples; não muda nada sozinha" : "Indisponível agora"}>
      <p className="muted small">{explicacao}</p>
      {!s.available ? (
        <div className="notice warn">
          {s.reason}
          {s.link && <> <Link to={s.link.destino}>{s.link.texto}</Link></>}
        </div>
      ) : (
        <button type="button" className="secondary" onClick={rodar} disabled={ocupado}>
          {ocupado ? "Pensando… (pode levar até um minuto)" : botao}
        </button>
      )}
      {erro && <div className="notice warn" role="alert">{erro}</div>}
      {resposta && (
        <div className="resposta-ia">
          <div className="resposta-ia__texto">{resposta.text}</div>
          {resposta.cut && <p className="muted small">A resposta ficou longa e foi cortada no fim.</p>}
          <p className="notice small">{resposta.notice}</p>
          {resposta.used_ai && resposta.cost_usd !== null && (
            <p className="muted small">Custo estimado deste pedido: {dolar(resposta.cost_usd)}</p>
          )}
        </div>
      )}
    </Secao>
  );
}
