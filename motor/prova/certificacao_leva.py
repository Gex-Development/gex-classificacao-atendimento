"""Leva de certificação (constituição 1.2.0, princípio IV; emenda aprovada pelo Gabriel em 07/10/2026).

Sorteia, da faixa ALTA, 50 itens por pergunta do dashboard principal: nas perguntas sim/não, 25 "sim" + 25 "não"
(senão vem quase tudo "não", o caso fácil). O Gabriel confirma ou corrige a resposta do motor no rotulador
("bater o olho"). Uma mensagem por caso, para a amostra não se concentrar em poucos casos. Só casos reais.

Saída: JSON com os itens e o contexto (texto mascarado: sem e-mail nem telefone, sem histórico citado de e-mail).
Uso: `uv run python -m motor.prova.certificacao_leva saida.json`. Motivo e submotivo (C1/C2) entram depois da leva
dos pares de motivo; "por que perdeu" (C5) entra com todos os casos da faixa alta que o Jev decidiu (até 50).
"""

from __future__ import annotations

import json
import random
import sys
from collections import defaultdict

from sqlalchemy import bindparam, text

from motor.fontes import chatwoot
from motor.persistencia.db import engine
from motor.sensor.etapa import perguntas
from motor.sensor.state import limpar, mascarar

SEMENTE = 20261007
N = 50
CONTEXTO_MSGS = 12  # mensagens antes do alvo
MAX_CHARS = 1200

# código → (rótulo para o Gabriel, lado, como sortear)
PERGUNTAS = {
    "A2": ("O cliente pede reembolso, cancelamento ou o dinheiro de volta nesta mensagem?", "cliente", "simnao"),
    "B1": ("O agente faz uma oferta de retenção nesta mensagem?", "agente", "simnao"),
    "B2": ("Qual é o tipo da oferta que o agente faz nesta mensagem?", "agente", "escolha"),
    "A3": ("Em que pé está a negociação nesta mensagem do cliente? (o foco é \"aceitou\")", "cliente", "aceitou"),
    "A5": ("O cliente ameaça disputa ou escalada (banco, chargeback, PayPal, advogado, BBB, avaliação pública)?",
           "cliente", "simnao"),
    "A13": ("O cliente acusa a empresa de golpe, fraude, roubo ou de enganá-lo?", "cliente", "simnao"),
}
ROTULO_OPCAO = {
    "sim": "Sim", "nao": "Não",
    "explorando": "Explorando", "pediu_reembolso": "Pediu reembolso", "respondendo_oferta": "Respondendo à oferta",
    "contra_proposta": "Contraproposta", "aceitou": "Aceitou", "recusou_firme": "Recusou firme",
    "esfriando": "Esfriando", "nao_se_aplica": "Não se aplica", "outro": "Outro",
    "parcial": "Reembolso parcial", "restocking": "Restocking", "reenvio": "Reenvio", "troca": "Troca",
    "bonus": "Bônus", "desconto_proxima": "Desconto na próxima", "prazo": "Mais prazo",
    "reembolso_total": "Reembolso total", "nenhuma": "Nenhuma oferta",
    "problema_real": "Problema real não resolvido", "irredutivel": "Irredutível (não aceitaria nada)",
    "oferta_fraca": "Oferta fraca", "ofertou_tarde": "Ofertou tarde",
}


def _texto(t: str | None) -> str:
    s = mascarar(limpar(t or "")).strip()
    return s[:MAX_CHARS] + (" […]" if len(s) > MAX_CHARS else "")


def _candidatos(conn, cod: str) -> list[tuple]:
    """(id_mensagem, id_caso, resposta) das marcas na faixa alta, em casos reais."""
    extra = ""
    if cod == "B2":  # tipo só faz sentido onde o agente ofertou (B1 = sim, alta)
        extra = ("AND EXISTS (SELECT 1 FROM fct_mensagem_marca b WHERE b.id_mensagem = mm.id_mensagem "
                 "AND b.cd_pergunta = 'B1' AND b.ds_resposta = 'sim' AND b.cd_faixa = 'alta')")
    return conn.execute(text(f"""
        SELECT mm.id_mensagem, p.id_caso, mm.ds_resposta
        FROM fct_mensagem_marca mm
        JOIN dim_mensagem m ON m.id_mensagem = mm.id_mensagem
        JOIN ponte_caso_conversa p ON p.id_conversa = m.id_conversa
        JOIN vw_caso_real vr ON vr.id_caso = p.id_caso
        WHERE mm.cd_pergunta = :c AND mm.cd_faixa = 'alta' {extra}"""), {"c": cod}).fetchall()


def _sortear(rng: random.Random, linhas: list[tuple], n: int, usados: set[int]) -> list[tuple]:
    rng.shuffle(linhas)
    out, casos = [], set()
    for idm, caso, resp in linhas:
        if caso in casos or idm in usados:
            continue
        out.append((idm, caso, resp))
        casos.add(caso)
        if len(out) == n:
            break
    return out


def amostra_mensagens(conn, rng: random.Random) -> list[dict]:
    itens = []
    for cod, (rotulo, lado, modo) in PERGUNTAS.items():
        linhas = _candidatos(conn, cod)
        usados: set[int] = set()
        if modo == "simnao":
            grupos = [[x for x in linhas if x[2] == "sim"], [x for x in linhas if x[2] == "nao"]]
            escolhidos = [y for g in grupos for y in _sortear(rng, g, N // 2, usados)]
        elif modo == "aceitou":  # 25 "aceitou" + 25 dos outros estágios (sem "não se aplica")
            grupos = [[x for x in linhas if x[2] == "aceitou"],
                      [x for x in linhas if x[2] not in ("aceitou", "nao_se_aplica")]]
            escolhidos = [y for g in grupos for y in _sortear(rng, g, N // 2, usados)]
        else:  # escolha (tipo da oferta): divide entre os tipos; o tipo mais comum não pode dominar a amostra
            por_tipo = defaultdict(list)
            for x in linhas:
                por_tipo[x[2]].append(x)
            cota = -(-N // max(len(por_tipo), 1))
            escolhidos = [y for g in por_tipo.values() for y in _sortear(rng, g, cota, usados)]
            casos = {y[1] for y in escolhidos}
            sobra = [x for x in linhas if x[1] not in casos and x not in escolhidos]
            escolhidos = (escolhidos + _sortear(rng, sobra, max(0, N - len(escolhidos)), usados))[:N]
        opcoes = list(perguntas("A_cliente" if lado == "cliente" else "B_agente")[cod]["criterios"].keys())
        if modo == "simnao":
            opcoes = ["sim", "nao"]
        for idm, caso, resp in escolhidos:
            itens.append({"id": f"{cod}-{idm}", "pergunta": cod, "texto_pergunta": rotulo, "tipo": "mensagem",
                          "id_mensagem": int(idm), "id_caso": int(caso), "resposta": resp,
                          "opcoes": [[o, ROTULO_OPCAO.get(o, o)] for o in opcoes]})
    return itens


def amostra_por_que_perdeu(conn, rng: random.Random) -> list[dict]:
    linhas = conn.execute(text("""
        SELECT i.id_caso, i.ds_resposta FROM fct_caso_indicador i JOIN vw_caso_real vr ON vr.id_caso = i.id_caso
        WHERE i.cd_indicador = 'por_que_perdeu' AND i.cd_pergunta = 'C5' AND i.cd_faixa = 'alta'
          AND i.dt_vigencia_fim IS NULL""")).fetchall()
    linhas = list(linhas)
    rng.shuffle(linhas)
    opcoes = list(perguntas("C_fechamento")["C5"]["criterios"].keys())
    return [{"id": f"C5-{caso}", "pergunta": "C5", "tipo": "caso", "id_caso": int(caso), "resposta": resp,
             "texto_pergunta": "O dinheiro voltou para o cliente. Por que perdemos este cliente?",
             "opcoes": [[o, ROTULO_OPCAO.get(o, o)] for o in opcoes]} for caso, resp in linhas[:N]]


def contexto(conn, itens: list[dict]) -> None:
    """Conversa até a mensagem-alvo (o que o Jev leu) ou o caso inteiro (C5), já mascarada."""
    ids_msg = [i["id_mensagem"] for i in itens if i["tipo"] == "mensagem"]
    conv_de = dict(conn.execute(text("SELECT id_mensagem, id_conversa FROM dim_mensagem WHERE id_mensagem IN :i")
                                .bindparams(bindparam("i", expanding=True)), {"i": ids_msg or [0]}).fetchall())
    casos = [i["id_caso"] for i in itens if i["tipo"] == "caso"]
    convs_caso: dict[int, list[int]] = defaultdict(list)
    for caso, conv in conn.execute(text("SELECT id_caso, id_conversa FROM ponte_caso_conversa WHERE id_caso IN :i")
                                   .bindparams(bindparam("i", expanding=True)), {"i": casos or [0]}):
        convs_caso[caso].append(conv)
    resumo = {r[0]: r[1:] for r in conn.execute(text("""
        SELECT id_caso, cd_resultado_reembolso, js_trajetoria_ofertas, cd_motivo_principal
        FROM fct_caso_extrato WHERE id_caso IN :i""").bindparams(bindparam("i", expanding=True)), {"i": casos or [0]})}
    todas = sorted(set(conv_de.values()) | {c for v in convs_caso.values() for c in v})
    with chatwoot.conexao() as cn:
        hist = chatwoot.mensagens_das_conversas(cn, todas)
        meta = chatwoot.conversas(cn, todas)
    for it in itens:
        if it["tipo"] == "mensagem":
            conv = conv_de.get(it["id_mensagem"])
            msgs = hist.get(conv, [])
            pos = next((k for k, m in enumerate(msgs) if m.id == it["id_mensagem"]), len(msgs) - 1)
            janela = msgs[max(0, pos - CONTEXTO_MSGS):pos + 1]
            it["caixa"] = (meta.get(conv) or {}).get("nm_caixa")
            it["mensagens"] = [{"autor": m.autor, "dt": str(m.dt_utc)[:16].replace("T", " "), "texto": _texto(m.texto),
                                "alvo": m.id == it["id_mensagem"]} for m in janela]
        else:
            msgs = sorted((m for c in convs_caso[it["id_caso"]] for m in hist.get(c, [])), key=lambda m: m.dt_utc)
            if len(msgs) > 40:
                msgs = msgs[:20] + msgs[-20:]
            it["caixa"] = (meta.get(convs_caso[it["id_caso"]][0]) or {}).get("nm_caixa") if convs_caso[it["id_caso"]] else None
            it["mensagens"] = [{"autor": m.autor, "dt": str(m.dt_utc)[:16].replace("T", " "), "texto": _texto(m.texto),
                                "alvo": False} for m in msgs]
            r = resumo.get(it["id_caso"])
            if r:
                ofertas = json.loads(r[1]) if isinstance(r[1], str) else (r[1] or [])
                it["resumo"] = {"resultado": r[0], "motivo": r[2],
                                "ofertas": [f"{o.get('tipo')} {o.get('vl') or ''}{'%' if o.get('unidade') == 'pc' else ''}"
                                            .strip() for o in ofertas]}


def main(saida: str) -> None:
    rng = random.Random(SEMENTE)
    with engine().connect() as conn:
        itens = amostra_mensagens(conn, rng) + amostra_por_que_perdeu(conn, rng)
        contexto(conn, itens)
    por = defaultdict(int)
    for i in itens:
        por[i["pergunta"]] += 1
    json.dump({"versao": "leva-1", "itens": itens}, open(saida, "w"), ensure_ascii=False)
    print(dict(por), "total", len(itens))


if __name__ == "__main__":
    main(sys.argv[1])
