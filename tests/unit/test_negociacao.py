from datetime import timedelta

from motor.regras.negociacao import EventoBanco, Mensagem, negociar, para_utc

T0 = para_utc("2026-09-01T12:00:00Z")


def _dt(minutos):
    return T0 + timedelta(minutes=minutos)


def cli(minuto, faixa="alta", **marcas):
    return Mensagem("cliente", _dt(minuto), {k: {"resp": v, "faixa": faixa} for k, v in marcas.items()})


def oferta(minuto, tipo="parcial", pc=None, faixa="alta", agente=7):
    return Mensagem("agente", _dt(minuto), {"B1": {"resp": "sim", "faixa": faixa}, "B2": {"resp": tipo}},
                    id_agente=agente, pc_oferta=pc)


def ag(minuto, **marcas):
    marcas = {"B1": {"resp": "nao"}} | {k: {"resp": v} for k, v in marcas.items()}
    return Mensagem("agente", _dt(minuto), marcas, id_agente=7)


def faixa_oferta(pc):
    return "100" if pc >= 1 else "30-49" if pc >= 0.3 else "10-19" if pc >= 0.1 else "1-9"


def test_exemplo_tasks_duas_rodadas_escalonou_aceita_40():
    msgs = [
        cli(0, A2="sim", A3="pediu_reembolso"),
        ag(5),                                   # sondagem: não é oferta
        oferta(10, pc=0.10),
        cli(20, A3="recusou_firme"),             # reação
        oferta(25, pc=0.30),
        oferta(27, pc=0.40),                     # sem reação no meio: rodada nova mesmo assim (C10, 01/10)
        cli(40, A3="aceitou"),
    ]
    n = negociar(msgs, faixa_oferta=faixa_oferta)
    assert n.fl_pediu_reembolso and n.fl_teve_oportunidade and n.fl_tentou_reter
    assert n.qt_rodadas == 3
    assert n.fl_escalonou
    assert n.oferta_aceita.pc == 0.40 and n.cd_oferta_aceita == "parcial"
    assert n.dt_aceite == _dt(40)
    assert [(o["seq"], o["pc"], o["faixa"]) for o in n.js_trajetoria_ofertas] == [
        (1, 0.10, "10-19"), (2, 0.30, "30-49"), (3, 0.40, "30-49")]
    assert n.idx_primeira_oferta == 2
    assert n.qt_min_ate_1a_oferta == 10 and n.qt_msgs_ate_1a_oferta == 2
    assert n.cd_estagio_final == "aceitou"
    assert n.cd_faixa_min == "alta"


def test_trajetoria_parcial_10_30_total():
    msgs = [
        cli(0, A2="sim"),
        oferta(5, pc=0.10),
        cli(10, A3="recusou_firme"),
        oferta(15, pc=0.30),
        cli(20, A3="recusou_firme"),
        oferta(25, tipo="reembolso_total"),
    ]
    n = negociar(msgs, faixa_oferta=faixa_oferta)
    assert [(o["tipo"], o["pc"]) for o in n.js_trajetoria_ofertas] == [
        ("parcial", 0.10), ("parcial", 0.30), ("reembolso_total", 1.0)]
    assert n.qt_rodadas == 3 and n.fl_escalonou
    assert n.fl_concedeu_total and not n.fl_concedeu_total_direto
    assert n.js_trajetoria_ofertas[-1]["faixa"] == "100"


def test_direto_no_total_e_escalonamento():
    n = negociar([cli(0, A2="sim"), oferta(5, tipo="reembolso_total")])
    assert n.fl_escalonou and n.fl_concedeu_total_direto and n.qt_rodadas == 1


def test_oferta_que_cai_nao_escalona():
    n = negociar([cli(0, A2="sim"), oferta(5, pc=0.30), cli(8), oferta(10, pc=0.10)])
    assert not n.fl_escalonou and n.qt_rodadas == 2


def test_estagio_que_oscila_vale_o_ultimo():
    msgs = [
        cli(0, A2="sim", A3="pediu_reembolso"),
        oferta(5, pc=0.2),
        cli(10, A3="aceitou"),
        cli(15, A3="recusou_firme"),
        cli(20, A3="contra_proposta"),
        cli(25, A3="esfriando"),
        cli(30, A3="nao_se_aplica"),  # neutro: não apaga o estágio
    ]
    n = negociar(msgs)
    assert n.cd_estagio_final == "esfriando"


def test_indefinido_nunca_acende_e_a_confirmar_rebaixa():
    n = negociar([cli(0, faixa="indefinido", A2="sim"), oferta(5, pc=0.1, faixa="indefinido")])
    assert not n.fl_pediu_reembolso and not n.fl_tentou_reter and n.cd_faixa_min == "alta"
    n = negociar([cli(0, faixa="a_confirmar", A2="sim"), oferta(5, pc=0.1)])
    assert n.fl_pediu_reembolso and n.fl_tentou_reter and n.cd_faixa_min == "a_confirmar"


def test_oportunidade_exige_mesa_vazia_e_dinheiro_nao_saido():
    # pedido com a oferta na mesa não é oportunidade nova
    n = negociar([cli(0), oferta(5, pc=0.1), cli(10, A2="sim")])
    assert n.fl_pediu_reembolso and not n.fl_teve_oportunidade
    # pedido depois do reembolso total já executado
    n = negociar([cli(60, A2="sim")], dt_reembolso_total=_dt(0))
    assert n.fl_pediu_reembolso and not n.fl_teve_oportunidade


def test_so_mensagens_nossas_nao_conta_oferta():
    n = negociar([oferta(0, pc=0.1), oferta(60, pc=0.2)])
    assert n.fl_so_mensagens_nossas and not n.fl_tentou_reter and n.qt_rodadas == 0


def test_retido_falso():
    msgs = [cli(0, A2="sim"), oferta(5, pc=0.3), cli(10, A3="aceitou")]
    parcial = EventoBanco(_dt(60), "refund", 0.3, "gex")
    cb = EventoBanco(_dt(60 * 24 * 90), "chargeback", 0.7, "disputa")
    assert negociar(msgs, eventos_banco=[parcial, cb]).fl_retido_falso
    assert not negociar(msgs, eventos_banco=[parcial]).fl_retido_falso
    # aceite de retenção sem estorno, depois disputa → também retido falso
    assert negociar(msgs, eventos_banco=[cb]).fl_retido_falso
    # reembolso total seguido de chargeback: disputa, mas não é retido falso
    total = EventoBanco(_dt(60), "refund", 1.0, "gex")
    assert not negociar([cli(0, A2="sim")], eventos_banco=[total, cb]).fl_retido_falso


def test_mesma_oferta_repetida_e_reforco_nao_rodada():
    from motor.regras.negociacao import Mensagem, negociar

    def ag(dt, tipo, pc=None):
        return Mensagem("agente", dt, {"B1": {"resp": "sim", "p": 0.95}, "B2": {"resp": tipo}}, pc_oferta=pc)

    def cl(dt, a2="nao", a3="respondendo_oferta"):
        return Mensagem("cliente", dt, {"A2": {"resp": a2, "p": 0.9 if a2 == "sim" else 0.1}, "A3": {"resp": a3}})

    msgs = [cl("2026-09-01T10:00:00Z", "sim", "pediu_reembolso"),
            ag("2026-09-01T11:00:00Z", "restocking", 0.8),
            cl("2026-09-01T12:00:00Z"),                       # questiona
            ag("2026-09-01T13:00:00Z", "restocking", 0.8),    # reexplica a MESMA oferta
            ag("2026-09-02T13:00:00Z", "restocking", 0.8),    # follow-up repetindo
            cl("2026-09-02T14:00:00Z"),
            ag("2026-09-02T15:00:00Z", "parcial", 0.3)]       # oferta NOVA
    n = negociar(msgs)
    assert n.qt_rodadas == 2 and n.qt_reforcos == 2


def test_agente_aceita_contraproposta_e_aceite():
    from motor.regras.negociacao import Mensagem, negociar

    def ag(dt, tipo, pc=None):
        return Mensagem("agente", dt, {"B1": {"resp": "sim", "p": 0.95}, "B2": {"resp": tipo}}, pc_oferta=pc)

    def cl(dt, a3, a2="nao"):
        return Mensagem("cliente", dt, {"A2": {"resp": a2, "p": 0.9 if a2 == "sim" else 0.1}, "A3": {"resp": a3}})

    msgs = [cl("2026-09-01T10:00:00Z", "pediu_reembolso", "sim"),
            ag("2026-09-01T11:00:00Z", "parcial", 0.2),
            cl("2026-09-01T12:00:00Z", "contra_proposta"),   # "não aceito, mas topo testar por mais tempo"
            ag("2026-09-01T13:00:00Z", "prazo")]             # agente concede o prazo
    n = negociar(msgs)
    assert n.oferta_aceita is not None and n.oferta_aceita.tipo == "prazo"
    assert n.oferta_aceita.cd_origem_aceite == "agente_aceitou_contra"


def test_ofertas_em_dolar_sem_pedido_contam_como_rodadas():
    """Caso 745354 (Gabriel, 02/10): 10% → US$ 60 → US$ 80 → US$ 95 → US$ 125 sem pedido no lake (sem %).
    Antes, todas as ofertas em dólar viravam "a mesma" (% desconhecido = % desconhecido)."""
    def usd(minuto, v):
        return Mensagem("agente", _dt(minuto), {"B1": {"resp": "sim", "faixa": "alta"}, "B2": {"resp": "parcial"}},
                        id_agente=7, vl_oferta=(v, "usd"))
    msgs = [cli(0, A2="sim"), oferta(1, pc=0.10), cli(2, A3="recusou_firme"),
            usd(3, 60.0), usd(3, 60.0), cli(4, A3="recusou_firme"),
            usd(5, 80.0), cli(6, A3="recusou_firme"),
            usd(7, 95.0), cli(8, A3="recusou_firme"), usd(9, 95.0), cli(10, A3="contra_proposta"),
            usd(11, 125.0), cli(12, A3="aceitou")]
    n = negociar(msgs)
    assert [o.vl for o in n.trajetoria] == [None, 60.0, 80.0, 95.0, 125.0]
    assert n.qt_rodadas == 5 and n.qt_reforcos == 2 and n.fl_escalonou
    assert n.oferta_aceita.vl == 125.0


def test_mesmo_valor_em_dolar_repetido_e_reforco():
    msgs = [cli(0, A2="sim"),
            Mensagem("agente", _dt(1), {"B1": {"resp": "sim"}, "B2": {"resp": "parcial"}}, vl_oferta=(60.0, "usd")),
            cli(2, A3="recusou_firme"),
            Mensagem("agente", _dt(3), {"B1": {"resp": "sim"}, "B2": {"resp": "parcial"}}, vl_oferta=(60.0, "usd"))]
    n = negociar(msgs)
    assert n.qt_rodadas == 1 and n.qt_reforcos == 1


def test_caso_003_oferta_subindo_no_silencio_sao_duas_rodadas():
    """Caso 743247 (C10, 01/10): 10% (US$ 20,70), depois US$ 31,05 duas vezes, sem resposta da cliente no meio."""
    def usd(minuto, v):
        return Mensagem("agente", _dt(minuto), {"B1": {"resp": "sim", "faixa": "alta"}, "B2": {"resp": "parcial"}},
                        id_agente=7, vl_oferta=(v, "usd"))
    msgs = [cli(0, A2="sim"), usd(10, 20.70), usd(20, 31.05), usd(30, 31.05)]
    n = negociar(msgs)
    assert [o.vl for o in n.trajetoria] == [20.70, 31.05] and n.qt_rodadas == 2 and n.qt_reforcos == 1
