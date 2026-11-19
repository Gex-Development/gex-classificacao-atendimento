from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError
from sqlalchemy import create_engine, text

from motor.catalogo import CatalogoInvalido, Pergunta, carregar, publicar, validar

FIX = Path(__file__).resolve().parent.parent / "fixtures" / "catalogo"


def _p(**kw):
    base = {
        "codigo": "X1",
        "bloco": "A_cliente",
        "tipo": "choice",
        "instrucao": "Which?",
        "criterios": {"a": "A", "outro": "Other"},
        "cortes": {"alto": 0.85, "baixo": 0.65},
        "meta_acuracia": 0.95,
    }
    base.update(kw)
    return base


def test_fixture_v1_valida():
    cat = validar("v1", FIX)
    assert [p.codigo for p in cat.perguntas] == ["B1", "B2", "C4"]
    assert {k: v.valor for k, v in cat.parametros.items()} == {"janela_garantia_dias": 60, "sumido_horas": 24}
    c4 = next(p for p in cat.perguntas if p.codigo == "C4")
    assert [o.cd_opcao for o in c4.opcoes()] == ["1", "2", "3"]


def test_noul_aceita_true_false_sem_aspas():
    cat = validar("v2", FIX)
    b3 = next(p for p in cat.perguntas if p.codigo == "B3")
    assert {o.cd_opcao for o in b3.opcoes()} == {"true", "false"}


def test_choice_exige_outro_ou_indefinido():
    with pytest.raises(ValidationError, match="outro"):
        Pergunta.model_validate(_p(criterios={"a": "A", "b": "B"}))
    Pergunta.model_validate(_p(criterios={"a": "A", "indefinido": "?"}))


def test_choice_max_255():
    ops = {f"o{i}": "x" for i in range(255)} | {"outro": "x"}
    with pytest.raises(ValidationError, match="255"):
        Pergunta.model_validate(_p(criterios=ops))


@pytest.mark.parametrize("n,ok", [(1, False), (2, True), (10, True), (11, False)])
def test_score_2_a_10_niveis(n, ok):
    d = _p(tipo="score", criterios=[f"n{i}" for i in range(n)])
    if ok:
        Pergunta.model_validate(d)
    else:
        with pytest.raises(ValidationError, match="níveis"):
            Pergunta.model_validate(d)


def test_noul_criterios_true_false():
    with pytest.raises(ValidationError, match="true"):
        Pergunta.model_validate(_p(tipo="noul", criterios={"true": "s", "talvez": "t"}))


@pytest.mark.parametrize("alto,baixo", [(0.65, 0.85), (1.0, 0.5), (0.8, 0.0), (0.7, 0.7)])
def test_cortes_invalidos(alto, baixo):
    with pytest.raises(ValidationError, match="cortes"):
        Pergunta.model_validate(_p(cortes={"alto": alto, "baixo": baixo}))


def test_exemplo_com_esperado_fora_das_opcoes():
    with pytest.raises(ValidationError, match="esperado"):
        Pergunta.model_validate(_p(exemplos_fronteira=[{"texto": "t", "esperado": "zzz"}]))


def test_codigo_repetido_e_erros_acumulados(tmp_path):
    pasta = tmp_path / "v9"
    pasta.mkdir()
    (pasta / "bloco_a_cliente.yaml").write_text(
        yaml.safe_dump([_p(), _p(), _p(codigo="X2", criterios={"a": "A"})])
    )
    _, erros = carregar("v9", tmp_path)
    assert any("repetido" in e for e in erros)
    assert any("X2" in e and "outro" in e for e in erros)
    with pytest.raises(CatalogoInvalido):
        validar("v9", tmp_path)


def test_parametro_nao_numerico(tmp_path):
    pasta = tmp_path / "v9"
    pasta.mkdir()
    (pasta / "bloco_a_cliente.yaml").write_text(yaml.safe_dump([_p()]))
    (pasta / "parametros.yaml").write_text("restocking_pc: {valor: 0.8, unidade: pc}\nruim: abc\n")
    cat, erros = carregar("v9", tmp_path)
    assert cat.parametros["restocking_pc"].unidade == "pc"
    assert len(erros) == 1 and "ruim" in erros[0]


def test_versao_inexistente(tmp_path):
    with pytest.raises(CatalogoInvalido):
        validar("v404", tmp_path)


# ------------------------------------------------ publicar (SQLite em memória, sem banco real)

DDL = [
    """CREATE TABLE cat_pergunta (cd_pergunta TEXT, cd_versao TEXT, cd_bloco TEXT, cd_tipo TEXT,
       ds_instrucao TEXT, vl_corte_alto REAL, vl_corte_baixo REAL, cd_status TEXT, vl_meta_acuracia REAL,
       dt_publicacao TIMESTAMP, PRIMARY KEY (cd_pergunta, cd_versao))""",
    """CREATE TABLE cat_opcao (cd_pergunta TEXT, cd_versao TEXT, cd_opcao TEXT, ds_criterio TEXT,
       ds_exemplos_fronteira TEXT, cd_pai TEXT, PRIMARY KEY (cd_pergunta, cd_versao, cd_opcao))""",
    """CREATE TABLE cat_parametro (cd_parametro TEXT PRIMARY KEY, vl_parametro REAL NOT NULL,
       ds_unidade TEXT, ds_descricao TEXT, dt_atualizacao_utc TIMESTAMP)""",
]


@pytest.fixture
def conn():
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        for d in DDL:
            c.execute(text(d))
        yield c


def test_publicar_idempotente_e_diff(conn):
    d1 = publicar(conn, "v1", FIX)
    assert d1.anterior is None and sorted(d1.novas) == ["B1", "B2", "C4"]
    publicar(conn, "v1", FIX)  # de novo: não duplica
    assert conn.execute(text("select count(*) from cat_pergunta")).scalar() == 3
    assert conn.execute(text("select count(*) from cat_opcao")).scalar() == 2 + 3 + 3
    assert conn.execute(text("select count(*) from cat_parametro")).scalar() == 2

    # B1 certificada na v1; na v2 o critério muda -> volta a em_certificacao. C4 igual -> herda.
    conn.execute(text("update cat_pergunta set cd_status='certificada' where cd_pergunta in ('B1','C4')"))
    d2 = publicar(conn, "v2", FIX)
    assert d2.anterior == "v1"
    assert d2.novas == ["B3"] and d2.alteradas == ["B1"] and d2.iguais == ["C4"] and d2.removidas == ["B2"]
    st = dict(
        conn.execute(text("select cd_pergunta, cd_status from cat_pergunta where cd_versao='v2'")).all()
    )
    assert st == {"B1": "em_certificacao", "B3": "em_certificacao", "C4": "certificada"}
    assert "+1 novas" in d2.resumo()


def test_republicar_mesma_versao_com_mudanca_e_recusado(conn, tmp_path):
    publicar(conn, "v1", FIX)
    pasta = tmp_path / "v1"
    pasta.mkdir()
    (pasta / "bloco_x.yaml").write_text(
        yaml.safe_dump([_p(codigo="B2", bloco="B_agente", criterios={"parcial": "mudou", "outro": "x"})])
    )
    with pytest.raises(CatalogoInvalido, match="erro"):
        publicar(conn, "v1", tmp_path)
