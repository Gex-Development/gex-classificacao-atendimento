"""Etapa da Ficha do Pedido (T053 + T059; US2 cenários 1–11).

Para cada caso tocado no ciclo (`ctx.caso_por_conversa`):

1. **Cliente** (T053): e-mail e depois telefone do contato (hashes de `normaliza`), buscados no lake
   numa ÚNICA chamada `pedidos_por_chaves` por ciclo (todos os contatos do ciclo; janela de compra
   = 1ª mensagem de cliente mais antiga − 180 dias até hoje). Semântica de `resolver_cliente`:
   chave com mais de um `id_cliente` → `ambiguo`, sem ficha.
   Sem match pelo contato → **pessoa** (motor/pessoa.py): hashes dos outros contatos da mesma pessoa e o cliente do
   lake já achado em outra conversa dela, na janela (`cd_chave_match = outra_conversa`).
   Ainda sem match → gancho da extração por LLM (`extrair_candidatos`, T054, outro módulo),
   testando os candidatos na ordem pedido → e-mail → telefone (uma 2ª chamada ao lake por ciclo,
   só com os candidatos).
2. **Janela** (T055): `aplicar_janela` com a pergunta de vínculo ao Jev (regra d). Códigos citados =
   códigos do próprio cliente que aparecem no texto da conversa (checagem local contra
   `ids_pedido_citavel`, sem LLM) + o código extraído, se foi ele que abriu o match.
3. **Autor do estorno** (T059): notas da BuyGoods (`autor_estorno.sql`) dos pedidos dos grupos que
   entraram, classificadas por `autor.classificar`; cada evento recebe a nota do mesmo pedido com a
   data mais próxima.
4. **Regras de dinheiro** (T057) por grupo, com a 1ª mensagem do cliente e a nossa 1ª resposta humana.
5. **Nova tentativa**: caso sem pedido em andamento (48 h) é refeito a cada ciclo, sem LLM (o pedido pode chegar ao
   lake minutos depois da mensagem); caso real que nunca passou pela Ficha (ciclo que falhou) também entra.
6. **Gravação**: `fct_ficha_pedido` (caso × grupo), `dim_caso.id_cliente`/`cd_origem`, lançamentos
   `evento_banco` em `fct_caso_lancamento` (nr_seq 1..999, refeitos a cada ciclo; o Extrato usa
   ≥ 1001) e `fct_caso_extrato.cd_motivo_sem_pedido` (só essa coluna).

PII (constituição VII): e-mail/telefone do contato só viram hash aqui e nunca são gravados nem
logados. O texto da conversa vai ao Jev só mascarado (`state.montar`, ZDR em `jev.decidir`).
Nada com cara de e-mail/telefone é gravado: o e-mail do agente Gex vira `id_agente` + nome, e o
`id_evento` (hash hex) fica fora do JSON gravado.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from motor.config import paralelo
from motor.identificacao import autor as autor_mod
from motor.identificacao.janela import GrupoCandidato, GrupoNaJanela, aplicar_janela, codigo_normalizado
from motor.identificacao.match import AMBIGUO, MATCH, SEM_CHAVE, ResultadoMatch, resolver_cliente
from motor.identificacao.normaliza import hs_telefone10, id_cliente
from motor.regras.dinheiro import eh_disputa, regras_caso

DESDE_HISTORICO = date(2025, 1, 1)  # a busca no lake cobre o histórico todo (01/10): o cliente é achado sempre
MAX_ARRAY_ATHENA = 250  # limite do Athena: 254 argumentos por ARRAY[...]
NR_SEQ_MAX_BANCO = 999  # o Extrato (motor/extrato.py) usa nr_seq >= 1001
SEM_GRUPO_NA_JANELA = "sem_grupo_na_janela"
SEM_INFORMACAO = "sem_informacao"
ORDEM_EXTRACAO = {"pedido": 0, "email": 1, "telefone": 2}
CHAVE_EXTRACAO = {"pedido": "extracao_pedido", "email": "extracao_email", "telefone": "extracao_telefone"}
CHAVE_PESSOA = "outra_conversa"
CHAVE_MESMO_TELEFONE = "mesmo_telefone"  # cadastro com o mesmo telefone no lake (C1)
CHAVE_CODIGO_TEXTO = "codigo_no_texto"  # código de pedido escrito na conversa, pelo padrão, sem LLM (C3)
CHAVE_CAMPO = "campo_conversa"  # nº do pedido ou e-mail do campo da conversa no Chatwoot (C16)


def codigos_do_campo(valor: str | None) -> list[str]:
    """`order_number` do Chatwoot (pode ter vários, separados por vírgula, espaço ou barra) → códigos normalizados."""
    from motor.identificacao.extracao import normalizar_pedido

    out = []
    for parte in re.split(r"[,;/|\s]+", str(valor or "")):
        c = normalizar_pedido(parte)
        if c and len(c) >= 5 and any(ch.isdigit() for ch in c) and c not in out:
            out.append(c)
    return out

PERGUNTA_VINCULO = {
    "vinculo_pedido": {
        "tipo": "noul",
        "instrucao": (
            "Read the whole conversation. The order in `order_summary` is one of the customer's recent "
            "orders. Is this conversation about this order (product, date, value)?"
        ),
        "criterios": {
            "true": (
                "The customer talks about this order: same product, or a date/value that fits it, or asks "
                "to cancel/refund everything they bought."
            ),
            "false": "The conversation is about another product or order, or nothing links it to this order.",
        },
    }
}


# ---------------------------------------------------------------- tipos


@dataclass
class CasoFicha:
    id_caso: int
    msgs: list  # MensagemCW do caso, em ordem
    contatos: list[dict]  # {email, telefone} SÓ em memória
    dt0: datetime  # 1ª mensagem do cliente
    dt_resposta: datetime | None  # nossa 1ª resposta humana depois de dt0
    canal: str = "email"
    produto_caixa: str | None = None
    id_contatos: list[int] = field(default_factory=list)
    codigos_campo: list[str] = field(default_factory=list)  # nº do pedido do campo da conversa no Chatwoot (C16)
    sem_extracao: bool = False  # nova tentativa: o texto não mudou, a extração daria o mesmo


@dataclass
class ResultadoFicha:
    id_caso: int
    cd_status: str  # match · ambiguo · sem_chave · sem_grupo_na_janela
    id_cliente: str | None = None
    cd_chave_match: str | None = None
    linhas: list[dict] = field(default_factory=list)  # fct_ficha_pedido
    lancamentos: list[dict] = field(default_factory=list)  # fct_caso_lancamento (evento_banco)
    dinheiro: Any = None  # DinheiroCaso
    outros: dict[str, str] = field(default_factory=dict)  # outros cadastros da pessoa: {id_cliente: cd_ligacao} (C1/C3)
    ligacao_grupo: dict[tuple[str, str], str] = field(default_factory=dict)  # grupo de outro cadastro → como entrou

    @property
    def cd_motivo_sem_pedido(self) -> str | None:
        return None if self.linhas else (self.cd_status if self.cd_status != MATCH else SEM_GRUPO_NA_JANELA)


# ---------------------------------------------------------------- utilitários


def _dt(v) -> datetime | None:
    if v is None:
        return None
    try:
        import pandas as pd

        if v is pd.NaT or (not isinstance(v, str | datetime) and pd.isna(v)):
            return None
        if isinstance(v, pd.Timestamp):
            v = v.to_pydatetime()
    except (ImportError, TypeError, ValueError):
        pass
    if isinstance(v, str):
        v = datetime.fromisoformat(v.replace("Z", "+00:00"))
    if v.tzinfo is not None:
        v = v.astimezone(UTC).replace(tzinfo=None)
    return v


def _v(v):
    """NaN/NaT/None → None; numpy escalar → Python."""
    if v is None:
        return None
    try:
        import pandas as pd

        if not isinstance(v, str | list | dict) and pd.isna(v):
            return None
    except (ImportError, TypeError, ValueError):
        pass
    return v.item() if hasattr(v, "item") else v


def _json(v) -> Any:
    v = _v(v)
    if v is None or isinstance(v, list | dict):
        return v
    return json.loads(v)


def _iso(dt: datetime | None) -> str | None:
    # 'T' entre data e hora: evita que a data pareça telefone no gate de PII
    return dt.replace(microsecond=0).isoformat() if dt else None


# ---------------------------------------------------------------- casos do ciclo


def casos_do_ciclo(ctx, nao_humanos: Iterable[int] = ()) -> list[CasoFicha]:
    from motor.fontes.espelho import _dt as dt_cw

    nao_humanos = set(nao_humanos)
    por_caso: dict[int, list[int]] = {}
    for conv, caso in ctx.caso_por_conversa.items():
        por_caso.setdefault(caso, []).append(conv)
    out = []
    for caso, convs in sorted(por_caso.items()):
        convs = sorted(convs)
        msgs = sorted((m for c in convs for m in ctx.historico.get(c, [])), key=lambda m: (m.dt_utc, m.id))
        cli = [m for m in msgs if m.autor == "cliente"]
        if not cli:
            continue
        dt0 = dt_cw(cli[0].dt_utc)
        resp = next(
            (
                dt_cw(m.dt_utc)
                for m in msgs
                if m.autor == "agente"
                and m.id_agente is not None
                and m.id_agente not in nao_humanos
                and dt_cw(m.dt_utc) >= dt0
            ),
            None,
        )
        metas = [ctx.conversas.get(c, {}) for c in convs]
        contatos = [ctx.contatos[m["contact_id"]] for m in metas if m.get("contact_id") in ctx.contatos]
        # C16: o e-mail do campo da conversa é mais uma chave de e-mail; o nº do pedido do campo, código citado
        atribs = [m.get("atributos") or {} for m in metas]
        contatos += [{"email": e, "telefone": None, "origem": "campo"}
                     for e in sorted({str(a["customer_email"]).strip() for a in atribs if a.get("customer_email")})]
        cods_campo = sorted({x for a in atribs for x in codigos_do_campo(a.get("order_number"))})
        meta = metas[0] if metas else {}
        ids_ct = sorted({m["contact_id"] for m in metas if m.get("contact_id")})
        out.append(
            CasoFicha(caso, msgs, contatos, dt0, resp, meta.get("cd_canal", "email"), meta.get("nm_caixa"), ids_ct,
                      cods_campo)
        )
    return out


# ---------------------------------------------------------------- índice do lake


MAX_EMAILS_TELEFONE = 3  # trava contra telefone lixo (C1, 01/10): telefone em mais cadastros que isso não junta


class IndiceLake:
    """Linhas de `pedido_destino.sql` indexadas para as buscas do match (sem ir de novo ao lake)."""

    def __init__(self, linhas: Iterable[dict]):
        self.grupos: dict[tuple[str, str], dict] = {}
        for r in linhas:
            self.grupos[(r["cd_gateway"], r["id_grupo_pedido"])] = r
        self._idx: dict | None = None

    @classmethod
    def de_df(cls, df) -> IndiceLake:
        if df is None or len(df) == 0:
            return cls([])
        return cls({k: _v(v) for k, v in r.items()} for r in df.to_dict("records"))

    def juntar(self, outro: IndiceLake) -> None:
        self.grupos.update(outro.grupos)
        self._idx = None

    def _indices(self) -> dict:
        """Índices por cliente, telefone e código, refeitos só quando o conteúdo muda (ciclo grande, reprocesso)."""
        if self._idx is None:
            idx: dict = {"cliente": {}, "telefone": {}, "codigo": {}}
            for r in self.grupos.values():
                cli = r.get("id_cliente")
                if not cli:
                    continue
                idx["cliente"].setdefault(cli, []).append(r)
                if r.get("hs_telefone10"):
                    idx["telefone"].setdefault(r["hs_telefone10"], set()).add(cli)
                for c in _codigos(r):
                    idx["codigo"].setdefault(c, []).append(r)
            self._idx = idx
        return self._idx

    def buscar(self, tipo: str, h: str) -> list[str]:
        if tipo == "email":
            return [h] if h in self._indices()["cliente"] else []
        return sorted(self._indices()["telefone"].get(h, ()))

    def clientes_do_codigo(self, codigo: str) -> list[str]:
        return sorted({r["id_cliente"] for r in self.grupos_do_codigo(codigo)})

    def grupos_do_codigo(self, codigo: str) -> list[dict]:
        return list(self._indices()["codigo"].get(codigo_normalizado(codigo), []))

    def grupos_do_cliente(self, cliente: str) -> list[dict]:
        return sorted(
            self._indices()["cliente"].get(cliente, []),
            key=lambda r: (_dt(r.get("dt_compra_utc")) or datetime.min, r["id_grupo_pedido"]),
        )

    def telefones_do_cliente(self, cliente: str) -> set[str]:
        return {r["hs_telefone10"] for r in self._indices()["cliente"].get(cliente, []) if r.get("hs_telefone10")}

    def telefone_juntavel(self, h: str | None) -> bool:
        """Trava contra telefone lixo (C1): o telefone tem 10 dígitos ou mais e está em até 3 cadastros do lake."""
        for cli in self._indices()["telefone"].get(h, ()) if h else ():
            r = self._indices()["cliente"][cli][0]
            if r.get("hs_telefone10") == h:
                qt = r.get("qt_clientes_telefone")
                return bool(r.get("fl_telefone_10dig")) and qt is not None and int(qt) <= MAX_EMAILS_TELEFONE
        return False


def _codigos(r: dict) -> set[str]:
    citavel = _json(r.get("ids_pedido_citavel")) or []
    return {codigo_normalizado(c) for c in [*citavel, r["id_grupo_pedido"]] if c}


def candidato(r: dict) -> GrupoCandidato:
    return GrupoCandidato(
        cd_gateway=r["cd_gateway"],
        id_grupo_pedido=r["id_grupo_pedido"],
        dt_compra_utc=_dt(r["dt_compra_utc"]),
        ids_pedido_citavel=tuple(_json(r.get("ids_pedido_citavel")) or ()),
        id_produto_casa=r.get("id_produto_casa"),
        nm_produto_casa=r.get("nm_produto_casa"),
        vl_em_jogo_usd=float(r["vl_em_jogo_usd"]) if r.get("vl_em_jogo_usd") is not None else None,
        extras={"linha": r},
    )


def codigos_no_texto(msgs: Sequence, grupos: Sequence[dict]) -> list[str]:
    """Códigos do PRÓPRIO cliente que aparecem escritos na conversa (checagem local, sem LLM)."""
    texto = " ".join((m.texto or "") for m in msgs).upper()
    achados = []
    for r in grupos:
        for c in sorted(_codigos(r)):
            if len(c) >= 5 and re.search(rf"(?<![A-Z0-9]){re.escape(c)}(?![A-Z0-9])", texto):
                achados.append(c)
    return achados


# ---------------------------------------------------------------- extração (gancho T054)


def extrair_candidatos(ctx, caso: CasoFicha) -> list:
    """GANCHO da extração por LLM (T054, `motor/identificacao/extracao.py`, outro agente).

    Contrato esperado: lista de `{"cd_tipo": "pedido"|"email"|"telefone", "valor": str}` (ou objetos
    com esses atributos). Enquanto o módulo/função não existir, devolve [].
    """
    try:
        from motor.identificacao import extracao  # type: ignore[attr-defined]
    except ImportError:
        return []
    fn = getattr(extracao, "extrair_candidatos", None)
    if fn is None:
        return []
    return list(fn(ctx, caso) or [])


def _cand(c) -> tuple[str, str] | None:
    tipo = c.get("cd_tipo") if isinstance(c, dict) else getattr(c, "cd_tipo", None)
    valor = c.get("valor") if isinstance(c, dict) else getattr(c, "valor", None)
    if tipo not in ORDEM_EXTRACAO or not valor:
        return None
    return tipo, str(valor)


def chaves_dos_candidatos(candidatos: Iterable) -> tuple[list[str], list[str], list[str]]:
    ids, tels, cods = set(), set(), set()
    for c in filter(None, map(_cand, candidatos)):
        tipo, valor = c
        if tipo == "pedido":
            cods.add(codigo_normalizado(valor))
        elif tipo == "email" and id_cliente(valor):
            ids.add(id_cliente(valor))
        elif tipo == "telefone" and hs_telefone10(valor):
            tels.add(hs_telefone10(valor))
    return sorted(ids), sorted(tels), sorted(cods)


def resolver_contatos(
    contatos: Sequence[dict], lake: IndiceLake
) -> tuple[tuple[str, str | None, str | None, str | None], dict[str, str]]:
    """Todos os contatos do caso (a mesma pessoa, decisão de 30/09), e-mail e telefone juntos (C1): o 1º contato com
    match dá o cadastro principal; os cadastros dos outros contatos e dos telefones juntáveis viram `outros`."""
    principal: tuple[str, str | None, str | None, str | None] | None = None
    outros: dict[str, str] = {}
    ambiguo = tinha_sem = None
    for ct in contatos or [{}]:
        r = resolver_cliente(ct.get("email"), ct.get("telefone"), lake.buscar, lake.telefone_juntavel)
        if ct.get("origem") == "campo":  # e-mail do campo da conversa (C16)
            r = ResultadoMatch(r.cd_status, r.id_cliente, CHAVE_CAMPO, r.fl_tinha_chave,
                               tuple((cli, CHAVE_CAMPO) for cli, _ in r.outros))
        if r.cd_status == MATCH:
            if principal is None:
                principal = (MATCH, r.id_cliente, r.cd_chave_match, None)
            elif r.id_cliente != principal[1]:
                outros.setdefault(r.id_cliente, r.cd_chave_match)
            for cli, lig in r.outros:
                if cli != principal[1]:
                    outros.setdefault(cli, lig)
        elif r.cd_status == AMBIGUO and ambiguo is None:
            ambiguo = (AMBIGUO, None, r.cd_chave_match, None)
        else:
            tinha_sem = tinha_sem or (SEM_CHAVE, None, None, None)
    return (principal or ambiguo or tinha_sem or (SEM_CHAVE, None, None, None)), outros


def resolver_por_pessoa(
    ids: Iterable[str], tels: Iterable[str], lake: IndiceLake
) -> tuple[str, str | None, str | None, str | None]:
    """Hashes das outras conversas da mesma pessoa: um só cliente no lake → match; mais de um → ambíguo."""
    clientes = {c for h in ids for c in lake.buscar("email", h)} | {c for h in tels for c in lake.buscar("telefone", h)}
    if len(clientes) > 1:
        return AMBIGUO, None, CHAVE_PESSOA, None
    if len(clientes) == 1:
        return MATCH, next(iter(clientes)), CHAVE_PESSOA, None
    return SEM_CHAVE, None, None, None


def resolver_por_candidatos(
    candidatos: Iterable, lake: IndiceLake
) -> tuple[str, str | None, str | None, str | None]:
    """(status, id_cliente, cd_chave_match, código citado). Ordem pedido → e-mail → telefone."""
    cands = sorted(filter(None, map(_cand, candidatos)), key=lambda c: ORDEM_EXTRACAO[c[0]])
    for tipo, valor in cands:
        if tipo == "pedido":
            ids = lake.clientes_do_codigo(valor)
        elif tipo == "email":
            h = id_cliente(valor)
            ids = lake.buscar("email", h) if h else []
        else:
            h = hs_telefone10(valor)
            ids = lake.buscar("telefone", h) if h else []
        if len(ids) > 1:
            return AMBIGUO, None, CHAVE_EXTRACAO[tipo], None
        if len(ids) == 1:
            return (
                MATCH,
                ids[0],
                CHAVE_EXTRACAO[tipo],
                (codigo_normalizado(valor) if tipo == "pedido" else None),
            )
    return SEM_CHAVE, None, None, None


# ---------------------------------------------------------------- autor do estorno


@dataclass(frozen=True)
class NotaClassificada:
    order_id_global: str
    id_pedido_base: str
    dt_nota_utc: datetime | None
    cd_autor: str
    ds_autor: str | None


def classificar_notas(notas: Iterable[dict], agentes_gex: dict[str, str | None]) -> list[NotaClassificada]:
    out = []
    for n in notas:
        a = autor_mod.classificar(n.get("ds_texto"), n.get("ds_author"), n.get("nm_executor"), agentes_gex)
        out.append(
            NotaClassificada(
                n["order_id_global"],
                n.get("id_pedido_base") or n["order_id_global"],
                _dt(n.get("dt_nota_utc")),
                a.cd_autor,
                a.ds_autor,
            )
        )
    return out


def autor_do_evento(ev: dict, cd_gateway: str, notas: Sequence[NotaClassificada]) -> tuple[str, str | None]:
    """Nota do mesmo pedido (exato; senão pela base sem sufixo) com a data mais próxima do evento."""
    dispu = eh_disputa(ev.get("cd_tipo_evento"))
    if cd_gateway != "buygoods":
        return ("disputa" if dispu else SEM_INFORMACAO), None
    pedido = ev.get("id_pedido") or ""
    base = re.sub(r"-[A-Z][0-9]+$", "", pedido)
    cands = [n for n in notas if n.order_id_global == pedido] or [
        n for n in notas if n.id_pedido_base == base
    ]
    if not cands:
        return ("disputa" if dispu else SEM_INFORMACAO), None
    dt = _dt(ev.get("dt_evento_utc"))

    def dist(n: NotaClassificada) -> float:
        if dt is None or n.dt_nota_utc is None:
            return float("inf")
        return abs((n.dt_nota_utc - dt).total_seconds())

    melhor = min(cands, key=dist)
    return melhor.cd_autor, melhor.ds_autor


def _ds_autor_seguro(
    ds: str | None, agentes_por_email: dict[str, tuple[int, str]]
) -> tuple[str | None, int | None]:
    """E-mail de agente Gex vira (nome, id_agente); qualquer outro '@' é descartado (gate de PII)."""
    if ds and "@" in ds:
        ag = agentes_por_email.get(ds.strip().lower())
        return (ag[1], ag[0]) if ag else (None, None)
    return ds, None


def eventos_com_autor(
    eventos: Sequence[dict],
    cd_gateway: str,
    notas: Sequence[NotaClassificada],
    agentes_por_email: dict[str, tuple[int, str]],
) -> list[dict]:
    out = []
    for ev in eventos:
        cd, ds = autor_do_evento(ev, cd_gateway, notas)
        ds, id_ag = _ds_autor_seguro(ds, agentes_por_email)
        out.append(
            {
                "cd_tipo_evento": ev.get("cd_tipo_evento"),
                "dt_evento_utc": _iso(_dt(ev.get("dt_evento_utc"))),
                "vl_usd": _v(ev.get("vl_usd")),
                "vl_iva_usd": _v(ev.get("vl_iva_usd")),
                "vl_total_usd": _v(ev.get("vl_total_usd")),
                "pc_estornado_evento": _v(ev.get("pc_estornado_evento")),
                "pc_estornado_acumulado": _v(ev.get("pc_estornado_acumulado")),
                "id_pedido": ev.get("id_pedido"),
                "cd_autor_estorno": cd,
                "ds_autor": ds,
                "id_agente": id_ag,
            }
        )
    return out


# ---------------------------------------------------------------- montagem da ficha de um caso


def montar_ficha(
    caso: CasoFicha,
    status: str,
    cliente: str | None,
    cd_chave: str | None,
    lake: IndiceLake,
    pergunta_vinculo: Callable[[GrupoCandidato], float],
    notas: Sequence[NotaClassificada],
    agentes_por_email: dict[str, tuple[int, str]],
    codigo_extraido: str | None = None,
    agora: datetime | None = None,
    outros: dict[str, str] | None = None,
    grupos_citados: Sequence[tuple[dict, str]] = (),
) -> ResultadoFicha:
    """`outros`: os outros cadastros da mesma pessoa (C1) — todos os grupos deles entram na janela. `grupos_citados`:
    (grupo, ligação) de outro cadastro cujo código está escrito na conversa (C3) ou no campo da conversa (C16) — só ele
    entra, como citado."""
    res = ResultadoFicha(caso.id_caso, status, cliente, cd_chave)
    if status != MATCH:
        return res
    grupos = list(lake.grupos_do_cliente(cliente))
    vistos = {(r["cd_gateway"], r["id_grupo_pedido"]) for r in grupos}
    extras = [(r, lig) for cli, lig in (outros or {}).items() for r in lake.grupos_do_cliente(cli)]
    extras += list(grupos_citados)
    for r, lig in extras:
        k = (r["cd_gateway"], r["id_grupo_pedido"])
        if k not in vistos:
            vistos.add(k)
            grupos.append(r)
            res.ligacao_grupo[k] = lig
    grupos.sort(key=lambda r: (_dt(r.get("dt_compra_utc")) or datetime.min, r["id_grupo_pedido"]))
    res.outros = dict(outros or {})
    for r, lig in grupos_citados:
        res.outros.setdefault(r["id_cliente"], lig)
    citados = (codigos_no_texto(caso.msgs, grupos) + list(caso.codigos_campo)
               + ([codigo_extraido] if codigo_extraido else []))
    entram = aplicar_janela(
        [candidato(r) for r in grupos], caso.dt0, pergunta_vinculo, citados, caso.produto_caixa
    )
    if not entram:
        res.cd_status = SEM_GRUPO_NA_JANELA
        return res
    return _preencher(res, caso, entram, notas, agentes_por_email, agora)


def _preencher(
    res: ResultadoFicha,
    caso: CasoFicha,
    entram: Sequence[GrupoNaJanela],
    notas: Sequence[NotaClassificada],
    agentes_por_email: dict[str, tuple[int, str]],
    agora: datetime | None,
) -> ResultadoFicha:
    agora = (agora or datetime.now(UTC)).replace(tzinfo=None)
    fichas = []
    for gj in entram:
        r = gj.grupo.extras["linha"]
        evs = eventos_com_autor(_json(r.get("eventos")) or [], r["cd_gateway"], notas, agentes_por_email)
        fichas.append((gj, r, evs))
    dinheiro = regras_caso(
        [
            {
                "vl_em_jogo_usd": r.get("vl_em_jogo_usd"),
                "eventos": evs,
                "id_grupo_pedido": r["id_grupo_pedido"],
            }
            for _, r, evs in fichas
        ],
        caso.dt0,
        caso.dt_resposta,
    )
    res.dinheiro = dinheiro
    for (gj, r, evs), dg in zip(fichas, dinheiro.grupos, strict=True):
        res.linhas.append(
            {
                "id_caso": caso.id_caso,
                "cd_gateway": r["cd_gateway"],
                "id_grupo_pedido": r["id_grupo_pedido"],
                "cd_chave_match": res.ligacao_grupo.get((r["cd_gateway"], r["id_grupo_pedido"]), res.cd_chave_match),
                "cd_regra_janela": gj.cd_regra_janela,
                "vl_prob_vinculo": round(gj.vl_prob_vinculo, 5) if gj.vl_prob_vinculo is not None else None,
                "fl_fora_garantia": bool(gj.fl_fora_garantia),
                # snapshot da consulta T026, como está na silver
                "vl_em_jogo_usd": _v(r.get("vl_em_jogo_usd")),
                "vl_estornado_usd": _v(r.get("vl_estornado_usd")),
                "vl_estornado_iva_usd": _v(r.get("vl_estornado_iva_usd")),
                "vl_estornado_total_usd": _v(r.get("vl_estornado_total_usd")),
                "pc_estornado": _pc6(r.get("pc_estornado")),
                "vl_retido_usd": _v(r.get("vl_retido_usd")),
                "cd_desfecho_financeiro": r.get("cd_desfecho_financeiro"),
                "fl_disputa": bool(r.get("fl_disputa")),
                "js_eventos": evs,
                "dt_ultimo_evento_utc": _dt(r.get("dt_ultimo_evento_utc")),
                "dt_snapshot_utc": agora,
                # regras (T057)
                "fl_ja_feito_antes": dg.fl_ja_feito_antes,
                "cd_outro_canal_gex": dg.cd_outro_canal_gex,
                "fl_perdido_na_espera": dg.fl_perdido_na_espera,
            }
        )
    seq = sorted(
        ((ev, r) for _, r, evs in fichas for ev in evs),
        key=lambda t: (t[0]["dt_evento_utc"] or "", t[1]["cd_gateway"], t[1]["id_grupo_pedido"]),
    )
    for n, (ev, r) in enumerate(seq[:NR_SEQ_MAX_BANCO], 1):
        res.lancamentos.append(
            {
                "id_caso": caso.id_caso,
                "nr_seq": n,
                "dt_lancamento_utc": _dt(ev["dt_evento_utc"]) or agora,
                "cd_tipo_lancamento": "evento_banco",
                "cd_evento": "chargeback" if eh_disputa(ev["cd_tipo_evento"]) else "estorno",
                "ds_detalhe": {
                    "cd_gateway": r["cd_gateway"],
                    "id_grupo_pedido": r["id_grupo_pedido"],
                    "cd_tipo_evento": ev["cd_tipo_evento"],
                    "vl_usd": ev["vl_usd"],
                    "pc_estornado_evento": ev["pc_estornado_evento"],
                    "pc_estornado_acumulado": ev["pc_estornado_acumulado"],
                    "cd_autor_estorno": ev["cd_autor_estorno"],
                    "ds_autor": ev["ds_autor"],
                },
                "id_mensagem": None,
                "id_agente": ev["id_agente"],
                "cd_faixa": None,
            }
        )
    return res


def _pc6(v):
    """pc_estornado da SQL é DECIMAL(10,4); a coluna é DECIMAL(6,4) → satura em ±99,9999 (achado de dado)."""
    v = _v(v)
    if v is None:
        return None
    d = Decimal(str(v))
    lim = Decimal("99.9999")
    return float(max(-lim, min(lim, d)))


# ---------------------------------------------------------------- gravação


def gravar(conn, resultados: Sequence[ResultadoFicha], agora: datetime | None = None) -> None:
    from motor.persistencia.repositorio import upsert

    agora = (agora or datetime.now(UTC)).replace(tzinfo=None)
    for res in resultados:
        c = res.id_caso
        manter = [(ln["cd_gateway"], ln["id_grupo_pedido"]) for ln in res.linhas]
        atuais = conn.execute(
            text("SELECT cd_gateway, id_grupo_pedido FROM fct_ficha_pedido WHERE id_caso = :c"), {"c": c}
        ).fetchall()
        for gw, gp in atuais:
            if (gw, gp) not in manter:
                conn.execute(
                    text(
                        "DELETE FROM fct_ficha_pedido WHERE id_caso = :c AND cd_gateway = :g "
                        "AND id_grupo_pedido = :p"
                    ),
                    {"c": c, "g": gw, "p": gp},
                )
        upsert(conn, "fct_ficha_pedido", ["id_caso", "cd_gateway", "id_grupo_pedido"], res.linhas)

        conn.execute(
            text(
                "DELETE FROM fct_caso_lancamento WHERE id_caso = :c AND cd_tipo_lancamento = 'evento_banco'"
            ),
            {"c": c},
        )
        upsert(conn, "fct_caso_lancamento", ["id_caso", "nr_seq"], res.lancamentos)

        if res.linhas:
            conn.execute(
                text(
                    "UPDATE dim_caso SET id_cliente = :cli, cd_origem = 'pedido', dt_atualizacao_utc = :a "
                    "WHERE id_caso = :c"
                ),
                {"cli": res.id_cliente, "a": agora, "c": c},
            )
        else:
            # C15 (decisão do Gabriel em 01/10): o cliente achado continua no caso mesmo sem pedido ligado, e o
            # histórico de compras dele é gravado (antes o id_cliente era apagado e o cliente sumia do caso)
            conn.execute(
                text(
                    "UPDATE dim_caso SET id_cliente = :cli, cd_origem = 'conversa_sem_pedido', "
                    "dt_atualizacao_utc = :a WHERE id_caso = :c"
                ),
                {"cli": res.id_cliente, "a": agora, "c": c},
            )
        _gravar_motivo_sem_pedido(conn, c, res.cd_motivo_sem_pedido, agora)
        _gravar_cadastros(conn, res, agora)


def _gravar_cadastros(conn, res: ResultadoFicha, agora: datetime) -> None:
    """Cadastros do lake da pessoa (C1/C3): o principal e os outros, para o histórico de compras."""
    conn.execute(text("DELETE FROM fct_caso_cliente WHERE id_caso = :c"), {"c": res.id_caso})
    if not res.id_cliente:
        return
    linhas = [{"c": res.id_caso, "cli": res.id_cliente, "lig": res.cd_chave_match or "contato_email", "p": True,
               "a": agora}]
    linhas += [{"c": res.id_caso, "cli": cli, "lig": lig, "p": False, "a": agora}
               for cli, lig in sorted(res.outros.items()) if cli != res.id_cliente]
    conn.execute(text("INSERT INTO fct_caso_cliente (id_caso, id_cliente, cd_ligacao, fl_principal, dt_registro_utc) "
                      "VALUES (:c, :cli, :lig, :p, :a)"), linhas)


def _gravar_motivo_sem_pedido(conn, id_caso: int, motivo: str | None, agora: datetime) -> None:
    """Só a coluna `cd_motivo_sem_pedido` do Extrato. Linha nova nasce com hs_linha vazio (o fechamento
    grava a versão de verdade); linha existente: só essa coluna muda, sem mexer no hs_linha."""
    ins = (
        "INSERT INTO fct_caso_extrato (id_caso, cd_motivo_sem_pedido, cd_versao_catalogo, cd_versao_regras, "
        "hs_linha, dt_atualizacao_utc) VALUES (:c, :m, 'v1', 'us2', '', :a)"
    )
    if conn.dialect.name == "mysql":
        sql = ins + " ON DUPLICATE KEY UPDATE cd_motivo_sem_pedido = VALUES(cd_motivo_sem_pedido)"
    else:
        sql = (
            ins + " ON CONFLICT (id_caso) DO UPDATE SET cd_motivo_sem_pedido = excluded.cd_motivo_sem_pedido"
        )
    conn.execute(text(sql), {"c": id_caso, "m": motivo, "a": agora})


# ---------------------------------------------------------------- dependências externas (trocáveis em teste)


def buscar_pedidos(
    ids_cliente: list[str], hs_telefones: list[str], codigos: list[str], dt_ini: date, dt_fim: date
) -> IndiceLake:
    from motor.fontes import lake

    # Athena limita o construtor ARRAY[...] a 254 argumentos (TOO_MANY_ARGUMENTS): em ciclo grande a
    # "única" chamada vira ceil(n/250) chamadas, cada uma com até 250 chaves de cada tipo.
    idx = IndiceLake([])
    n = max(len(ids_cliente), len(hs_telefones), len(codigos))
    for i in range(0, n, MAX_ARRAY_ATHENA):
        fatia = slice(i, i + MAX_ARRAY_ATHENA)
        df = lake.pedidos_por_chaves(
            ids_cliente[fatia], hs_telefones[fatia], codigos[fatia], dt_ini.isoformat(), dt_fim.isoformat()
        )
        idx.juntar(IndiceLake.de_df(df))
    return idx


def buscar_notas(pedidos: list[str], ym_ini: str, ym_fim: str) -> list[dict]:
    from motor.fontes import lake

    out: list[dict] = []
    for i in range(0, len(pedidos), MAX_ARRAY_ATHENA):
        df = lake.consulta(
            lake.sql_do_arquivo("autor_estorno.sql"),
            {
                "ym_ini": ym_ini,
                "ym_fim": ym_fim,
                "pedidos": pedidos[i : i + MAX_ARRAY_ATHENA],
                "todos": False,
            },
        )
        out += [{k: _v(v) for k, v in r.items()} for r in df.to_dict("records")]
    return out


def perguntar_vinculo(caso: CasoFicha, grupo: GrupoCandidato) -> tuple[float, float]:
    """P(sim) do Jev para "esta conversa trata deste pedido?" e o custo. ZDR é garantido em jev.decidir."""
    from motor.sensor import jev
    from motor.sensor.state import Msg, montar

    msgs = [Msg(m.autor, m.dt_utc, m.texto) for m in caso.msgs]
    resumo = {
        "identified": True,
        "product": grupo.nm_produto_casa or grupo.id_produto_casa,
        "purchase_date": grupo.dt_compra_utc.date().isoformat() if grupo.dt_compra_utc else None,
        "value_usd": grupo.vl_em_jogo_usd,
        "items": _v(grupo.extras.get("linha", {}).get("qt_itens")),
        # todos os itens (principal, upsell, downsell): o upsell não fica invisível (C14, caso 005)
        "line_items": _json(grupo.extras.get("linha", {}).get("itens")) or None,
        "platform": grupo.cd_gateway,
    }
    from motor.fechamento import decidir_com_corte

    st = montar(msgs, None, caso.canal, caso.produto_caixa, order_summary=resumo)
    r = decidir_com_corte(st, PERGUNTA_VINCULO, caso.id_caso)  # caso grande demais: relê encolhido
    p = r.marcas["vinculo_pedido"].vl_prob_sim
    if p is None:
        raise jev.ErroJev("Jev não respondeu vinculo_pedido")
    return p, r.vl_custo_usd


def agentes_do_banco(conn) -> tuple[dict[str, str | None], dict[str, tuple[int, str]]]:
    gex = autor_mod.agentes_gex_do_banco(conn)
    rows = conn.execute(
        text("SELECT id_agente, nm_agente, ds_email FROM dim_agente WHERE ds_email IS NOT NULL")
    ).fetchall()
    return gex, {e.lower(): (int(i), n) for i, n, e in rows}


# ---------------------------------------------------------------- orquestração


PARALELO = 16  # chamadas externas (LLM, Jev); PARALELO_IA no .env sobrepõe
PARALELO_BANCO = 4  # gravações no RDS compartilhado (não sobrecarregar os dashboards de produção)


def _tx(eng):
    """Transação curta: `eng` pode ser um Engine (abre e fecha) ou uma Connection já aberta (testes)."""
    from contextlib import nullcontext

    from sqlalchemy.engine import Engine

    return eng.begin() if isinstance(eng, Engine) else nullcontext(eng)


def processar(ctx, casos: Sequence[CasoFicha], eng, hoje: date | None = None) -> list[ResultadoFicha]:
    """Resolve e monta a ficha de cada caso (sem gravar). Falha de um caso → ctl_falha; ZDR sobe."""
    from motor.persistencia import ciclo as ctl
    from motor.sensor.jev import ErroZDR

    if not casos:
        return []
    hoje = hoje or datetime.now(UTC).date()
    # Histórico todo, não "a 1ª mensagem mais antiga do lote − 180 dias": com a janela do lote, o mesmo caso achava ou
    # não um pedido antigo conforme os outros casos do lote (176 casos mudaram de resultado só por isso, 01/10), e o
    # cliente com compras só antigas nem era achado (C15). Compra antiga entra pela janela (`aplicar_janela`, c e e).
    dt_ini = DESDE_HISTORICO

    # 1) uma chamada ao lake com todos os contatos do ciclo (+ os da mesma pessoa, motor/pessoa.py) e os códigos de
    #    pedido escritos nas conversas, pelo padrão, sem LLM (C3, 01/10)
    from motor.identificacao.extracao import codigos_no_texto as codigos_pelo_padrao

    pool: dict[int, tuple[set[str], set[str]]] = getattr(ctx, "pool_pessoa", None) or {}
    ids, tels = set(), set()
    cods_texto = {c.id_caso: codigos_pelo_padrao(c.msgs) for c in casos}
    cods_campo = {c.id_caso: [x for x in c.codigos_campo if x not in cods_texto[c.id_caso]] for c in casos}
    for c in casos:
        for ct in c.contatos:
            if h := id_cliente(ct.get("email")):
                ids.add(h)
            if h := hs_telefone10(ct.get("telefone")):
                tels.add(h)
        p_ids, p_tels = pool.get(c.id_caso, (set(), set()))
        ids |= p_ids
        tels |= p_tels
    try:
        lake = buscar_pedidos(sorted(ids), sorted(tels),
                              sorted({x for d in (cods_texto, cods_campo) for v in d.values() for x in v}), dt_ini, hoje)
    except Exception as e:  # noqa: BLE001 — lake fora do ar: casos vão para ctl_falha, o ciclo segue
        _falha_todos(ctx, eng, casos, e)
        return []

    estado: dict[int, tuple[str, str | None, str | None, str | None]] = {}
    outros: dict[int, dict[str, str]] = {}
    sem: list[CasoFicha] = []
    for c in casos:
        estado[c.id_caso], outros[c.id_caso] = resolver_contatos(c.contatos, lake)
        if estado[c.id_caso][0] == SEM_CHAVE and c.id_caso in pool:
            estado[c.id_caso] = resolver_por_pessoa(*pool[c.id_caso], lake)
        cods = cods_texto[c.id_caso] + cods_campo[c.id_caso]
        if estado[c.id_caso][0] == SEM_CHAVE and cods:  # C3/C16: o código escrito (ou do campo) acha o cliente
            st = resolver_por_candidatos([{"cd_tipo": "pedido", "valor": x} for x in cods], lake)
            if st[0] == MATCH:
                lig = CHAVE_CODIGO_TEXTO if st[3] in cods_texto[c.id_caso] else CHAVE_CAMPO
                estado[c.id_caso] = (MATCH, st[1], lig, st[3])
        if estado[c.id_caso][0] == SEM_CHAVE and not c.sem_extracao:
            sem.append(c)

    # 2) sem match pelo contato → extração (gancho T054), 2ª chamada ao lake só com os candidatos
    cands: dict[int, list] = {}
    with ThreadPoolExecutor(paralelo(PARALELO)) as ex:  # uma chamada ao LLM por caso, em paralelo
        futuros = {ex.submit(extrair_candidatos, ctx, c): c for c in sem}
        for fut, c in futuros.items():
            try:
                cands[c.id_caso] = fut.result()
                ctx.chaves_extraidas = {**getattr(ctx, "chaves_extraidas", {}), c.id_caso: cands[c.id_caso]}
            except ErroZDR:
                raise
            except Exception as e:  # noqa: BLE001
                with _tx(eng) as _c:
                    ctl.registrar_falha(_c, "caso", c.id_caso, "ficha_extracao", e)
                ctx.qt_falhas += 1
    todos = [x for v in cands.values() for x in v]
    if todos:
        e_ids, e_tels, e_cods = chaves_dos_candidatos(todos)
        lake.juntar(buscar_pedidos(e_ids, e_tels, e_cods, dt_ini, hoje))
        for caso_id, cs in cands.items():
            if cs:
                estado[caso_id] = resolver_por_candidatos(cs, lake)

    # 2b) C1: com o cadastro achado, o telefone dele no lake junta os outros cadastros da mesma pessoa (um passo só,
    #     sem cadeia; trava contra telefone lixo). Uma chamada ao lake só com os telefones ainda não consultados.
    tels_lake = {k: {h for cli in (st[1], *outros[k]) for h in lake.telefones_do_cliente(cli) if lake.telefone_juntavel(h)}
                 for k, st in estado.items() if st[0] == MATCH}
    novos = sorted({h for v in tels_lake.values() for h in v} - tels)
    if novos:
        try:
            lake.juntar(buscar_pedidos([], novos, [], dt_ini, hoje))
        except Exception as e:  # noqa: BLE001
            _falha_todos(ctx, eng, casos, e)
            return []
    for k, hs in tels_lake.items():
        for cli in sorted({x for h in hs for x in lake.buscar("telefone", h)}):
            if cli != estado[k][1]:
                outros[k].setdefault(cli, CHAVE_MESMO_TELEFONE)
    # C3/C16: grupo de OUTRO cadastro com o código escrito na conversa (ou no campo) entra sozinho, como citado
    citados_fora = {
        k: [(r, CHAVE_CODIGO_TEXTO if x in cods_texto[k] else CHAVE_CAMPO)
            for x in cods_texto[k] + cods_campo[k] for r in lake.grupos_do_codigo(x)
            if r["id_cliente"] not in {st[1], *outros[k]}]
        for k, st in estado.items() if st[0] == MATCH}

    # 3) notas da BuyGoods de todos os grupos dos clientes identificados (uma chamada)
    clientes = {cli for k, st in estado.items() if st[0] == MATCH for cli in (st[1], *outros[k])}
    grupos_bg = [r for cli in clientes for r in lake.grupos_do_cliente(cli) if r["cd_gateway"] == "buygoods"]
    grupos_bg += [r for v in citados_fora.values() for r, _ in v if r["cd_gateway"] == "buygoods"]
    pedidos = sorted(
        {
            ev.get("id_pedido")
            for r in grupos_bg
            for ev in (_json(r.get("eventos")) or [])
            if ev.get("id_pedido")
        }
    )
    notas: list[NotaClassificada] = []
    with _tx(eng) as _c:
        gex, por_email = agentes_do_banco(_c)
    if pedidos:
        ym_ini = min(_dt(r["dt_compra_utc"]) for r in grupos_bg).strftime("%Y-%m")
        try:
            notas = classificar_notas(buscar_notas(pedidos, ym_ini, hoje.strftime("%Y-%m")), gex)
        except Exception as e:  # noqa: BLE001 — sem autor não dá para aplicar as regras de dinheiro
            _falha_todos(ctx, eng, [c for c in casos if estado[c.id_caso][0] == MATCH], e)
            casos = [c for c in casos if estado[c.id_caso][0] != MATCH]

    # 4) janela + regras por caso
    trava = threading.Lock()

    def um(c: CasoFicha) -> ResultadoFicha:
        status, cli, chave, cod = estado[c.id_caso]

        def pergunta(g: GrupoCandidato, _c: CasoFicha = c) -> float:
            if getattr(ctx, "simular", False):  # simulação do reprocesso: acha os casos afetados sem chamar o Jev
                return 0.0
            p, custo = perguntar_vinculo(_c, g)
            with trava:
                ctx.vl_custo_usd += custo
            return p

        return montar_ficha(c, status, cli, chave, lake, pergunta, notas, por_email, cod,
                            outros=outros.get(c.id_caso), grupos_citados=citados_fora.get(c.id_caso, ()))

    out = []
    with ThreadPoolExecutor(paralelo(PARALELO)) as ex:  # a pergunta de vínculo ao Jev é por caso: em paralelo
        futuros = {ex.submit(um, c): c for c in casos}
        for fut, c in futuros.items():
            try:
                out.append(fut.result())
            except ErroZDR:
                raise
            except Exception as e:  # noqa: BLE001
                with _tx(eng) as _c:
                    ctl.registrar_falha(_c, "caso", c.id_caso, "ficha", e)
                ctx.qt_falhas += 1
    return out


def _falha_todos(ctx, eng, casos: Sequence[CasoFicha], erro: BaseException) -> None:
    from motor.persistencia import ciclo as ctl

    for c in casos:
        with _tx(eng) as _c:
            ctl.registrar_falha(_c, "caso", c.id_caso, "ficha", erro)
        ctx.qt_falhas += 1


def casos_para_nova_tentativa(conn, excluir: Iterable[int], agora: datetime | None = None) -> dict[int, bool]:
    """{id_caso: rodar a extração?} dos casos sem pedido que a Ficha refaz neste ciclo sem mensagem nova:
    em andamento e casos reais que nunca passaram pela Ficha (extração sim). Pedido que chega ao lake depois é achado
    pela busca contínua (`buscar_pendentes`, a cada carga nova do lake), para sempre (spec 002, correções)."""
    del agora
    from motor.caso_real import caso_real

    rows = conn.execute(text(f"""
        SELECT d.id_caso, (e.id_caso IS NULL OR e.cd_motivo_sem_pedido IS NULL) AS nunca
        FROM dim_caso d
        LEFT JOIN fct_caso_extrato e ON e.id_caso = d.id_caso
        WHERE d.cd_origem = 'conversa_sem_pedido' AND {caso_real()}
          AND (d.cd_status_caso = 'em_andamento' OR e.id_caso IS NULL OR e.cd_motivo_sem_pedido IS NULL)
          AND EXISTS (SELECT 1 FROM ponte_caso_conversa p JOIN dim_mensagem m ON m.id_conversa = p.id_conversa
                      WHERE p.id_caso = d.id_caso AND m.cd_autor = 'cliente')""")).fetchall()
    fora = set(excluir)
    return {int(r.id_caso): bool(r.nunca) for r in rows if int(r.id_caso) not in fora}


def carregar_casos(conn, ids_caso: Iterable[int]):
    """Contexto mínimo (conversas, mensagens, contatos do Chatwoot, só em memória) de casos fora do ciclo."""
    from types import SimpleNamespace

    from sqlalchemy import bindparam

    from motor.fontes import chatwoot

    ids_caso = list(ids_caso)
    ns = SimpleNamespace(caso_por_conversa={}, historico={}, conversas={}, contatos={})
    if not ids_caso:
        return ns
    ns.caso_por_conversa = dict(conn.execute(
        text("SELECT id_conversa, id_caso FROM ponte_caso_conversa WHERE id_caso IN :c").bindparams(
            bindparam("c", expanding=True)), {"c": ids_caso}).fetchall())
    convs = sorted(ns.caso_por_conversa)
    with chatwoot.conexao() as cn:
        ns.historico = chatwoot.mensagens_das_conversas(cn, convs)
        ns.conversas = chatwoot.conversas(cn, convs)
        ns.contatos = chatwoot.contatos(cn, sorted({c["contact_id"] for c in ns.conversas.values()
                                                    if c.get("contact_id")}))
    return ns


def pool_para(conn, casos: Sequence[CasoFicha]) -> dict[int, tuple[set[str], set[str]]]:
    from motor.pessoa import pool_da_pessoa

    return pool_da_pessoa(conn, {c.id_caso: (c.id_contatos, c.dt0) for c in casos if c.id_contatos})


def ficha(ctx) -> None:
    """Etapa do ciclo: registrada em motor/pipeline.py entre `espelho` e `casos`."""
    from motor.config import config
    from motor.persistencia.db import engine

    nao_humanos = config().agentes_nao_humanos
    casos = casos_do_ciclo(ctx, nao_humanos)
    with engine().connect() as conn:
        tentar = casos_para_nova_tentativa(conn, {c.id_caso for c in casos} | set(ctx.caso_por_conversa.values()),
                                           getattr(ctx, "agora", None))
        extra = carregar_casos(conn, tentar)
        casos_extra = casos_do_ciclo(extra, nao_humanos)
        for c in casos_extra:
            c.sem_extracao = not tentar.get(c.id_caso, False)
        ctx.pool_pessoa = pool_para(conn, casos + casos_extra)
    # Sem transação aberta durante Athena/Jev (minutos): a conexão ociosa caía e travava outras escritas.
    resultados = processar(ctx, casos + casos_extra, engine())
    # caso de nova tentativa que ACHOU pedido entra no ciclo (fechamento + Extrato com o dinheiro)
    achou = {r.id_caso for r in resultados if r.linhas} & {c.id_caso for c in casos_extra}
    for conv, caso in extra.caso_por_conversa.items():
        if caso in achou:
            ctx.caso_por_conversa[conv] = caso
            ctx.historico.setdefault(conv, extra.historico.get(conv, []))
            if conv in extra.conversas:
                ctx.conversas.setdefault(conv, extra.conversas[conv])
                k = extra.conversas[conv].get("contact_id")
                if k in extra.contatos:
                    ctx.contatos.setdefault(k, extra.contatos[k])
    if hasattr(ctx, "casos_tocados"):
        ctx.casos_tocados |= achou
    ctx.qt_nova_tentativa = (len(casos_extra), len(achou))
    # Uma transação curta por caso (com retry em deadlock): o Extrato apaga/insere no mesmo
    # fct_caso_lancamento em paralelo, e um lote único perdia tudo (e o custo do Jev) num deadlock.
    ok = []
    eng = engine()
    with ThreadPoolExecutor(PARALELO_BANCO) as ex:  # RDS compartilhado com produção: poucas gravações simultâneas
        futuros = {ex.submit(_gravar_com_retry, eng, res): res for res in resultados}
        for fut, res in futuros.items():
            try:
                fut.result()
                ok.append(res)
            except Exception as e:  # noqa: BLE001
                from motor.persistencia import ciclo as ctl

                with eng.begin() as conn:
                    ctl.registrar_falha(conn, "caso", res.id_caso, "ficha", e)
                ctx.qt_falhas += 1
    ctx.ficha_por_caso = {r.id_caso: r for r in ok}
    com_pedido = {r.id_caso for r in ok if r.linhas}
    with eng.begin() as conn:
        gravar_chaves(conn, [c for c in casos + casos_extra if c.id_caso not in com_pedido],
                      getattr(ctx, "chaves_extraidas", {}))


def _gravar_com_retry(eng, res: ResultadoFicha, tentativas: int = 3) -> None:
    import time

    from sqlalchemy.exc import OperationalError

    for n in range(1, tentativas + 1):
        try:
            with eng.begin() as conn:
                gravar(conn, [res])
            return
        except OperationalError as e:
            if n == tentativas or not any(c in str(e.orig) for c in ("1213", "1205")):
                raise
            time.sleep(0.5 * n)


def refazer_casos(ids_caso: Iterable[int], eng=None, hoje: date | None = None, so_regex: bool = False) -> dict:
    """Refaz a Ficha de casos fora do ciclo — falhas pendentes (princípio II; spec 002, correções da validação).

    Carrega o contexto mínimo do Chatwoot (só em memória), roda a identificação com a extração ligada e grava.
    Falha de novo → `ctl_falha` (a tentativa conta); ZDR/sem saldo sobem."""
    from motor.config import config
    from motor.persistencia.db import engine

    eng = eng or engine()
    with eng.connect() as conn:
        ns = carregar_casos(conn, list(ids_caso))
        casos = casos_do_ciclo(ns, config().agentes_nao_humanos)
        for c in casos:
            c.sem_extracao = False
        ns.pool_pessoa = pool_para(conn, casos)
    ns.qt_falhas, ns.vl_custo_usd, ns.so_regex = 0, 0.0, so_regex
    resultados = processar(ns, casos, eng, hoje)
    for res in resultados:
        _gravar_com_retry(eng, res)
    com_pedido = {r.id_caso for r in resultados if r.linhas}
    with eng.begin() as conn:
        gravar_chaves(conn, [c for c in casos if c.id_caso not in com_pedido], getattr(ns, "chaves_extraidas", {}))
    return {"casos": len(casos), "gravados": len(resultados), "com_pedido": sum(1 for r in resultados if r.linhas),
            "falhas": ns.qt_falhas, "vl_custo_usd": round(ns.vl_custo_usd, 4)}



# --- busca contínua do pedido (spec 002, correções da validação; decisão do Gabriel em 02/10: para sempre) ----------

def gravar_chaves(conn, casos: Sequence[CasoFicha], extraidas: dict[int, list]) -> int:
    """Chaves do TEXTO de cada caso sem pedido (códigos pelo padrão + o que o modelo extraiu), e-mail/telefone em hash."""
    from motor.identificacao.extracao import codigos_no_texto

    agora = datetime.now(UTC).replace(tzinfo=None)
    linhas = []
    for c in casos:
        vistos = set()
        for cod in codigos_no_texto(c.msgs):
            vistos.add(("codigo", cod, "texto"))
        for cod in c.codigos_campo:  # C16
            vistos.add(("codigo", cod, "campo"))
        for ct in c.contatos:
            if ct.get("origem") == "campo" and (h := id_cliente(ct.get("email"))):
                vistos.add(("email", h, "campo"))
        for k in extraidas.get(c.id_caso, []):
            if k["cd_tipo"] == "pedido":
                vistos.add(("codigo", k["valor"], "extracao"))
            elif k["cd_tipo"] == "email" and (h := id_cliente(k["valor"])):
                vistos.add(("email", h, "extracao"))
            elif k["cd_tipo"] == "telefone" and (h := hs_telefone10(k["valor"])):
                vistos.add(("telefone", h, "extracao"))
        linhas += [{"c": c.id_caso, "t": t, "v": v[:64], "o": o, "d": agora} for t, v, o in vistos if v]
    for i in range(0, len(linhas), 500):
        conn.execute(text("INSERT IGNORE INTO fct_caso_chave (id_caso, cd_tipo_chave, ds_valor, cd_origem, dt_registro_utc) "
                          "VALUES (:c, :t, :v, :o, :d)"), linhas[i:i + 500])
    return len(linhas)


def _em_dia_novo(r: dict, dias_novos: set[tuple[str, str]] | None) -> bool:
    """O grupo foi comprado, ou teve evento, num dia cuja contagem no lake mudou (±1 dia: o dia da partição pode não ser
    o dia UTC da compra)."""
    if not dias_novos:
        return False
    gw = r.get("cd_gateway")
    datas = [_dt(r.get("dt_compra_utc"))] + [_dt(ev.get("dt_evento_utc")) for ev in (_json(r.get("eventos")) or [])]
    return any((gw, (d + timedelta(days=k)).date().isoformat()) in dias_novos for d in datas if d for k in (-1, 0, 1))


def chaves_pendentes(conn) -> dict[int, dict[str, set]]:
    """Todas as chaves dos casos reais sem pedido: as do contato (dim_contato) e as do texto (fct_caso_chave)."""
    out: dict[int, dict[str, set]] = {}

    def add(caso, tipo, v):
        if v:
            out.setdefault(caso, {"email": set(), "telefone": set(), "codigo": set()})[tipo].add(v)

    from motor.caso_real import caso_real

    for caso, idc, tel in conn.execute(text(f"""
            SELECT DISTINCT d.id_caso, ct.id_cliente, ct.hs_telefone10 FROM dim_caso d
            JOIN ponte_caso_conversa p ON p.id_caso = d.id_caso JOIN dim_conversa v ON v.id_conversa = p.id_conversa
            JOIN dim_contato ct ON ct.id_contato = v.id_contato
            WHERE d.cd_origem = 'conversa_sem_pedido' AND {caso_real()}""")):
        add(caso, "email", idc)
        add(caso, "telefone", tel)
    for caso, tipo, v in conn.execute(text("""
            SELECT k.id_caso, k.cd_tipo_chave, k.ds_valor FROM fct_caso_chave k JOIN dim_caso d ON d.id_caso = k.id_caso
            WHERE d.cd_origem = 'conversa_sem_pedido'""")):
        add(caso, tipo, v)
    return out


def buscar_pendentes(eng, desde: datetime | None, hoje: date | None = None, lote: int = 800,
                     dias_novos: set[tuple[str, str]] | None = None) -> set[int]:
    """Cruza as chaves de TODOS os casos sem pedido com o lake inteiro (desde jan/2025), uma vez por carga nova do lake,
    e devolve só os casos cujo pedido CHEGOU OU MUDOU depois de `desde` (a última carga vista): o que já estava no lake
    a Ficha já avaliou (e descartou pela janela). A Ficha decide de novo só para esses. `dias_novos` (plataforma, dia):
    dias cuja contagem de linhas no lake mudou (A5) — pedido comprado ou com evento num desses dias também conta como
    novo, mesmo com `_extracted_at` antigo (carga atrasada da silver)."""
    import json as _json

    from motor.fontes.lake import pedidos_por_chaves

    hoje = hoje or datetime.now(UTC).date()
    with eng.connect() as conn:
        pend = chaves_pendentes(conn)
    if not pend:
        return set()
    por_chave: dict[tuple[str, str], set[int]] = {}
    for caso, ks in pend.items():
        for tipo, vals in ks.items():
            for v in vals:
                por_chave.setdefault((tipo, v), set()).add(caso)
    tipos = {t: sorted(v for (tt, v) in por_chave if tt == t) for t in ("email", "telefone", "codigo")}
    achados: set[int] = set()
    n = max(len(x) for x in tipos.values())
    for i in range(0, n, lote):
        df = pedidos_por_chaves(tipos["email"][i:i + lote], tipos["telefone"][i:i + lote], tipos["codigo"][i:i + lote],
                                "2025-01-01", hoje.isoformat())
        for r in df.to_dict("records"):
            atual = r.get("dt_atualizacao_utc")
            if (desde is not None and atual is not None and str(atual)[:19] <= desde.strftime("%Y-%m-%d %H:%M:%S")
                    and not _em_dia_novo(r, dias_novos)):
                continue
            achados |= por_chave.get(("email", r.get("id_cliente")), set())
            achados |= por_chave.get(("telefone", r.get("hs_telefone10")), set())
            cit = r.get("ids_pedido_citavel")
            for cod in (_json.loads(cit) if isinstance(cit, str) else (cit or [])):
                achados |= por_chave.get(("codigo", codigo_normalizado(str(cod))), set())
    return achados
