import { useState, type FormEvent } from "react";

import { ErrorBox } from "../../components/ui";
import { api, errorMessage } from "../../lib/api";
import type { Store } from "../../lib/types";

interface Candidato { latitude: number; longitude: number; label: string }

const formatarCnpj = (c: string) => c.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, "$1.$2.$3/$4-$5");
const formatarCep = (c: string) => c.replace(/^(\d{5})(\d{3})$/, "$1-$2");

/**
 * Cadastro da unidade: CNPJ, endereço e coordenadas. As coordenadas servem para o ponto pelo celular (etapa 6.4):
 * a marcação só vale perto da loja. "Buscar no mapa" sugere pelo endereço; "Usar minha localização" usa o GPS
 * de quem está na loja. Nada é salvo sem a pessoa conferir e tocar em Salvar.
 */
export function EnderecoLoja({ store, onChanged }: { store: Store; onChanged: () => void | Promise<void> }) {
  const [aberto, setAberto] = useState(false);
  const [f, setF] = useState(() => ({
    cnpj: store.cnpj ? formatarCnpj(store.cnpj) : "", street: store.street ?? "", district: store.district ?? "",
    city: store.city ?? "", state: store.state ?? "", postal_code: store.postal_code ? formatarCep(store.postal_code) : "",
    latitude: store.latitude != null ? String(store.latitude) : "", longitude: store.longitude != null ? String(store.longitude) : "",
    clock_radius_m: String(store.clock_radius_m ?? 150),
  }));
  const [erro, setErro] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [candidatos, setCandidatos] = useState<Candidato[]>([]);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function rodar(acao: () => Promise<void>) {
    setOcupado(true);
    setErro(null);
    setAviso(null);
    try { await acao(); } catch (err) { setErro(errorMessage(err)); } finally { setOcupado(false); }
  }

  const salvar = () => api<Store>(`/stores/${store.id}`, {
    method: "PATCH",
    body: {
      cnpj: f.cnpj, street: f.street, district: f.district, city: f.city, state: f.state, postal_code: f.postal_code,
      latitude: f.latitude === "" ? null : Number(f.latitude.replace(",", ".")),
      longitude: f.longitude === "" ? null : Number(f.longitude.replace(",", ".")),
      clock_radius_m: Number(f.clock_radius_m),
    },
  });

  const temLocal = store.latitude != null && store.longitude != null;
  if (!aberto) {
    return (
      <div className="stack-tight">
        <span className="muted small">
          {store.city ? `${store.street ?? ""}${store.street ? ", " : ""}${store.city}${store.state ? `/${store.state}` : ""}` : "Endereço não cadastrado"}
          {" · "}{temLocal ? "localização definida" : "sem localização (o ponto pelo celular precisa dela)"}
        </span>
        <button className="pequeno fit" onClick={() => setAberto(true)}>Endereço, CNPJ e localização</button>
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
      <h3>Endereço e localização</h3>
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
