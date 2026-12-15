"""Busca de coordenadas pelo endereço da loja no OpenStreetMap (Nominatim), isolada neste adaptador.

Só o endereço da loja sai do sistema: nunca dados de pessoas. Uso manual (um botão), uma consulta por vez,
como pede a política de uso do serviço público. O resultado é só sugestão: o admin confere e salva.
"""

from dataclasses import dataclass

import httpx

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "MercadoPilot/1.0 (SysOrdem; geocodificacao de enderecos de lojas)"


class GeocodingError(Exception):
    pass


@dataclass
class Candidate:
    latitude: float
    longitude: float
    label: str


def search(
    street: str | None, city: str | None, state: str | None, postal_code: str | None, timeout: float = 10.0
) -> list[Candidate]:
    params: dict[str, str] = {
        "format": "jsonv2",
        "countrycodes": "br",
        "limit": "3",
        "accept-language": "pt-BR",
    }
    if street:
        params["street"] = street
    if city:
        params["city"] = city
    if state:
        params["state"] = state
    if postal_code:
        params["postalcode"] = postal_code
    try:
        resp = httpx.get(NOMINATIM_URL, params=params, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    except httpx.HTTPError as exc:
        raise GeocodingError(
            "Serviço de mapas indisponível. Tente de novo ou use a localização atual."
        ) from exc
    if resp.status_code != 200:
        raise GeocodingError("Serviço de mapas indisponível. Tente de novo ou use a localização atual.")
    try:
        data = resp.json()
        return [
            Candidate(float(r["lat"]), float(r["lon"]), str(r.get("display_name", ""))[:300]) for r in data
        ]
    except (ValueError, KeyError, TypeError) as exc:
        raise GeocodingError("Resposta inesperada do serviço de mapas.") from exc
