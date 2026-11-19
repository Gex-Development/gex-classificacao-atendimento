"""Etapa da Ficha (T053/T059): orquestração com fakes — sem Athena, sem Jev, SQLite em memória."""

import json
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text

from motor.fontes.chatwoot import MensagemCW
from motor.identificacao import etapa as E
from motor.identificacao.normaliza import hs_telefone10, id_cliente

EMAIL = "cliente@exemplo.com"
H_EMAIL = id_cliente(EMAIL)
H_TEL = hs_telefone10("+1 (555) 123-4567")
HOJE = date(2026, 10, 5)


def msg(i, conv, autor, dt, texto="", agente=None):
    return MensagemCW(i, conv, autor, agente, dt, texto)


def grupo(
    gp,
    cliente=H_EMAIL,
    dt="2026-09-25 10:00:00",
    produto="Memocept",
    eventos=None,
    vl=100.0,
    tel=None,
    citavel=None,
    gw="buygoods",
):
    return {
        "cd_gateway": gw,
        "id_grupo_pedido": gp,
        "id_cliente": cliente,
        "hs_telefone10": tel,
        "ids_pedido_citavel": json.dumps(citavel or [gp]),
        "id_produto_casa": produto.lower(),
        "nm_produto_casa": produto,
        "dt_compra_utc": datetime.fromisoformat(dt),
        "qt_itens": 1,
        "vl_em_jogo_usd": vl,
        "vl_estornado_usd": sum(e["vl_usd"] for e in eventos or []),
        "pc_estornado": 0.0,
        "vl_retido_usd": vl,
        "cd_desfecho_financeiro": "sem_estorno",
        "fl_disputa": False,
        "eventos": json.dumps(eventos) if eventos else None,
        "dt_ultimo_evento_utc": None,
    }


def ev(tipo, dt, vl, pedido):
    return {
        "cd_tipo_evento": tipo,
        "dt_evento_utc": dt,
        "vl_usd": vl,
        "pc_estornado_evento": 1.0,
        "pc_estornado_acumulado": 1.0,
        "id_evento": "9e94100208cf440eee5199ae4af8fec6",
        "id_pedido": pedido,
    }


def ctx_de(convs):
    """convs: {id_conv: (contato_dict, [msgs])}"""
    ctx = SimpleNamespace(
        caso_por_conversa={}, historico={}, conversas={}, contatos={}, qt_falhas=0, vl_custo_usd=0.0
    )
    for conv, (contato, msgs) in convs.items():
        ctx.caso_por_conversa[conv] = conv
        ctx.historico[conv] = msgs
        ctx.conversas[conv] = {"contact_id": conv * 10, "cd_canal": "email", "nm_caixa": "Memocept"}
        ctx.contatos[conv * 10] = contato
    return ctx


@pytest.fixture
def fakes(monkeypatch):
    f = SimpleNamespace(
        lake=[], notas=[], chamadas_lake=[], chamadas_notas=[], probs={}, perguntas=[], extracao={}, falhas=[]
    )

    def buscar_pedidos(ids, tels, cods, dt_ini, dt_fim):
        f.chamadas_lake.append((ids, tels, cods, dt_ini, dt_fim))
        sel = [
            r
            for r in f.lake
            if r["id_cliente"] in ids
            or (r["hs_telefone10"] and r["hs_telefone10"] in tels)
            or set(json.loads(r["ids_pedido_citavel"])) & set(cods)
        ]
        return E.IndiceLake(sel)

    def buscar_notas(pedidos, ym_ini, ym_fim):
        f.chamadas_notas.append((pedidos, ym_ini, ym_fim))
        return [n for n in f.notas if n["id_pedido_base"] in {p.split("-")[0] for p in pedidos}]

    def perguntar(caso, g):
        f.perguntas.append(g.id_grupo_pedido)
        return f.probs.get(g.id_grupo_pedido, 0.0), 0.001

    monkeypatch.setattr(E, "buscar_pedidos", buscar_pedidos)
    monkeypatch.setattr(E, "buscar_notas", buscar_notas)
    monkeypatch.setattr(E, "perguntar_vinculo", perguntar)
    monkeypatch.setattr(
        E,
        "agentes_do_banco",
        lambda conn: (
            {"agente exemplo": "agente.exemplo@institutoexperience.com.br"},
            {"agente.exemplo@institutoexperience.com.br": (77, "Agente Exemplo")},
        ),
    )
    monkeypatch.setattr(E, "extrair_candidatos", lambda ctx, caso: f.extracao.get(caso.id_caso, []))
    from motor.persistencia import ciclo as ctl

    monkeypatch.setattr(
        ctl, "registrar_falha", lambda conn, alvo, id_, etapa, erro: f.falhas.append((id_, etapa))
    )
    return f


def rodar(ctx):
    casos = E.casos_do_ciclo(ctx, nao_humanos={2})
    return {r.id_caso: r for r in E.processar(ctx, casos, eng=None, hoje=HOJE)}


# ---------------------------------------------------------------- match e janela


def test_uma_chamada_ao_lake_por_ciclo_e_janela_de_180_dias(fakes):
    fakes.lake = [grupo("A1")]
    ctx = ctx_de(
        {
            1: ({"email": EMAIL, "telefone": None}, [msg(1, 1, "cliente", "2026-10-01T12:00:00Z")]),
            2: (
                {"email": "outro@x.com", "telefone": "5551234567"},
                [msg(2, 2, "cliente", "2026-09-30T08:00:00Z")],
            ),
        }
    )
    res = rodar(ctx)
    assert len(fakes.chamadas_lake) == 1
    ids, tels, cods, dt_ini, dt_fim = fakes.chamadas_lake[0]
    assert set(ids) == {H_EMAIL, id_cliente("outro@x.com")} and tels == [hs_telefone10("5551234567")]
    assert cods == [] and dt_ini == date(2025, 1, 1) and dt_fim == HOJE  # histórico todo; 180 dias por caso (01/10)
    assert (
        res[1].cd_chave_match == "contato_email" and res[1].linhas[0]["cd_regra_janela"] == "unico_do_cliente"
    )
    assert res[2].cd_motivo_sem_pedido == "sem_chave" and not res[2].linhas


def test_telefone_com_dois_clientes_e_ambiguo_sem_ficha(fakes):
    fakes.lake = [grupo("A1", cliente="c1", tel=H_TEL), grupo("B1", cliente="c2", tel=H_TEL)]
    ctx = ctx_de(
        {
            1: (
                {"email": None, "telefone": "+1 (555) 123-4567"},
                [msg(1, 1, "cliente", "2026-10-01T12:00:00Z")],
            )
        }
    )
    r = rodar(ctx)[1]
    assert r.cd_status == "ambiguo" and r.cd_motivo_sem_pedido == "ambiguo" and not r.linhas
    assert fakes.perguntas == []


def test_codigo_do_cliente_escrito_na_conversa_vira_citado(fakes):
    fakes.lake = [
        grupo("A1", citavel=["A1", "A2KZ8KVJ"]),
        grupo("ML9", dt="2026-09-15 00:00:00", produto="Memory Lift"),
    ]
    ctx = ctx_de(
        {1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-10-01T12:00:00Z", "refund order a2kz8kvj pls")])}
    )
    r = rodar(ctx)[1]
    regras = {ln["id_grupo_pedido"]: ln["cd_regra_janela"] for ln in r.linhas}
    assert regras == {"A1": "citado"}
    assert fakes.perguntas == ["ML9"]  # o outro grupo na janela ainda recebe a pergunta (d)


def test_pergunta_de_vinculo_ao_jev_soma_custo(fakes):
    fakes.lake = [grupo("A1"), grupo("ML9", dt="2026-09-15 00:00:00", produto="Memory Lift")]
    fakes.probs = {"ML9": 0.9, "A1": 0.2}
    ctx = ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-10-01T12:00:00Z", "cancel everything")])})
    r = rodar(ctx)[1]
    assert [(ln["id_grupo_pedido"], ln["cd_regra_janela"], ln["vl_prob_vinculo"]) for ln in r.linhas] == [
        ("ML9", "na_janela_confirmado", 0.9)
    ]
    assert ctx.vl_custo_usd == pytest.approx(0.002)


def test_sem_grupo_na_janela(fakes):
    fakes.lake = [grupo("A1", dt="2026-10-02 00:00:00")]  # comprado depois da 1ª mensagem, único
    ctx = ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-10-01T12:00:00Z")])})
    r = rodar(ctx)[1]
    assert r.cd_motivo_sem_pedido == "sem_grupo_na_janela" and not r.linhas


def test_sem_match_pelo_contato_usa_extracao_na_ordem(fakes):
    fakes.lake = [grupo("Z9", cliente="c9")]
    fakes.extracao = {
        1: [{"cd_tipo": "email", "valor": "nao@existe.com"}, {"cd_tipo": "pedido", "valor": "z9-b001"}]
    }
    ctx = ctx_de({1: ({"email": "sem@match.com"}, [msg(1, 1, "cliente", "2026-10-01T12:00:00Z")])})
    r = rodar(ctx)[1]
    assert len(fakes.chamadas_lake) == 2 and fakes.chamadas_lake[1][2] == ["Z9"]
    assert r.cd_chave_match == "extracao_pedido" and r.linhas[0]["cd_regra_janela"] == "citado"


def test_caso_sem_mensagem_de_cliente_e_ignorado(fakes):
    ctx = ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "agente", "2026-10-01T12:00:00Z", agente=5)])})
    assert rodar(ctx) == {}
    assert fakes.chamadas_lake == []


# ---------------------------------------------------------------- autor e regras de dinheiro


def nota(pedido, dt, texto, author="System", executor=None):
    return {
        "order_id_global": pedido,
        "id_pedido_base": pedido.split("-")[0],
        "dt_nota_utc": datetime.fromisoformat(dt),
        "ds_texto": texto,
        "ds_author": author,
        "nm_executor": executor,
    }


def test_autor_pela_data_mais_proxima_e_ja_feito_antes(fakes):
    fakes.lake = [grupo("A1", eventos=[ev("refund_total", "2026-09-28 10:00:00.000000", 100.0, "A1")])]
    fakes.notas = [
        nota("A1", "2026-09-28 10:05:00", "canceled by Customer (Self-service lookup)"),
        nota("A1", "2026-06-01 00:00:00", "canceled by Agente Exemplo (x)", "Agente Exemplo", "Agente Exemplo"),
    ]
    ctx = ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-10-01T12:00:00Z")])})
    r = rodar(ctx)[1]
    ln = r.linhas[0]
    assert ln["js_eventos"][0]["cd_autor_estorno"] == "self_service"
    assert ln["fl_ja_feito_antes"] is True and ln["fl_perdido_na_espera"] is False
    assert fakes.chamadas_notas == [(["A1"], "2026-09", "2026-10")]
    assert r.lancamentos[0]["nr_seq"] == 1 and r.lancamentos[0]["cd_evento"] == "estorno"


def test_logicall_na_espera_e_resposta_humana(fakes):
    fakes.lake = [grupo("A1", eventos=[ev("refund_total", "2026-10-01 13:00:00", 100.0, "A1-B001")])]
    fakes.notas = [nota("A1", "2026-10-01 13:01:00", "x refunded by Martin (y)", "Martin", "Martin")]
    ctx = ctx_de(
        {
            1: (
                {"email": EMAIL},
                [
                    msg(1, 1, "cliente", "2026-10-01T12:00:00Z"),
                    msg(
                        2, 1, "agente", "2026-10-01T12:01:00Z", agente=2
                    ),  # bot: não conta como nossa resposta
                    msg(3, 1, "agente", "2026-10-01T15:00:00Z", agente=9),
                ],
            )
        }
    )
    caso = E.casos_do_ciclo(ctx, nao_humanos={2})[0]
    assert caso.dt_resposta == datetime(2026, 10, 1, 15, 0)
    ln = rodar(ctx)[1].linhas[0]
    assert ln["js_eventos"][0]["cd_autor_estorno"] == "logicall"  # casou pela base (sem -B001)
    assert ln["cd_outro_canal_gex"] == "migrou_na_espera"


def test_autor_sem_nota_e_outros_gateways():
    e_cb = {"cd_tipo_evento": "chargeback_total", "dt_evento_utc": "2026-10-01 00:00:00", "id_pedido": "X"}
    e_rf = {"cd_tipo_evento": "refund_total", "dt_evento_utc": "2026-10-01 00:00:00", "id_pedido": "X"}
    assert E.autor_do_evento(e_cb, "buygoods", []) == ("disputa", None)
    assert E.autor_do_evento(e_rf, "buygoods", []) == ("sem_informacao", None)
    assert E.autor_do_evento(e_rf, "clickbank", []) == ("sem_informacao", None)


def test_email_do_agente_gex_nao_e_gravado(fakes):
    fakes.lake = [grupo("A1", eventos=[ev("refund_parcial", "2026-10-02 10:00:00", 30.0, "A1")])]
    fakes.notas = [
        nota("A1", "2026-10-02 10:00:00", "canceled by Agente Exemplo (x)", "Agente Exemplo", "Agente Exemplo")
    ]
    ctx = ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-10-01T12:00:00Z")])})
    r = rodar(ctx)[1]
    e0 = r.linhas[0]["js_eventos"][0]
    assert e0["cd_autor_estorno"] == "gex" and e0["ds_autor"] == "Agente Exemplo" and e0["id_agente"] == 77
    assert r.lancamentos[0]["id_agente"] == 77
    dump = json.dumps([r.linhas, r.lancamentos], default=str)
    assert "@" not in dump and "id_evento" not in dump and EMAIL not in dump
    assert set(e0) >= {"dt_evento_utc", "cd_tipo_evento", "pc_estornado_evento", "cd_autor_estorno"}
    assert "T" in e0["dt_evento_utc"]


def test_falha_do_lake_vai_para_ctl_falha(fakes, monkeypatch):
    def quebra(*a, **k):
        raise RuntimeError("athena fora")

    monkeypatch.setattr(E, "buscar_pedidos", quebra)
    ctx = ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-10-01T12:00:00Z")])})
    assert rodar(ctx) == {}
    assert fakes.falhas == [(1, "ficha")] and ctx.qt_falhas == 1


def test_erro_zdr_para_o_ciclo(fakes, monkeypatch):
    from motor.sensor.jev import ErroZDR

    def zdr(caso, g):
        raise ErroZDR("sem provider")

    monkeypatch.setattr(E, "perguntar_vinculo", zdr)
    fakes.lake = [grupo("A1"), grupo("ML9", dt="2026-09-15 00:00:00")]
    ctx = ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-10-01T12:00:00Z")])})
    with pytest.raises(ErroZDR):
        rodar(ctx)


# ---------------------------------------------------------------- gravação (SQLite)


@pytest.fixture
def conn():
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(
            text("""CREATE TABLE fct_ficha_pedido (id_caso INTEGER, cd_gateway TEXT, id_grupo_pedido TEXT,
            cd_chave_match TEXT NOT NULL, cd_regra_janela TEXT NOT NULL, vl_prob_vinculo REAL,
            fl_fora_garantia INT,
            vl_em_jogo_usd REAL, vl_estornado_usd REAL, vl_estornado_iva_usd REAL, vl_estornado_total_usd REAL,
            pc_estornado REAL, vl_retido_usd REAL,
            cd_desfecho_financeiro TEXT, fl_disputa INT, js_eventos TEXT, dt_ultimo_evento_utc TIMESTAMP,
            dt_snapshot_utc TIMESTAMP, fl_ja_feito_antes INT, cd_outro_canal_gex TEXT,
            fl_perdido_na_espera INT,
            cd_status_devolucao TEXT, PRIMARY KEY (id_caso, cd_gateway, id_grupo_pedido))""")
        )
        c.execute(
            text("""CREATE TABLE fct_caso_lancamento (id_caso INTEGER, nr_seq INTEGER,
            dt_lancamento_utc TIMESTAMP, cd_tipo_lancamento TEXT, cd_evento TEXT, ds_detalhe TEXT,
            id_mensagem INTEGER, id_agente INTEGER, cd_faixa TEXT, PRIMARY KEY (id_caso, nr_seq))""")
        )
        c.execute(
            text("""CREATE TABLE dim_caso (id_caso INTEGER PRIMARY KEY, id_cliente TEXT, cd_origem TEXT,
            dt_atualizacao_utc TIMESTAMP)""")
        )
        c.execute(
            text("""CREATE TABLE fct_caso_cliente (id_caso INTEGER, id_cliente TEXT, cd_ligacao TEXT, fl_principal INT,
            dt_registro_utc TIMESTAMP, PRIMARY KEY (id_caso, id_cliente))""")
        )
        c.execute(
            text("""CREATE TABLE fct_caso_extrato (id_caso INTEGER PRIMARY KEY, cd_motivo_sem_pedido TEXT,
            cd_versao_catalogo TEXT NOT NULL, cd_versao_regras TEXT NOT NULL, hs_linha TEXT NOT NULL,
            dt_atualizacao_utc TIMESTAMP, cd_motivo_principal TEXT)""")
        )
        c.execute(
            text(
                "INSERT INTO dim_caso VALUES (1, NULL, 'conversa_sem_pedido', NULL), "
                "(2, NULL, 'conversa_sem_pedido', NULL)"
            )
        )
        yield c


def test_gravar_idempotente_e_reconstroi_evento_banco(fakes, conn):
    fakes.lake = [
        grupo(
            "A1",
            eventos=[
                ev("refund_parcial", "2026-10-02 10:00:00", 30.0, "A1"),
                ev("chargeback_total", "2026-10-03 10:00:00", 70.0, "A1"),
            ],
        )
    ]
    ctx = ctx_de(
        {
            1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-10-01T12:00:00Z")]),
            2: ({"email": "sem@match.com"}, [msg(2, 2, "cliente", "2026-10-01T12:00:00Z")]),
        }
    )
    conn.execute(
        text(
            "INSERT INTO fct_caso_lancamento (id_caso, nr_seq, dt_lancamento_utc, cd_tipo_lancamento, "
            "cd_evento) VALUES (1, 1001, '2026-10-01', 'fala_cliente', 'pediu_reembolso')"
        )
    )
    conn.execute(text("INSERT INTO fct_caso_extrato VALUES (2, NULL, 'v1', 'us1', 'abc', NULL, 'produto')"))
    for _ in range(2):
        E.gravar(conn, list(rodar(ctx).values()))
    q = lambda s: conn.execute(text(s)).fetchall()  # noqa: E731
    assert q("SELECT id_caso, id_grupo_pedido, cd_chave_match, cd_regra_janela FROM fct_ficha_pedido") == [
        (1, "A1", "contato_email", "unico_do_cliente")
    ]
    assert q("SELECT nr_seq, cd_tipo_lancamento, cd_evento FROM fct_caso_lancamento ORDER BY nr_seq") == [
        (1, "evento_banco", "estorno"),
        (2, "evento_banco", "chargeback"),
        (1001, "fala_cliente", "pediu_reembolso"),
    ]
    assert q("SELECT id_caso, id_cliente, cd_origem FROM dim_caso ORDER BY 1") == [
        (1, H_EMAIL, "pedido"),
        (2, None, "conversa_sem_pedido"),
    ]
    # só a coluna do motivo muda; hs_linha e o resto do Extrato ficam
    assert q(
        "SELECT id_caso, cd_motivo_sem_pedido, hs_linha, cd_motivo_principal FROM fct_caso_extrato ORDER BY 1"
    ) == [(1, None, "", None), (2, "sem_chave", "abc", "produto")]

    # o grupo sai da janela (compra "move" para depois da 1ª msg) → a ficha e os evento_banco somem
    fakes.lake = [grupo("A1", dt="2026-10-05 00:00:00")]
    E.gravar(conn, list(rodar(ctx).values()))
    assert q("SELECT count(*) FROM fct_ficha_pedido") == [(0,)]
    assert q("SELECT nr_seq FROM fct_caso_lancamento") == [(1001,)]
    # C15 (01/10): sem pedido ligado, o cliente achado continua no caso (histórico de compras gravado)
    assert q("SELECT cd_origem, id_cliente FROM dim_caso WHERE id_caso = 1") == [
        ("conversa_sem_pedido", H_EMAIL)
    ]
    assert q("SELECT cd_motivo_sem_pedido FROM fct_caso_extrato WHERE id_caso = 1") == [
        ("sem_grupo_na_janela",)
    ]


def test_pc_estornado_satura_na_coluna():
    assert float(E._pc6(1234.5)) == 99.9999 and E._pc6(None) is None


def test_chaves_em_fatias_por_causa_do_limite_do_athena(monkeypatch):
    from motor.fontes import lake

    chamadas = []

    def fake(ids, tels, cods, dt_ini, dt_fim):
        chamadas.append((len(ids), len(tels), len(cods)))
        import pandas as pd

        return pd.DataFrame([grupo(f"G{len(chamadas)}", cliente=ids[0])])

    monkeypatch.setattr(lake, "pedidos_por_chaves", fake)
    ids = [f"{i:064x}" for i in range(600)]
    idx = E.buscar_pedidos(ids, ids[:10], [], date(2026, 1, 1), HOJE)
    assert chamadas == [(250, 10, 0), (250, 0, 0), (100, 0, 0)]
    assert len(idx.grupos) == 3


# --- revisão caso a caso (01/10): C1 (e-mail e telefone juntos) e C3 (código escrito na conversa) -------------------

H_OUTRO = id_cliente("cliente@ail.com")  # o mesmo e-mail com uma letra trocada, na compra (caso 001)


def _caso_001(fakes, texto):
    def tel(r, qt=2):
        return {**r, "fl_telefone_10dig": True, "qt_clientes_telefone": qt}
    # cadastro do e-mail do Chatwoot: só um ClickBank antigo; cadastro do e-mail errado: a compra BuyGoods
    fakes.lake = [tel(grupo("KF3YMVKE", dt="2026-04-06 10:00:00", tel=H_TEL, gw="clickbank")),
                  tel(grupo("AIJZA213", cliente=H_OUTRO, dt="2026-08-13 10:00:00", tel=H_TEL))]
    ctx = ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-09-29T12:00:00Z", texto)])})
    return rodar(ctx)[1]


def test_caso_001_telefone_do_lake_acha_o_outro_cadastro(fakes):
    r = _caso_001(fakes, "please do not charge the restocking fee")
    assert r.id_cliente == H_EMAIL and r.outros == {H_OUTRO: "mesmo_telefone"}
    # 2 grupos: o ClickBank (175 dias) sai pela garantia; o BuyGoods (47 dias) vai para a pergunta de vínculo
    assert fakes.perguntas == ["AIJZA213"]
    assert len(fakes.chamadas_lake) == 2 and fakes.chamadas_lake[1][1] == [H_TEL]  # 2ª chamada: o telefone do lake


def test_caso_001_codigo_escrito_entra_como_citado(fakes):
    fakes.lake = []
    r = _caso_001(fakes, "the RMA # AIJZA213, please do not charge the restocking fee")
    assert [(ln["id_grupo_pedido"], ln["cd_regra_janela"]) for ln in r.linhas] == [("AIJZA213", "citado")]
    assert fakes.perguntas == []


def test_telefone_lixo_nao_junta(fakes):
    fakes.lake = [{**grupo("A1"), "hs_telefone10": H_TEL, "fl_telefone_10dig": True, "qt_clientes_telefone": 4},
                  {**grupo("B1", cliente=H_OUTRO), "hs_telefone10": H_TEL, "fl_telefone_10dig": True,
                   "qt_clientes_telefone": 4}]
    ctx = ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-09-29T12:00:00Z")])})
    r = rodar(ctx)[1]
    assert r.outros == {} and [ln["id_grupo_pedido"] for ln in r.linhas] == ["A1"]


def test_codigo_de_outro_cadastro_sem_ligacao_entra_sozinho(fakes):
    """C3: o código citado traz só aquele grupo do outro cadastro, não os outros pedidos dele."""
    fakes.lake = [grupo("A1", dt="2026-09-20 10:00:00"), grupo("Z9ZZZ999", cliente=H_OUTRO, dt="2026-09-10 10:00:00"),
                  grupo("Y8YYY888", cliente=H_OUTRO, dt="2026-09-15 10:00:00")]
    fakes.probs = {"A1": 0.1}
    ctx = ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-09-29T12:00:00Z", "order Z9ZZZ999")])})
    r = rodar(ctx)[1]
    assert {ln["id_grupo_pedido"]: ln["cd_chave_match"] for ln in r.linhas} == {"Z9ZZZ999": "codigo_no_texto"}
    assert r.outros == {H_OUTRO: "codigo_no_texto"}


def test_sem_match_pelo_contato_codigo_escrito_acha_sem_llm(fakes):
    fakes.lake = [grupo("Q1W2E3R4", cliente=H_OUTRO)]
    fakes.extracao = {1: [{"cd_tipo": "email", "valor": "nao@deve.chamar"}]}
    ctx = ctx_de({1: ({"email": "sem@match.com"}, [msg(1, 1, "cliente", "2026-09-29T12:00:00Z", "pedido Q1W2E3R4")])})
    r = rodar(ctx)[1]
    assert (r.id_cliente, r.cd_chave_match) == (H_OUTRO, "codigo_no_texto")
    assert [ln["cd_regra_janela"] for ln in r.linhas] == ["citado"]


# --- C14/C15/C16 (01/10, caso 005) ---------------------------------------------------------------------------------

def test_codigos_do_campo_do_chatwoot():
    assert E.codigos_do_campo("ANHZ3LUY, ANHZ3LUU, ANHZ3LUQ") == ["ANHZ3LUY", "ANHZ3LUU", "ANHZ3LUQ"]
    assert E.codigos_do_campo("#206596 / A1B2C3D4-B001") == ["206596", "A1B2C3D4"]
    assert E.codigos_do_campo(None) == [] and E.codigos_do_campo("n/a") == []


def test_caso_005_campos_da_conversa_e_na_duvida_todos(fakes):
    """C16: e-mail e nº do pedido do campo da conversa; C14: na dúvida entram todos os da janela."""
    fakes.lake = [grupo("A7FZ3AL4", cliente=H_OUTRO, dt="2026-09-28 10:00:00"),
                  grupo("A3MZ95LR", cliente=H_OUTRO, dt="2026-09-28 11:00:00"),
                  grupo("ANHZ3LUY", cliente=H_OUTRO, dt="2026-08-23 10:00:00")]
    fakes.probs = {"A7FZ3AL4": 0.46, "A3MZ95LR": 0.05}
    ctx = ctx_de({1: ({"email": "sem@match.com"}, [msg(1, 1, "cliente", "2026-09-29T19:51:00Z", "returning 24 bottles")])})
    ctx.conversas[1]["atributos"] = {"order_number": "ANHZ3LUY", "customer_email": "cliente@ail.com"}
    r = rodar(ctx)[1]
    assert (r.id_cliente, r.cd_chave_match) == (H_OUTRO, "campo_conversa")
    # com um citado, "nada entrou" não vale: os de Lipo Flow (vínculo 0,46 e 0,05) ficam fora (leitura conservadora)
    assert {ln["id_grupo_pedido"]: ln["cd_regra_janela"] for ln in r.linhas} == {"ANHZ3LUY": "citado"}
    # sem o nº do pedido no campo, nada entra pelo vínculo → entram todos os da janela (C14)
    ctx.conversas[1]["atributos"] = {"order_number": None, "customer_email": "cliente@ail.com"}
    r = rodar(ctx)[1]
    assert {ln["id_grupo_pedido"]: ln["cd_regra_janela"] for ln in r.linhas} == {
        "A7FZ3AL4": "na_duvida_todos", "A3MZ95LR": "na_duvida_todos", "ANHZ3LUY": "na_duvida_todos"}



def test_resultado_nao_depende_do_lote(fakes):
    """A6 (01/10): o resultado não depende dos outros casos do lote; compra única antiga entra (02/10)."""
    fakes.lake = [grupo("V1AB2CD3", dt="2026-01-08 10:00:00")]
    so = rodar(ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-08-21T12:00:00Z")])}))[1]
    lote = rodar(ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-08-21T12:00:00Z")]),
                         2: ({"email": "x@y.com"}, [msg(2, 2, "cliente", "2026-02-01T12:00:00Z")])}))[1]
    assert [ln["cd_regra_janela"] for ln in so.linhas] == [ln["cd_regra_janela"] for ln in lote.linhas] == ["unico_do_cliente"]
    citado = rodar(ctx_de({1: ({"email": EMAIL}, [msg(1, 1, "cliente", "2026-08-21T12:00:00Z", "order V1AB2CD3")])}))[1]
    assert [ln["cd_regra_janela"] for ln in citado.linhas] == ["citado"]
