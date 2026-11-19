"""Janela de relevância (T055, FR-010/011) — função pura.

Recebe TODOS os grupos de pedido do cliente e devolve os que entram no caso, cada um com o
`cd_regra_janela` que o fez entrar:

- (a) `citado`: o grupo que contém um código citado entra sempre (mesmo fora do prazo, mesmo posterior
  à 1ª mensagem); fora do prazo → `fl_fora_garantia`.
- (a2) compra feita até `janela_leva_dias` (7) dias antes ou depois de uma citada entra junto (`perto_do_citado`):
  o cliente cita um código, mas fala da compra como um todo (ex.: comprou outro produto um dia depois). Compra mais
  distante é outra leva e segue as regras abaixo. Decisão do Gabriel (02/10).
- (b) grupo comprado depois da 1ª mensagem do cliente fica fora.
- (c) compra única do cliente (a única até a 1ª mensagem) entra com qualquer idade (`unico_do_cliente`, com
  `fl_fora_garantia` se tiver mais de `janela_garantia_dias`). Decisão do Gabriel (02/10): "se é a única compra que ela
  fez e chama depois de seis meses, é o pedido que ela quer tratar"; o atendimento trata como fora da garantia.
- (d) cada grupo restante na janela recebe a pergunta sim/não do Jev (`pergunta_vinculo`, injetada:
  devolve P(sim)); entra com `na_janela_confirmado` se P >= `corte`. Se nada entrou (nem citado nem
  confirmado), entram TODOS os grupos restantes da janela (`na_duvida_todos`; C14, decisão do Gabriel em 01/10:
  todo esse dinheiro está em jogo e pode ser disputado). Substitui o antigo `caixa_padrao` (pedido do produto da caixa).
- (e) sem compra nenhuma na janela, nada citado e mais de uma compra antiga: o Jev recebe a mesma pergunta para cada
  compra antiga e entra a que ele confirmar (`confirmado_antigo`); se ele não confirmar nenhuma, entra a mais recente
  (`mais_recente`). Decisão do Gabriel (02/10). Grupos de (c) e (e) levam `fl_fora_garantia`.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

CITADO = "citado"
UNICO_DO_CLIENTE = "unico_do_cliente"
NA_JANELA_CONFIRMADO = "na_janela_confirmado"
CAIXA_PADRAO = "caixa_padrao"  # regra antiga (até 01/10), substituída por NA_DUVIDA_TODOS
NA_DUVIDA_TODOS = "na_duvida_todos"
PERTO_DO_CITADO = "perto_do_citado"
CONFIRMADO_ANTIGO = "confirmado_antigo"
MAIS_RECENTE = "mais_recente"

JANELA_GARANTIA_DIAS = 60
JANELA_LEVA_DIAS = 7  # compra a até 7 dias da citada entra junto (02/10)
CORTE_VINCULO = 0.5

_SUFIXO = re.compile(r"-[BL]\d+$", re.IGNORECASE)


@dataclass(frozen=True)
class GrupoCandidato:
    cd_gateway: str
    id_grupo_pedido: str
    dt_compra_utc: datetime
    ids_pedido_citavel: tuple[str, ...] = ()
    id_produto_casa: str | None = None
    nm_produto_casa: str | None = None
    vl_em_jogo_usd: float | None = None
    extras: dict = field(default_factory=dict, compare=False, hash=False)


@dataclass(frozen=True)
class GrupoNaJanela:
    grupo: GrupoCandidato
    cd_regra_janela: str
    fl_fora_garantia: bool = False
    vl_prob_vinculo: float | None = None


def codigo_normalizado(codigo: str) -> str:
    """Código citado sem espaços, maiúsculo e sem sufixo -B00n/-L00n (igual a ids_pedido_citavel)."""
    return _SUFIXO.sub("", codigo.strip().upper())


def _norm_txt(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def _eh_citado(g: GrupoCandidato, citados: set[str]) -> bool:
    codigos = {codigo_normalizado(c) for c in (*g.ids_pedido_citavel, g.id_grupo_pedido) if c}
    return bool(codigos & citados)


def _eh_da_caixa(g: GrupoCandidato, produto_caixa: str | None) -> bool:
    if not produto_caixa:
        return False
    alvo = _norm_txt(produto_caixa)
    return alvo in {_norm_txt(g.id_produto_casa), _norm_txt(g.nm_produto_casa)}


def aplicar_janela(
    grupos: Sequence[GrupoCandidato],
    dt_primeira_msg_cliente_utc: datetime,
    pergunta_vinculo: Callable[[GrupoCandidato], float],
    codigos_citados: Iterable[str] = (),
    produto_caixa: str | None = None,
    janela_garantia_dias: int = JANELA_GARANTIA_DIAS,
    corte: float = CORTE_VINCULO,
    janela_leva_dias: int = JANELA_LEVA_DIAS,
) -> list[GrupoNaJanela]:
    """Devolve os grupos ligados ao caso, na ordem de `grupos`. Lista vazia = sem_grupo_na_janela."""
    citados = {codigo_normalizado(c) for c in codigos_citados if c and c.strip()}
    limite = dt_primeira_msg_cliente_utc - timedelta(days=janela_garantia_dias)

    entram: dict[int, GrupoNaJanela] = {}
    previos: list[int] = []  # compras não citadas até a 1ª mensagem
    for i, g in enumerate(grupos):
        if _eh_citado(g, citados):  # (a)
            entram[i] = GrupoNaJanela(g, CITADO, g.dt_compra_utc < limite)
        elif g.dt_compra_utc <= dt_primeira_msg_cliente_utc:  # (b) a compra posterior fica fora
            previos.append(i)
    datas_citadas = [grupos[i].dt_compra_utc for i in entram]
    for i in list(previos):  # (a2) a mesma leva da citada
        if any(abs(grupos[i].dt_compra_utc - d) <= timedelta(days=janela_leva_dias) for d in datas_citadas):
            entram[i] = GrupoNaJanela(grupos[i], PERTO_DO_CITADO, grupos[i].dt_compra_utc < limite)
            previos.remove(i)
    if not entram and len(previos) == 1:  # (c) compra única, qualquer idade
        i = previos[0]
        return [GrupoNaJanela(grupos[i], UNICO_DO_CLIENTE, grupos[i].dt_compra_utc < limite)]
    na_janela = [i for i in previos if grupos[i].dt_compra_utc >= limite]
    antigos = [i for i in previos if grupos[i].dt_compra_utc < limite]

    probs: dict[int, float] = {}
    for i in na_janela:  # (d)
        probs[i] = float(pergunta_vinculo(grupos[i]))
        if probs[i] >= corte:
            entram[i] = GrupoNaJanela(grupos[i], NA_JANELA_CONFIRMADO, False, probs[i])
    if not entram and na_janela:  # na dúvida, entram todos os da janela (C14)
        for i in na_janela:
            entram[i] = GrupoNaJanela(grupos[i], NA_DUVIDA_TODOS, False, probs.get(i))

    if not entram and not na_janela and antigos:  # (e) só compras antigas: o Jev escolhe; sem resposta, a mais recente
        for i in antigos:
            probs[i] = float(pergunta_vinculo(grupos[i]))
            if probs[i] >= corte:
                entram[i] = GrupoNaJanela(grupos[i], CONFIRMADO_ANTIGO, True, probs[i])
        if not entram:
            i = max(antigos, key=lambda k: (grupos[k].dt_compra_utc, grupos[k].id_grupo_pedido))
            entram[i] = GrupoNaJanela(grupos[i], MAIS_RECENTE, True, probs.get(i))

    return [entram[i] for i in sorted(entram)]
