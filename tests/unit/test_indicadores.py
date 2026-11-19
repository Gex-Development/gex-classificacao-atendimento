"""Confiança por indicador do caso (feature 002, US1 e US3; contracts/indicadores-caso.md)."""

from datetime import timedelta

import pytest

from motor.indicadores import (
    NAO_SE_APLICA,
    Cortes,
    de_fechamento,
    indicadores_das_mensagens,
    irritacao,
    estagio_final,
    max_sim,
    primeira_oferta,
    ultima_do_cliente,
)
from motor.regras.negociacao import Mensagem, para_utc

T0 = para_utc("2026-09-01T12:00:00Z")
CORTES = {cod: Cortes(tipo, 0.85, 0.65) for cod, tipo in [
    ("A2", "noul"), ("A5", "noul"), ("A6", "noul"), ("A7", "noul"), ("A8", "noul"), ("A9", "noul"), ("A10", "noul"),
    ("A11", "noul"), ("A13", "noul"), ("B1", "noul"), ("B5", "noul"), ("A3", "choice"), ("B2", "choice"),
    ("A4", "score"), ("C1", "choice"), ("C3", "noul"), ("C5", "choice"), ("C13", "score"), ("C2_saude", "choice")]}


def msg(autor, minuto, idm, **marcas):
    return Mensagem(autor, T0 + timedelta(minutes=minuto), marcas, id_mensagem=idm)


def noul(p):
    return {"resp": "sim" if p >= 0.5 else "nao", "p": p, "faixa": "alta"}


def choice(resp, conf, faixa="alta"):
    return {"resp": resp, "conf": conf, "faixa": faixa}


def test_max_sim_cenario_1_da_us1():
    msgs = [msg("cliente", 0, 1, A2=noul(0.02)), msg("cliente", 5, 2, A2=noul(0.05)), msg("cliente", 9, 3, A2=noul(0.97))]
    i = max_sim(msgs, "pediu_reembolso", "A2", "cliente", CORTES)
    assert (i.ds_resposta, i.vl_confianca, i.cd_faixa, i.id_mensagem_origem) == ("sim", 0.97, "alta", 3)
    assert i.vl_valor == 0.97


def test_max_sim_nao_com_confianca_do_nao():
    msgs = [msg("cliente", 0, 1, A2=noul(0.04)), msg("cliente", 5, 2, A2=noul(0.01))]
    i = max_sim(msgs, "pediu_reembolso", "A2", "cliente", CORTES)
    assert (i.ds_resposta, i.vl_confianca, i.cd_faixa) == ("nao", 0.96, "alta")


def test_resposta_indefinida_de_outra_pergunta_nao_afeta_o_indicador():
    """Cenário 2 da US1: o "ok, obrigado" com estágio indefinido não mexe em "pediu reembolso"."""
    msgs = [msg("cliente", 0, 1, A2=noul(0.95), A3=choice("pediu_reembolso", 0.9)),
            msg("cliente", 5, 2, A2=noul(0.02), A3=choice("outro", 0.30, "indefinido"))]
    assert max_sim(msgs, "pediu_reembolso", "A2", "cliente", CORTES).cd_faixa == "alta"
    assert ultima_do_cliente(msgs, "estagio_final", "A3", CORTES).cd_faixa == "indefinido"


def test_sem_mensagem_do_lado_certo_nao_se_aplica():
    msgs = [msg("cliente", 0, 1, A2=noul(0.9))]
    i = max_sim(msgs, "tentou_reter", "B1", "agente", CORTES)
    assert i.ds_resposta == NAO_SE_APLICA and i.vl_confianca is None and i.cd_faixa is None


def test_lado_com_mensagem_mas_sem_resposta_e_indefinido():
    msgs = [msg("cliente", 0, 1)]
    i = max_sim(msgs, "pediu_reembolso", "A2", "cliente", CORTES)
    assert i.ds_resposta is None and i.cd_faixa == "indefinido"


def test_faixa_usa_os_cortes_da_pergunta():
    cortes = {**CORTES, "A2": Cortes("noul", 0.75, 0.60)}
    msgs = [msg("cliente", 0, 1, A2=noul(0.80))]
    assert max_sim(msgs, "pediu_reembolso", "A2", "cliente", CORTES).cd_faixa == "a_confirmar"
    assert max_sim(msgs, "pediu_reembolso", "A2", "cliente", cortes).cd_faixa == "alta"


def test_tipo_da_1a_oferta_usa_a_1a_mensagem_com_b1_acima_do_corte():
    msgs = [msg("cliente", 0, 1, A2=noul(0.9)),
            msg("agente", 2, 2, B1=noul(0.60), B2=choice("parcial", 0.95)),   # abaixo de 0,70: não é oferta
            msg("agente", 4, 3, B1=noul(0.90), B2=choice("bonus", 0.70)),
            msg("agente", 6, 4, B1=noul(0.95), B2=choice("parcial", 0.99))]
    i = primeira_oferta(msgs, CORTES)
    assert (i.ds_resposta, i.vl_confianca, i.cd_faixa, i.id_mensagem_origem) == ("bonus", 0.70, "a_confirmar", 3)


def test_sem_oferta_tipo_da_1a_oferta_nao_se_aplica():
    msgs = [msg("agente", 0, 1, B1=noul(0.1), B2=choice("nenhuma", 0.9))]
    assert primeira_oferta(msgs, CORTES).ds_resposta == NAO_SE_APLICA


def test_estagio_final_usa_a_ultima_mensagem_do_cliente():
    msgs = [msg("cliente", 0, 1, A3=choice("pediu_reembolso", 0.9)), msg("agente", 2, 2),
            msg("cliente", 4, 3, A3=choice("aceitou", 0.88))]
    i = ultima_do_cliente(msgs, "estagio_final", "A3", CORTES)
    assert (i.ds_resposta, i.cd_faixa, i.id_mensagem_origem) == ("aceitou", "alta", 3)


def test_indicadores_do_fechamento():
    fech = {"C1": {"resp": "Saúde", "conf": 0.91}, "C2_saude": {"resp": "Efeito colateral", "conf": 0.70},
            "C3": {"resp": "nao", "p": 0.10}, "C5": {"resp": "recebeu_reembolso", "conf": 0.5}}
    ind = {i.cd_indicador: i for i in de_fechamento(fech, CORTES)}
    assert (ind["motivo"].ds_resposta, ind["motivo"].cd_faixa) == ("Saúde", "alta")
    assert (ind["submotivo"].cd_pergunta, ind["submotivo"].cd_faixa) == ("C2_saude", "a_confirmar")
    assert "motivo_real_diferente" not in ind  # C3 saiu na v3.2
    assert ind["por_que_perdeu"].cd_faixa == "indefinido"
    assert "satisfacao_fim" not in ind  # não lida nesta leitura: não mexe na linha vigente


def test_todos_os_indicadores_das_mensagens_do_contrato():
    msgs = [msg("cliente", 0, 1, A2=noul(0.9), A4={"resp": "1", "conf": 0.9, "probs": {"0": 0.1, "1": 0.9}})]
    cods = {i.cd_indicador for i in indicadores_das_mensagens(msgs, CORTES)}
    assert cods == {"pediu_reembolso", "ameacou_disputa", "falou_saude", "nao_reconhece_compra", "informou_devolucao",
                    "ja_recebeu_estorno", "acusou_golpe", "promessa_anuncio", "tentou_reter",
                    "tipo_1a_oferta", "estagio_final", "irritacao_entrada", "irritacao_saida"}


# --- US3: irritação 0–10 -------------------------------------------------------------------------------------------

def a4(probs):
    return {"resp": max(probs, key=probs.get), "conf": max(probs.values()), "probs": probs}


def test_irritacao_cenario_1_da_us3():
    msgs = [msg("cliente", 0, 1, A4=a4({"0": 0.0, "1": 0.0, "2": 0.3, "3": 0.7, "4": 0.0}))]
    i = irritacao(msgs, "entrada", CORTES)
    assert i.vl_valor == pytest.approx(6.75) and i.ds_resposta == "6.75" and i.id_mensagem_origem == 1


def test_irritacao_uma_mensagem_entrada_igual_saida():
    msgs = [msg("cliente", 0, 1, A4=a4({"0": 0.1, "1": 0.9}))]
    assert irritacao(msgs, "entrada", CORTES).vl_valor == irritacao(msgs, "saida", CORTES).vl_valor


def test_irritacao_entrada_e_saida_sao_1a_e_ultima_do_cliente():
    msgs = [msg("cliente", 0, 1, A4=a4({"4": 1.0})), msg("agente", 1, 2), msg("cliente", 2, 3, A4=a4({"0": 1.0}))]
    assert irritacao(msgs, "entrada", CORTES).vl_valor == 10.0
    assert irritacao(msgs, "saida", CORTES).vl_valor == 0.0


def test_irritacao_sem_mensagem_do_cliente_fica_vazia_e_nao_zero():
    i = irritacao([msg("agente", 0, 1)], "entrada", CORTES)
    assert i.vl_valor is None and i.ds_resposta == NAO_SE_APLICA


def test_irritacao_confianca_mais_ou_menos_um_nivel():
    """Exemplos da explicação ao Gabriel (02/10): a chance dos níveis a até 1 degrau do valor calculado."""
    exemplo = irritacao([msg("cliente", 0, 1, A4=a4({"1": 0.02, "2": 0.38, "3": 0.59, "4": 0.01}))], "entrada", CORTES)
    assert exemplo.vl_valor == pytest.approx(6.475) and exemplo.vl_confianca == pytest.approx(0.97)
    assert exemplo.cd_faixa == "alta"
    espalhada = irritacao([msg("cliente", 0, 1, A4=a4({"0": 0.5, "4": 0.5}))], "entrada", CORTES)
    assert espalhada.vl_confianca == pytest.approx(0.0) and espalhada.cd_faixa == "indefinido"
    meio = irritacao([msg("cliente", 0, 1, A4=a4({"2": 0.7, "4": 0.3}))], "entrada", CORTES)
    assert meio.vl_confianca == pytest.approx(0.7) and meio.cd_faixa == "a_confirmar"


def test_satisfacao_confianca_mais_ou_menos_um_nivel():
    fech = {"C13": {"resp": "3", "conf": 0.55, "probs": {"2": 0.40, "3": 0.55, "4": 0.03, "0": 0.02}}}
    ind = {i.cd_indicador: i for i in de_fechamento(fech, CORTES)}
    # centro na média (2,57), como a irritação (C8): níveis 2 e 3 ficam a até 1 degrau
    assert ind["satisfacao_fim"].vl_confianca == pytest.approx(0.95) and ind["satisfacao_fim"].cd_faixa == "alta"


# --- gravação com vigência ------------------------------------------------------------------------------------------

def test_gravar_so_quando_muda_e_fecha_a_vigente():
    from datetime import datetime

    from sqlalchemy import create_engine, text

    from motor.indicadores import Indicador, gravar

    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("""CREATE TABLE fct_caso_indicador (id_caso INT, cd_indicador TEXT, ds_resposta TEXT, vl_valor REAL,
            vl_confianca REAL, js_probabilidades TEXT, cd_faixa TEXT, id_mensagem_origem INT, cd_pergunta TEXT, cd_versao_catalogo TEXT,
            dt_vigencia_ini TIMESTAMP, dt_vigencia_fim TIMESTAMP, hs_linha TEXT,
            PRIMARY KEY (id_caso, cd_indicador, dt_vigencia_ini))"""))
        a = Indicador("pediu_reembolso", "A2", "sim", 0.9, 0.9, "alta", 1)
        t1, t2, t3 = datetime(2026, 10, 1, 10), datetime(2026, 10, 1, 11), datetime(2026, 10, 1, 12)
        assert gravar(c, 7, [a], "v3.1", t1) == 1
        assert gravar(c, 7, [a], "v3.1", t2) == 0  # igual: não grava
        b = Indicador("pediu_reembolso", "A2", "sim", 0.97, 0.97, "alta", 2)
        assert gravar(c, 7, [b], "v3.1", t3) == 1
        rows = c.execute(text("SELECT vl_valor, dt_vigencia_fim IS NULL FROM fct_caso_indicador ORDER BY dt_vigencia_ini")).all()
        assert [(r[0], bool(r[1])) for r in rows] == [(0.9, False), (0.97, True)]
        # mesma leitura (mesmo instante) corrige no lugar, sem duplicar a chave
        c2 = Indicador("pediu_reembolso", "A2", "sim", 0.98, 0.98, "alta", 2)
        assert gravar(c, 7, [c2], "v3.1", t3) == 1
        assert c.execute(text("SELECT COUNT(*) FROM fct_caso_indicador")).scalar() == 2



def test_estagio_final_segue_a_regra_do_funil():
    """002 (validação): "ok, obrigado" no fim não apaga o estágio; indefinido também não conta."""
    msgs = [msg("cliente", 0, 1, A3=choice("pediu_reembolso", 0.9)), msg("agente", 1, 2),
            msg("cliente", 2, 3, A3=choice("aceitou", 0.88)), msg("cliente", 3, 4, A3=choice("nao_se_aplica", 0.60)),
            msg("cliente", 4, 5, A3=choice("recusou_firme", 0.40, "indefinido"))]
    i = estagio_final(msgs, CORTES)
    assert (i.ds_resposta, i.id_mensagem_origem, i.cd_faixa) == ("aceitou", 3, "alta")
    so_neutras = [msg("cliente", 0, 1, A3=choice("nao_se_aplica", 0.9))]
    assert estagio_final(so_neutras, CORTES).ds_resposta == "nao_se_aplica"


def test_sinal_sem_confianca_fica_indefinido():
    """C7 (01/10, caso 002): A10 com P = 0,62 não é "sim" nem "não"."""
    i = max_sim([msg("cliente", 0, 1, A10=noul(0.62))], "informou_devolucao", "A10", "cliente", CORTES)
    assert (i.ds_resposta, i.cd_faixa, i.vl_valor) == ("indefinido", "indefinido", 0.62)


def test_satisfacao_de_0_a_10_como_a_irritacao():
    """C8 (01/10): caso 002, "3" (satisfied) vira ~7,5 na escala de 0 a 10."""
    fech = {"C13": {"resp": "3", "conf": 0.9, "probs": {"3": 0.9, "4": 0.1}}}
    i = {x.cd_indicador: x for x in de_fechamento(fech, CORTES)}["satisfacao_fim"]
    assert i.vl_valor == pytest.approx(7.75) and i.ds_resposta == "7.75" and i.vl_confianca == pytest.approx(1.0)
    sem_dist = {x.cd_indicador: x for x in de_fechamento({"C13": {"resp": "2", "conf": 0.9}}, CORTES)}["satisfacao_fim"]
    assert sem_dist.vl_valor == 5.0
