"""Confiança por indicador do caso (feature 002: US1, US3; contrato `contracts/indicadores-caso.md`).

Cada indicador lido pelo Jev guarda a sua resposta, confiança e faixa, calculadas só das respostas que
pertencem a ele. Substitui o selo único (`cd_faixa_min` = pior de todas as marcas) como base do filtro
"só alta" do dashboard (FR-001 a FR-007). Indicadores do banco não passam por aqui (FR-005).

Regras:
- `max_sim` ("aconteceu em alguma mensagem"): P = maior P(sim) entre as mensagens do lado certo;
  resposta sim se P ≥ 0,5; confiança = max(P, 1 − P); a mensagem decisiva é a de maior P (FR-002).
- `primeira_oferta` / `ultima_do_cliente`: resposta e confiança daquela mensagem (FR-003).
- `de_fechamento`: uma por pergunta do fechamento (FR-004).
- `irritacao` (US3): valor = Σ P(nível) × nível ÷ 4 × 10; confiança = chance de o nível estar a no máximo 1 degrau
  do valor calculado (FR-011/012; "±1 nível", decisão do Gabriel em 02/10). Vale também para a satisfação (C13).
- A faixa sempre usa os cortes **da pergunta de origem** (FR-026), não um corte global.
- Sem mensagem do lado certo → `nao_se_aplica`, sem confiança e sem faixa (não conta como indefinido).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime

from sqlalchemy import text

from motor.regras.negociacao import Marca, Mensagem
from motor.sensor.faixas import faixa

NAO_SE_APLICA = "nao_se_aplica"
CORTE_OFERTA = 0.7  # mesmo corte de B1 do valor da oferta (motor/sensor/valor_oferta.py)

# (indicador, pergunta, lado) — tabela do contrato §1
MAX_SIM = (
    ("pediu_reembolso", "A2", "cliente"),
    ("ameacou_disputa", "A5", "cliente"),
    ("falou_saude", "A6", "cliente"),
    ("nao_reconhece_compra", "A7", "cliente"),
    ("informou_devolucao", "A10", "cliente"),
    ("ja_recebeu_estorno", "A11", "cliente"),
    ("acusou_golpe", "A13", "cliente"),
    ("promessa_anuncio", "A9", "cliente"),
    ("tentou_reter", "B1", "agente"),
)
FECHAMENTO = {"C1": "motivo", "C5": "por_que_perdeu", "C13": "satisfacao_fim"}
# perguntas que saíram do catálogo (v3.2): a linha vigente é fechada na próxima montagem do caso
OBSOLETOS = frozenset({"abertura_manter", "promessa_fora_politica", "motivo_real_diferente"})
INDICADORES_FECHAMENTO = frozenset({*FECHAMENTO.values(), "submotivo"})


@dataclass(frozen=True)
class Cortes:
    tipo: str  # noul · choice · score
    alto: float
    baixo: float


@dataclass(frozen=True)
class Indicador:
    cd_indicador: str
    cd_pergunta: str
    ds_resposta: str | None
    vl_valor: float | None = None
    vl_confianca: float | None = None
    cd_faixa: str | None = None
    id_mensagem_origem: int | None = None
    cd_versao: str | None = None  # versão do catálogo da marca que decidiu (None = a da leitura atual)
    js_probabilidades: str | None = None  # só escala (irritação, satisfação): distribuição para recalcular a confiança


INDEFINIDO = "indefinido"


def _r(v: float | None, n: int = 4) -> float | None:
    return round(float(v), n) if v is not None else None


def _faixa(cod: str, conf: float | None, cortes: Mapping[str, Cortes]) -> str:
    if conf is None:
        return "indefinido"
    c = cortes.get(cod) or Cortes("choice", 0.85, 0.65)
    # conf já é a confiança final (no noul, max(P, 1-P)): avalia como choice para não converter de novo
    return faixa("choice", min(max(conf, 0.0), 1.0), c.alto, c.baixo)


def _nao_se_aplica(cd: str, cod: str) -> Indicador:
    return Indicador(cd, cod, NAO_SE_APLICA)


def _sem_resposta(cd: str, cod: str) -> Indicador:
    return Indicador(cd, cod, None, cd_faixa="indefinido")


def _id(m: Mensagem) -> int | None:
    return int(m.id_mensagem) if m.id_mensagem is not None else None


def max_sim(msgs: Sequence[Mensagem], cd: str, cod: str, lado: str, cortes: Mapping[str, Cortes]) -> Indicador:
    do_lado = [m for m in msgs if m.autor == lado]
    if not do_lado:
        return _nao_se_aplica(cd, cod)
    cand = [(m, m.marcas[cod].p) for m in do_lado if cod in m.marcas and m.marcas[cod].p is not None]
    if not cand:
        return _sem_resposta(cd, cod)
    m, p = max(cand, key=lambda x: x[1])
    conf = max(p, 1 - p)
    fx = _faixa(cod, conf, cortes)
    # sinal sem confiança não é "sim" nem "não" (C7, decisão do Gabriel em 01/10: caso 002, A10 com P = 0,62)
    resp = INDEFINIDO if fx == "indefinido" else "sim" if p >= 0.5 else "nao"
    return Indicador(cd, cod, resp, _r(p), _r(conf), fx, _id(m), m.marcas[cod].versao)


def _conf(mk: Marca) -> float | None:
    if mk.conf is not None:
        return float(mk.conf)
    return max(mk.p, 1 - mk.p) if mk.p is not None else None


def _da_mensagem(cd: str, cod: str, m: Mensagem, cortes: Mapping[str, Cortes]) -> Indicador:
    mk = m.marcas.get(cod)
    if mk is None or mk.resp is None:
        return Indicador(cd, cod, None, cd_faixa="indefinido", id_mensagem_origem=_id(m))
    conf = _conf(mk)
    return Indicador(cd, cod, str(mk.resp), None, _r(conf), _faixa(cod, conf, cortes), _id(m), mk.versao)


def primeira_oferta(msgs: Sequence[Mensagem], cortes: Mapping[str, Cortes]) -> Indicador:
    """Tipo da 1ª oferta: B2 da 1ª mensagem do agente com P(B1) ≥ 0,70."""
    for m in msgs:
        b1 = m.marcas.get("B1")
        if m.autor == "agente" and b1 is not None and b1.p is not None and b1.p >= CORTE_OFERTA:
            return _da_mensagem("tipo_1a_oferta", "B2", m, cortes)
    return _nao_se_aplica("tipo_1a_oferta", "B2")


def estagio_final(msgs: Sequence[Mensagem], cortes: Mapping[str, Cortes]) -> Indicador:
    """Mesma regra do funil (regras/negociacao.py): a última mensagem do cliente com estágio de verdade, pulando
    "não se aplica"/"outro" e respostas indefinidas ("ok, obrigado" não apaga o estágio). Sem nenhuma, a última."""
    from motor.regras.negociacao import ESTAGIOS_NEUTROS

    do_cliente = [m for m in msgs if m.autor == "cliente"]
    if not do_cliente:
        return _nao_se_aplica("estagio_final", "A3")
    for m in reversed(do_cliente):
        mk = m.marca("A3")
        if mk is not None and mk.resp and mk.resp not in ESTAGIOS_NEUTROS:
            return _da_mensagem("estagio_final", "A3", m, cortes)
    return _da_mensagem("estagio_final", "A3", do_cliente[-1], cortes)


def ultima_do_cliente(msgs: Sequence[Mensagem], cd: str, cod: str, cortes: Mapping[str, Cortes]) -> Indicador:
    do_cliente = [m for m in msgs if m.autor == "cliente"]
    if not do_cliente:
        return _nao_se_aplica(cd, cod)
    return _da_mensagem(cd, cod, do_cliente[-1], cortes)


def irritacao(msgs: Sequence[Mensagem], posicao: str, cortes: Mapping[str, Cortes]) -> Indicador:
    """Irritação 0–10 da 1ª (`entrada`) ou da última (`saida`) mensagem do cliente (US3)."""
    cd = f"irritacao_{posicao}"
    do_cliente = [m for m in msgs if m.autor == "cliente"]
    if not do_cliente:
        return _nao_se_aplica(cd, "A4")
    m = do_cliente[0] if posicao == "entrada" else do_cliente[-1]
    mk = m.marcas.get("A4")
    esc = escala_0a10(mk.probs if mk else None)
    if esc is None:
        return Indicador(cd, "A4", None, cd_faixa="indefinido", id_mensagem_origem=_id(m))
    valor, conf, dist = esc
    return Indicador(cd, "A4", f"{valor:.2f}", _r(valor), _r(conf), _faixa("A4", conf, cortes), _id(m), mk.versao, dist)


def escala_0a10(probs: Mapping | None) -> tuple[float, float, str] | None:
    """Pergunta de escala 0–4 do Jev (irritação A4, satisfação C13) → nota 0–10: média dos níveis pesada pelas chances,
    ÷ 4 × 10; confiança "±1 nível" em volta da média (FR-012). Devolve (nota, confiança, distribuição em JSON)."""
    pr = {int(k): float(v) for k, v in (probs or {}).items() if str(k).isdigit()}
    total = sum(pr.values())
    if not total:
        return None
    media = sum(n * p for n, p in pr.items()) / total
    return media / 4 * 10, perto_de(pr, media) / total, json.dumps({str(k): round(v, 4) for k, v in sorted(pr.items())})


def perto_de(probs: Mapping[int, float], centro: float, degraus: float = 1.0) -> float:
    """Chance somada dos níveis a no máximo `degraus` do centro (confiança de escala, "±1 nível")."""
    return sum(p for n, p in probs.items() if abs(n - centro) <= degraus + 1e-9)


def indicadores_das_mensagens(msgs: Sequence[Mensagem], cortes: Mapping[str, Cortes]) -> list[Indicador]:
    out = [max_sim(msgs, cd, cod, lado, cortes) for cd, cod, lado in MAX_SIM]
    out.append(primeira_oferta(msgs, cortes))
    out.append(estagio_final(msgs, cortes))
    out.append(irritacao(msgs, "entrada", cortes))
    out.append(irritacao(msgs, "saida", cortes))
    return out


def de_fechamento(respostas: Mapping[str, Mapping], cortes: Mapping[str, Cortes]) -> list[Indicador]:
    """`respostas`: {cód. da pergunta: {resp, p, conf}} das perguntas lidas nesta leitura. As não lidas ficam de fora
    (a linha vigente delas não muda)."""
    out = []
    for cod, r in respostas.items():
        cd = "submotivo" if cod.startswith("C2_") else FECHAMENTO.get(cod)
        if cd is None:
            continue
        mk = Marca.de(r)
        if mk.resp is None:
            out.append(_sem_resposta(cd, cod))
            continue
        conf, dist, resp, valor = _conf(mk), None, str(mk.resp), _r(mk.p)
        if cod == "C13":  # satisfação 0–10, mesma conta da irritação (C8, decisão do Gabriel em 01/10)
            esc = escala_0a10(mk.probs)
            if esc is not None:
                valor, conf, dist = esc
            elif str(mk.resp).isdigit():  # leitura sem distribuição: só o nível escolhido
                valor = int(mk.resp) / 4 * 10
            resp, valor = (f"{valor:.2f}", _r(valor)) if valor is not None else (resp, None)
        out.append(Indicador(cd, cod, resp, valor, _r(conf), _faixa(cod, conf, cortes), js_probabilidades=dist))
    return out


def cortes_do_catalogo(versao: str | None = None) -> dict[str, Cortes]:
    """Cortes de todas as perguntas da versão do catálogo (padrão: a versão em uso pelo sensor)."""
    from motor.sensor.etapa import VERSAO_CATALOGO, perguntas

    v = versao or VERSAO_CATALOGO
    return {cod: Cortes(q["tipo"], q["alto"], q["baixo"])
            for bloco in ("A_cliente", "B_agente", "C_fechamento") for cod, q in perguntas(bloco, v).items()}


# --- gravação com vigência -------------------------------------------------------------------------------------------

CAMPOS = ("ds_resposta", "vl_valor", "vl_confianca", "cd_faixa", "id_mensagem_origem", "cd_pergunta")


def _hash(i: Indicador, versao: str) -> str:
    d = asdict(i)
    return hashlib.sha256(json.dumps([d[c] for c in CAMPOS] + [i.cd_versao or versao], default=str).encode()).hexdigest()


def _como_dt(v) -> datetime:
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v))  # SQLite dos testes devolve texto


def gravar(conn, id_caso: int, indicadores: Iterable[Indicador], versao: str, agora: datetime) -> int:
    """Grava só o que mudou: fecha a linha vigente (`dt_vigencia_fim = agora`) e abre a nova. Indicador que não veio
    na lista não é tocado. Devolve quantas linhas novas entraram."""
    agora = agora.replace(tzinfo=None)
    vig = {r[0]: (r[1], r[2]) for r in conn.execute(text(
        "SELECT cd_indicador, hs_linha, dt_vigencia_ini FROM fct_caso_indicador "
        "WHERE id_caso = :c AND dt_vigencia_fim IS NULL"), {"c": id_caso})}
    novas = 0
    for cd in OBSOLETOS & set(vig):
        conn.execute(text("UPDATE fct_caso_indicador SET dt_vigencia_fim = :a WHERE id_caso = :c AND cd_indicador = :i "
                          "AND dt_vigencia_fim IS NULL"), {"a": agora, "c": id_caso, "i": cd})
    for i in indicadores:
        hs = _hash(i, versao)
        atual = vig.get(i.cd_indicador)
        if atual and atual[0] == hs:
            continue
        linha = {"c": id_caso, "ind": i.cd_indicador, "resp": i.ds_resposta, "val": i.vl_valor, "conf": i.vl_confianca,
                 "fx": i.cd_faixa, "orig": i.id_mensagem_origem, "perg": i.cd_pergunta, "ver": i.cd_versao or versao,
                 "ini": agora, "probs": i.js_probabilidades,
                 "hs": hs}
        if atual and _como_dt(atual[1]) == agora:  # mesma leitura (mesmo instante): corrige no lugar
            conn.execute(text(
                "UPDATE fct_caso_indicador SET ds_resposta=:resp, vl_valor=:val, vl_confianca=:conf, js_probabilidades=:probs, cd_faixa=:fx, "
                "id_mensagem_origem=:orig, cd_pergunta=:perg, cd_versao_catalogo=:ver, hs_linha=:hs "
                "WHERE id_caso=:c AND cd_indicador=:ind AND dt_vigencia_ini=:ini"), linha)
        else:
            if atual:
                conn.execute(text(
                    "UPDATE fct_caso_indicador SET dt_vigencia_fim = :ini "
                    "WHERE id_caso = :c AND cd_indicador = :ind AND dt_vigencia_fim IS NULL"), linha)
            conn.execute(text(
                "INSERT INTO fct_caso_indicador (id_caso, cd_indicador, ds_resposta, vl_valor, vl_confianca, js_probabilidades, "
                "cd_faixa, id_mensagem_origem, cd_pergunta, cd_versao_catalogo, dt_vigencia_ini, dt_vigencia_fim, hs_linha) "
                "VALUES (:c, :ind, :resp, :val, :conf, :probs, :fx, :orig, :perg, :ver, :ini, NULL, :hs)"), linha)
        novas += 1
    return novas


def vigente(conn, id_caso: int, cd_indicador: str) -> dict | None:
    r = conn.execute(text(
        "SELECT ds_resposta, vl_valor, vl_confianca, cd_faixa, cd_versao_catalogo, dt_vigencia_ini "
        "FROM fct_caso_indicador WHERE id_caso = :c AND cd_indicador = :i AND dt_vigencia_fim IS NULL"),
        {"c": id_caso, "i": cd_indicador}).mappings().first()
    return dict(r) if r else None
