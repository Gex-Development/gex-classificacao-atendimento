from motor.identificacao.match import AMBIGUO, MATCH, SEM_CHAVE, resolver_cliente
from motor.identificacao.normaliza import hs_telefone10, id_cliente, telefone_digitos10

# sha256("test@example.com") — valor público de referência, mesmo cálculo da dim_cliente
# (lower(to_hex(sha256(to_utf8(lower(trim(email))))))).
ID_TEST = "973dfe463ec85785f5f95af5ba3906eedb2d931c24e69824a89ea65dba4e813b"
# sha256("5551234567")
HS_5551234567 = "3c95277da5fd0da6a1a44ee3fdf56d20af6c6d242695a40e18e6e90dc3c5872c"


def test_id_cliente_bate_com_o_lake():
    assert id_cliente("test@example.com") == ID_TEST
    assert id_cliente("  Test@Example.COM \n") == ID_TEST
    assert id_cliente("") is None and id_cliente(None) is None and id_cliente("   ") is None


def test_telefone_formatos():
    assert hs_telefone10("+1 (555) 123-4567") == HS_5551234567
    assert hs_telefone10("5551234567") == HS_5551234567
    assert hs_telefone10("15551234567") == HS_5551234567  # com DDI: últimos 10
    assert telefone_digitos10("+55 11 98765-4321") == "1987654321"


def test_telefone_so_zeros_ou_vazio_e_nulo():
    assert hs_telefone10("0000000000") is None
    assert hs_telefone10("+0 (000) 000-0000") is None
    assert hs_telefone10("") is None and hs_telefone10(None) is None and hs_telefone10("abc") is None


def test_telefone_curto_usa_todos_os_digitos():
    assert telefone_digitos10("123-45") == "12345"
    assert hs_telefone10("123-45") == "5994471abb01112afcc18159f6cc74b4f511b99806da59b3caf5a9c173cacfc5"


def _buscar(tabela):
    chamadas = []

    def buscar(tipo, h):
        chamadas.append(tipo)
        return tabela.get((tipo, h), [])

    return buscar, chamadas


def test_match_pelo_email():
    buscar, chamadas = _buscar({("email", ID_TEST): ["c1", "c1"]})
    r = resolver_cliente("TEST@example.com", "+1 555 123 4567", buscar)
    assert (r.cd_status, r.id_cliente, r.cd_chave_match, r.outros) == (MATCH, "c1", "contato_email", ())
    assert chamadas == ["email", "telefone"]  # C1: e-mail e telefone sempre


def test_email_e_telefone_juntos_quando_o_telefone_passa_na_trava():
    """C1 (01/10): e-mail acha c1; o telefone do contato leva também a c2 (até 3 e-mails no telefone)."""
    buscar, _ = _buscar({("email", ID_TEST): ["c1"], ("telefone", HS_5551234567): ["c1", "c2"]})
    r = resolver_cliente("test@example.com", "5551234567", buscar, tel_ok=lambda h: True)
    assert (r.cd_status, r.id_cliente, r.outros) == (MATCH, "c1", (("c2", "contato_telefone"),))
    lixo = resolver_cliente("test@example.com", "5551234567", buscar, tel_ok=lambda h: False)
    assert (lixo.cd_status, lixo.id_cliente, lixo.outros) == (MATCH, "c1", ())


def test_telefone_com_ate_3_emails_e_a_mesma_pessoa():
    buscar, _ = _buscar({("telefone", HS_5551234567): ["c2", "c3"]})
    r = resolver_cliente(None, "5551234567", buscar, tel_ok=lambda h: True)
    assert (r.cd_status, r.id_cliente, r.outros) == (MATCH, "c2", (("c3", "contato_telefone"),))
    assert resolver_cliente(None, "5551234567", buscar).cd_status == AMBIGUO  # acima do limite


def test_match_pelo_telefone_quando_email_nao_acha():
    buscar, _ = _buscar({("telefone", HS_5551234567): ["c2"]})
    r = resolver_cliente("outro@x.com", "+1 (555) 123-4567", buscar)
    assert (r.cd_status, r.id_cliente, r.cd_chave_match) == (MATCH, "c2", "contato_telefone")


def test_chave_com_dois_clientes_e_ambigua_sem_ficha():
    buscar, chamadas = _buscar({("email", ID_TEST): ["c1", "c2"], ("telefone", HS_5551234567): ["c3"]})
    r = resolver_cliente("test@example.com", "5551234567", buscar)
    assert r.cd_status == AMBIGUO and r.id_cliente is None


def test_sem_chave():
    buscar, chamadas = _buscar({})
    r = resolver_cliente(None, "0000000000", buscar)
    assert r.cd_status == SEM_CHAVE and not r.fl_tinha_chave and chamadas == []  # 0000000000 não vira hash
    r = resolver_cliente("a@b.com", None, buscar)
    assert r.cd_status == SEM_CHAVE and r.fl_tinha_chave
