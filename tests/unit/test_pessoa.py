"""Pessoa (decisão do Gabriel, 30/09): a mesma pessoa em vários contatos/conversas conta junta na janela."""

from datetime import datetime, timedelta

from sqlalchemy import create_engine, text

from motor.casos import planejar_fusoes
from motor.identificacao import etapa as E
from motor.pessoa import agrupar_pessoas, ligacoes_sem_pedido, pool_da_pessoa

D0 = datetime(2026, 9, 1, 12, 0)


def test_contatos_ligados_por_email_telefone_e_cliente_do_lake_sao_a_mesma_pessoa():
    # 1 e 2 dividem o e-mail; 2 e 3 dividem o telefone; 4 só tem o cliente do lake achado por extração = e-mail de 1
    p = agrupar_pessoas(
        [(1, "e1", None), (2, "e1", "t9"), (3, None, "t9"), (4, None, None), (5, "e5", None)], [(4, "e1")]
    )
    assert p[1] == p[2] == p[3] == p[4] == 1
    assert p[5] == 5


def test_sem_pedido_da_mesma_pessoa_dentro_de_30_dias_vira_um_caso():
    itens = [(10, 1, D0), (20, 1, D0 + timedelta(days=2)), (30, 7, D0)]
    assert planejar_fusoes([], ligacoes_sem_pedido(itens, 30)) == {20: 10}


def test_sem_pedido_fora_dos_30_dias_fica_separado():
    itens = [(10, 1, D0), (20, 1, D0 + timedelta(days=31))]
    assert ligacoes_sem_pedido(itens, 30) == []


def test_janela_conta_da_primeira_conversa_sem_cadeia():
    # 20 dias da 1ª junta; 40 dias da 1ª abre caso novo, mesmo estando a 20 dias da 2ª (decisão 30/09)
    itens = [(10, 1, D0), (20, 1, D0 + timedelta(days=20)), (30, 1, D0 + timedelta(days=40))]
    assert planejar_fusoes([], ligacoes_sem_pedido(itens, 30)) == {20: 10}


def test_caso_novo_vira_ancora_da_proxima_janela():
    itens = [(10, 1, D0), (30, 1, D0 + timedelta(days=40)), (40, 1, D0 + timedelta(days=55))]
    assert planejar_fusoes([], ligacoes_sem_pedido(itens, 30)) == {40: 30}


def _banco():
    eng = create_engine("sqlite://")
    c = eng.connect()
    c.execute(text("CREATE TABLE dim_contato (id_contato INT, id_cliente TEXT, hs_telefone10 TEXT)"))
    c.execute(
        text(
            "CREATE TABLE dim_conversa (id_conversa INT, id_contato INT, dt_criacao_utc TIMESTAMP, "
            "fl_caso_real INT DEFAULT 1)"
        )
    )
    c.execute(text("CREATE TABLE ponte_caso_conversa (id_caso INT, id_conversa INT)"))
    c.execute(
        text(
            "CREATE TABLE dim_caso (id_caso INT, id_cliente TEXT, cd_origem TEXT, cd_status_caso TEXT, "
            "id_conversa_ancora INT, dt_primeira_msg_cliente_utc TIMESTAMP)"
        )
    )
    return c


def test_pool_traz_email_do_outro_contato_e_cliente_do_lake_so_dentro_da_janela():
    c = _banco()
    # pessoa: contato 1 (e-mail e1 + tel t1, conversa 100 com pedido do cliente L1) e contato 2 (só tel t1, SMS)
    c.execute(text("INSERT INTO dim_contato VALUES (1,'e1','t1'),(2,NULL,'t1'),(3,'e3',NULL)"))
    c.execute(
        text("INSERT INTO dim_conversa VALUES (100,1,:a,1),(200,2,:b,1),(300,3,:b,1),(400,1,:v,1)"),
        {"a": D0, "b": D0 + timedelta(days=3), "v": D0 - timedelta(days=90)},
    )
    c.execute(text("INSERT INTO ponte_caso_conversa VALUES (100,100),(200,200),(300,300),(400,400)"))
    c.execute(
        text(
            "INSERT INTO dim_caso VALUES (100,'L1','pedido','em_andamento',100,:a),"
            "(200,NULL,'conversa_sem_pedido','em_andamento',200,:b),"
            "(400,'VELHO','pedido','encerrado',400,:v)"
        ),
        {"a": D0, "b": D0 + timedelta(days=3), "v": D0 - timedelta(days=90)},
    )
    pool = pool_da_pessoa(c, {200: ([2], D0 + timedelta(days=3))}, dias=30)
    ids, tels = pool[200]
    assert ids == {"e1", "L1"} and tels == {"t1"}  # "VELHO" (90 dias antes) fica fora


def test_ficha_usa_a_pessoa_quando_o_contato_nao_da_match(monkeypatch):
    from tests.unit.test_ficha_etapa import H_EMAIL, ctx_de, grupo, msg

    chamadas_extracao = []
    monkeypatch.setattr(
        E,
        "buscar_pedidos",
        lambda ids, tels, cods, a, b: E.IndiceLake([grupo("A1")] if H_EMAIL in ids else []),
    )
    monkeypatch.setattr(E, "buscar_notas", lambda *a: [])
    monkeypatch.setattr(E, "perguntar_vinculo", lambda caso, g: (0.9, 0.0))
    monkeypatch.setattr(E, "agentes_do_banco", lambda conn: ({}, {}))
    monkeypatch.setattr(
        E, "extrair_candidatos", lambda ctx, caso: chamadas_extracao.append(caso.id_caso) or []
    )
    # SMS de um telefone que o lake não conhece; o e-mail da mesma pessoa veio de outra conversa
    ctx = ctx_de(
        {1: ({"email": None, "telefone": "5550001111"}, [msg(1, 1, "cliente", "2026-10-01T12:00:00Z")])}
    )
    ctx.pool_pessoa = {1: ({H_EMAIL}, set())}
    casos = E.casos_do_ciclo(ctx, nao_humanos=set())
    r = {x.id_caso: x for x in E.processar(ctx, casos, eng=None, hoje=datetime(2026, 10, 5).date())}[1]
    assert r.cd_chave_match == "outra_conversa" and r.linhas and chamadas_extracao == []


def test_nova_tentativa_pula_extracao(monkeypatch):
    from tests.unit.test_ficha_etapa import ctx_de, msg

    chamadas = []
    monkeypatch.setattr(E, "buscar_pedidos", lambda *a: E.IndiceLake([]))
    monkeypatch.setattr(E, "buscar_notas", lambda *a: [])
    monkeypatch.setattr(E, "agentes_do_banco", lambda conn: ({}, {}))
    monkeypatch.setattr(E, "extrair_candidatos", lambda ctx, caso: chamadas.append(caso.id_caso) or [])
    ctx = ctx_de(
        {
            1: ({"email": "x@y.com"}, [msg(1, 1, "cliente", "2026-10-01T12:00:00Z")]),
            2: ({"email": "z@y.com"}, [msg(2, 2, "cliente", "2026-10-01T12:00:00Z")]),
        }
    )
    casos = E.casos_do_ciclo(ctx, nao_humanos=set())
    casos[1].sem_extracao = True
    E.processar(ctx, casos, eng=None, hoje=datetime(2026, 10, 5).date())
    assert chamadas == [1]


def test_nova_tentativa_so_sem_pedido_em_andamento_ou_nunca_fichado():
    c = _banco()
    c.execute(text("CREATE TABLE fct_caso_extrato (id_caso INT, cd_motivo_sem_pedido TEXT)"))
    c.execute(text("CREATE TABLE dim_mensagem (id_conversa INT, cd_autor TEXT, dt_envio_utc TIMESTAMP)"))
    for k in (1, 2, 3, 4, 5, 6):
        c.execute(text("INSERT INTO dim_conversa VALUES (:k, :k, NULL, 1)"), {"k": k})
        c.execute(text("INSERT INTO ponte_caso_conversa VALUES (:k, :k)"), {"k": k})
        # caso 6: encerrado e já fichado, com mensagem recente: NÃO volta aqui; quem o acha é a busca contínua
        c.execute(text("INSERT INTO dim_mensagem VALUES (:k, 'cliente', :d)"),
                  {"k": k, "d": "2026-09-28 10:00:00" if k == 6 else "2026-09-01 10:00:00"})
    c.execute(
        text(
            "INSERT INTO dim_caso VALUES "
            "(1,NULL,'conversa_sem_pedido','em_andamento',1,NULL),"  # retenta, sem LLM
            "(2,NULL,'conversa_sem_pedido','encerrado',2,NULL),"  # encerrado e já fichado: não
            "(3,NULL,'conversa_sem_pedido','encerrado',3,NULL),"  # nunca fichado: sim, com LLM
            "(4,'L','pedido','em_andamento',4,NULL),"  # tem pedido: não
            "(5,NULL,'conversa_sem_pedido','em_andamento',5,NULL),"  # tocado no ciclo: não
            "(6,NULL,'conversa_sem_pedido','encerrado',6,NULL)"
        )
    )
    c.execute(
        text("INSERT INTO fct_caso_extrato VALUES (1,'sem_grupo_na_janela'),(2,'sem_chave'),(3,NULL),(5,'x'),(6,'sem_chave')")
    )
    from datetime import datetime

    assert E.casos_para_nova_tentativa(c, excluir={5}, agora=datetime(2026, 10, 1)) == {1: False, 3: True}
