from datetime import timedelta

from motor.regras.negociacao import Mensagem, para_utc
from motor.regras.silencio import silencios

T0 = para_utc("2026-09-01T12:00:00Z")


def _dt(minutos):
    return T0 + timedelta(minutes=minutos)


def cli(minuto):
    return Mensagem("cliente", _dt(minuto))


def ag(minuto, na_mesa="pergunta_dado", faixa="alta", id_msg=None):
    return Mensagem("agente", _dt(minuto), {"B3": {"resp": na_mesa, "faixa": faixa}},
                    id_agente=7, id_mensagem=id_msg)


H = 60


def test_sumido_com_oferta_na_mesa():
    s = silencios([cli(0), ag(5, "oferta", id_msg=99)], agora=_dt(5 + 24 * H))
    (e,) = s.episodios
    assert e.cd_estado == "sumido" and e.cd_na_mesa == "oferta" and e.id_mensagem_agente == 99
    assert s.cd_estado_silencio == "sumido" and s.fl_sumido_na_oferta


def test_ainda_ativo_antes_de_24h():
    s = silencios([cli(0), ag(5, "oferta")], agora=_dt(5 + 23 * H))
    assert s.episodios[0].cd_estado == "ativo" and not s.fl_sumido_na_oferta


def test_voltou_em_25h_registra_retorno_e_mantem_24h():
    s = silencios([cli(0), ag(10, "oferta"), cli(10 + 25 * H)], agora=_dt(30 * H))
    (e,) = s.episodios
    assert e.cd_estado == "voltou" and e.qt_horas_retorno == 25
    assert e.dt_retorno_utc == _dt(10 + 25 * H)
    assert e.fl_passou_24h and s.cd_estado_silencio == "voltou" and s.fl_sumido_na_oferta


def test_resposta_rapida_fecha_sem_sumico():
    s = silencios([cli(0), ag(10), cli(40)], agora=_dt(100 * H))
    assert s.episodios[0].cd_estado == "respondido" and not s.episodios[0].fl_passou_24h
    assert s.cd_estado_silencio == "ativo"


def test_cobranca_aos_30_min():
    s = silencios([cli(0), ag(10, "oferta"), ag(40, "pergunta_dado")], agora=_dt(60))
    (e,) = s.episodios
    assert e.qt_cobrancas == 1 and e.qt_min_ate_1a_cobranca == 30
    assert e.cd_na_mesa == "oferta"  # a cobrança não muda o que ficou na mesa
    assert s.qt_cobrancas == 1


def test_mensagens_seguidas_rapidas_sao_o_mesmo_turno():
    s = silencios([cli(0), ag(10, "informacao"), ag(12, "oferta"), ag(41, "pergunta_dado")], agora=_dt(60))
    (e,) = s.episodios
    assert e.qt_cobrancas == 0  # 29 min depois da anterior: não é cobrança, é o mesmo turno
    assert e.cd_na_mesa == "pergunta_dado" and e.dt_inicio_utc == _dt(41)  # vale a última do turno


def test_conversa_resolvida_continua_podendo_ser_sumido():
    s = silencios([cli(0), ag(5, "encerramento")], agora=_dt(5 + 48 * H), sinais_atividade=["resolved"])
    assert s.cd_estado_silencio == "sumido" and s.episodios[0].cd_na_mesa == "encerramento"


def test_b3_indefinido_nao_qualifica():
    s = silencios([cli(0), ag(5, "oferta", faixa="indefinido")], agora=_dt(5 + 24 * H))
    assert s.episodios[0].cd_na_mesa is None and not s.fl_sumido_na_oferta
    s = silencios([cli(0), ag(5, "oferta", faixa="a_confirmar")], agora=_dt(5 + 24 * H))
    assert s.fl_sumido_na_oferta and s.cd_faixa_min == "a_confirmar"


def test_varios_episodios():
    s = silencios([cli(0), ag(5), cli(10), ag(15, "oferta")], agora=_dt(15 + 30 * H))
    assert [e.nr_episodio for e in s.episodios] == [1, 2]
    assert [e.cd_estado for e in s.episodios] == ["respondido", "sumido"]
