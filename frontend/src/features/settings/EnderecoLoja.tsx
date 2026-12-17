import { useEffect, useState, type FormEvent } from "react";

import { ErrorBox } from "../../components/ui";
import { api, errorMessage } from "../../lib/api";
import type { Store } from "../../lib/types";

/** Coordenada colada do mapa vem com 15 casas; o servidor guarda 6 (precisão de cerca de 10 cm). */
function coordenada(texto: string): number | string | null {
  if (texto.trim() === "") return null;
  const n = Number(texto.trim().replace(",", "."));
  // Texto que não é número segue como está, para o servidor recusar com aviso, em vez de virar campo vazio.
  return Number.isFinite(n) ? Number(n.toFixed(6)) : texto;
}

interface Candidato { latitude: number; longitude: number; label: string }

/** Cadastro da empresa no ERP (GET /stores/{id}/erp-data): só leitura, nada é gravado sem Salvar. */
interface DadosErp {
  trade_name: string | null; legal_name: string | null; cnpj: string | null; street: string | null;
  district: string | null; city: string | null; state: string | null; postal_code: string | null;
}

const formatarCnpj = (c: string) => c.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, "$1.$2.$3/$4-$5");
const formatarCep = (c: string) => c.replace(/^(\d{5})(\d{3})$/, "$1-$2");

/**
 * Cadastro da unidade: nome, CNPJ, endereço e coordenadas. Nome, CNPJ e endereço vêm do SysOrdem ERP
 * (empresa do token, só leitura): ao abrir sem nada cadastrado, o formulário já chega preenchido. As coordenadas servem para o ponto pelo celular (etapa 6.4):
 * a marcação só vale perto da loja. "Buscar no mapa" sugere pelo endereço; "Usar minha localização" usa o GPS
 * de quem está na loja. Nada é salvo sem a pessoa conferir e tocar em Salvar.
 */
export function EnderecoLoja({ store, onChanged }: { store: Store; onChanged: () => void | Promise<void> }) {
  const [aberto, setAberto] = useState(false);
  const [f, setF] = useState(() => ({
    name: store.name, cnpj: store.cnpj ? formatarCnpj(store.cnpj) : "", street: store.street ?? "", district: store.district ?? "",
    city: store.city ?? "", state: store.state ?? "", postal_code: store.postal_code ? formatarCep(store.postal_code) : "",
    latitude: store.latitude != null ? String(store.latitude) : "", longitude: store.longitude != null ? String(store.longitude) : "",
    clock_radius_m: String(store.clock_radius_m ?? 150),
  }));
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [candidatos, setCandidatos] = useState<Candidato[]>([]);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const [doErp, setDoErp] = useState<"buscando" | "ok" | null>(null);

  async function trazerDoErp() {
    setDoErp("buscando");
    setErro(null);
    setAviso(null);
    try {
      const d = await api<DadosErp>(`/stores/${store.id}/erp-data`);
      setF((atual) => ({
        ...atual,
        name: d.trade_name || d.legal_name || atual.name,
        cnpj: d.cnpj ? formatarCnpj(d.cnpj) : atual.cnpj,
        street: d.street ?? atual.street, district: d.district ?? atual.district,
        city: d.city ?? atual.city, state: d.state ?? atual.state,
        postal_code: d.postal_code ? formatarCep(d.postal_code) : atual.postal_code,
      }));
      setDoErp("ok");
    } catch (err) {
      setDoErp(null);
      setErro(`Não foi possível trazer os dados do ERP: ${errorMessage(err)} Preencha à mão, se preferir.`);
    }
  }

  // Loja ainda sem cadastro: já abre com os dados do ERP para a pessoa só conferir.
  useEffect(() => {
    if (aberto && !store.cnpj && !store.city && doErp === null) void trazerDoErp();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [aberto]);

  async function rodar(acao: () => Promise<void>) {
    setOcupado(true);
    setErro(null);
    setAviso(null);
    try { await acao(); } catch (err) { setErro(errorMessage(err)); } finally { setOcupado(false); }
  }

  const salvar = () => api<Store>(`/stores/${store.id}`, {
    method: "PATCH",
    body: {
      name: f.name, cnpj: f.cnpj, street: f.street, district: f.district, city: f.city, state: f.state, postal_code: f.postal_code,
      latitude: coordenada(f.latitude),
      longitude: coordenada(f.longitude),
      clock_radius_m: Number(f.clock_radius_m),
    },
  });

  const temLocal = store.latitude != null && store.longitude != null;
  if (!aberto) {
    const endereco = store.city
      ? `${store.street ?? ""}${store.street ? " · " : ""}${store.district ? `${store.district} · ` : ""}${store.city}${store.state ? `/${store.state}` : ""}`
      : null;
    return (
      <div className="ficha">
        <dl className="ficha__dados">
          <div><dt>CNPJ</dt><dd>{store.cnpj ? formatarCnpj(store.cnpj) : <span className="falta">Não cadastrado</span>}</dd></div>
          <div><dt>Endereço</dt><dd>{endereco ?? <span className="falta">Não cadastrado</span>}</dd></div>
          <div><dt>Localização</dt><dd>{temLocal ? "Definida" : <span className="falta">Falta (o ponto pelo celular precisa dela)</span>}</dd></div>
        </dl>
        <button className={store.city && temLocal ? "pequeno fit" : "primary fit"} onClick={() => setAberto(true)}>
          {store.city ? "Editar dados da loja" : "Cadastrar dados da loja"}
        </button>
      </div>
    );
  }
  return (
    <form className="stack" onSubmit={(e: FormEvent) => {
      e.preventDefault();
      void rodar(async () => {
        await salvar();
        await onChanged();
        setAberto(false);
      });
    }}>
      <h3>Dados da loja</h3>
      <div className={`erp-origem${doErp === "ok" ? " erp-origem--ok" : ""}`} role="status">
        <span className="grow">
          {doErp === "buscando" ? "Buscando os dados no SysOrdem ERP…"
            : doErp === "ok" ? "Dados trazidos do SysOrdem ERP. Confira e toque em Salvar."
            : "Nome, CNPJ e endereço podem vir do cadastro da empresa no SysOrdem ERP."}
        </span>
        <button type="button" className="pequeno" disabled={doErp === "buscando"} onClick={() => void trazerDoErp()}>
          {doErp === "ok" ? "Buscar de novo" : "Trazer do ERP"}
        </button>
      </div>
      <label>
        Nome da loja
        <input required maxLength={200} value={f.name} onChange={set("name")} />
      </label>
      <label>
        CNPJ da loja
        <input inputMode="numeric" maxLength={18} placeholder="00.000.000/0000-00" value={f.cnpj} onChange={set("cnpj")} />
      </label>
      <label>
        Rua e número
        <input maxLength={200} value={f.street} onChange={set("street")} />
      </label>
      <div className="fields">
        <label>
          Bairro
          <input maxLength={100} value={f.district} onChange={set("district")} />
        </label>
        <label>
          CEP
          <input inputMode="numeric" maxLength={9} placeholder="00000-000" value={f.postal_code} onChange={set("postal_code")} />
        </label>
        <label>
          Cidade
          <input maxLength={100} value={f.city} onChange={set("city")} />
        </label>
        <label>
          UF
          <input maxLength={2} placeholder="PA" value={f.state} onChange={(e) => setF({ ...f, state: e.target.value.toUpperCase() })} />
        </label>
      </div>
      <h3>Localização para o ponto</h3>
      <p className="muted small">O ponto pelo celular só vale perto da loja. Busque pelo endereço ou, estando na loja, use a localização do aparelho.</p>
      <div className="acoes">
        <button type="button" className="pequeno" disabled={ocupado} onClick={() => void rodar(async () => {
          // O servidor busca pelo endereço salvo: salva primeiro o que foi digitado.
          await salvar();
          const achados = await api<Candidato[]>(`/stores/${store.id}/geocode`, { method: "POST" });
          setCandidatos(achados);
          if (achados.length === 0) setAviso("O mapa não achou esse endereço. Confira o texto ou use a localização atual, estando na loja.");
        })}>Buscar no mapa pelo endereço</button>
        <button type="button" className="pequeno" disabled={ocupado} onClick={() => {
          if (!("geolocation" in navigator)) { setErro("Este aparelho não informa a localização."); return; }
          setOcupado(true);
          navigator.geolocation.getCurrentPosition(
            (pos) => {
              setOcupado(false);
              setF({ ...f, latitude: pos.coords.latitude.toFixed(6), longitude: pos.coords.longitude.toFixed(6) });
              setAviso(`Localização atual usada (precisão de cerca de ${Math.round(pos.coords.accuracy)} m). Confira e salve.`);
            },
            () => { setOcupado(false); setErro("Não foi possível ler a localização. Permita o acesso à localização e tente de novo."); },
            { enableHighAccuracy: true, timeout: 15000 },
          );
        }}>Usar minha localização atual</button>
      </div>
      {candidatos.length > 0 && (
        <ul className="plain card">
          {candidatos.map((c) => (
            <li key={`${c.latitude},${c.longitude}`}>
              <button type="button" className="row-button" onClick={() => {
                setF({ ...f, latitude: c.latitude.toFixed(6), longitude: c.longitude.toFixed(6) });
                setCandidatos([]);
                setAviso("Ponto escolhido. Confira no mapa e salve.");
              }}>
                <strong>Usar este ponto</strong>
                <span className="muted small">{c.label}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="fields">
        <label>
          Latitude
          <input inputMode="decimal" value={f.latitude} onChange={set("latitude")} />
        </label>
        <label>
          Longitude
          <input inputMode="decimal" value={f.longitude} onChange={set("longitude")} />
        </label>
      </div>
      {f.latitude && f.longitude && (
        <a className="small" target="_blank" rel="noreferrer"
          href={`https://www.openstreetmap.org/?mlat=${encodeURIComponent(f.latitude)}&mlon=${encodeURIComponent(f.longitude)}#map=18/${encodeURIComponent(f.latitude)}/${encodeURIComponent(f.longitude)}`}>
          Conferir o ponto no mapa
        </a>
      )}
      <label>
        Distância máxima para marcar o ponto (metros)
        <input type="number" inputMode="numeric" min={30} max={2000} required value={f.clock_radius_m} onChange={set("clock_radius_m")} />
      </label>
      {aviso && <p className="notice" role="status">{aviso}</p>}
      {erro && <ErrorBox message={erro} />}
      <div className="row">
        <button className="voltar" type="button" onClick={() => setAberto(false)}><span aria-hidden>←</span> Voltar</button>
        <button className="primary grow" disabled={ocupado}>Salvar</button>
      </div>
    </form>
  );
}
