from motor.identificacao.autor import classificar

GEX = {"agente exemplo": "agente.exemplo@institutoexperience.com.br"}


def c(texto, author="System", executor=None):
    return classificar(texto, author, executor, GEX)


def test_cinco_valores():
    assert c("canceled by Customer (Self-service lookup)").cd_autor == "self_service"
    assert c("Memo 6 Bottles refunded by System (Refund commission: Default Settings) (ET)").cd_autor == "disputa"
    assert c("canceled by Customer (System - (MerchantDispute-RDR))").cd_autor == "disputa"
    assert c("canceled by Customer Victoria").cd_autor == "buygoods"
    assert c("Customer opted for partial refund through Save the Sale").cd_autor == "buygoods"
    assert c("canceled by ").cd_autor == "buygoods"


def test_logicall_inclui_martin():
    assert c("x refunded by Martin (Refund commission)", author="Martin", executor="Martin").cd_autor == "logicall"
    assert c("canceled by Logicall (Customer Manager system)", author="Logicall", executor="Logicall").cd_autor == "logicall"


def test_gex_pelo_chatwoot_com_email():
    a = c("canceled by Agente Exemplo (Customer Manager system)", author="Agente Exemplo", executor="Agente Exemplo")
    assert a.cd_autor == "gex" and a.ds_autor == "agente.exemplo@institutoexperience.com.br"


def test_de_para_manual_e_agente_buygoods():
    assert c("canceled by Willlian Santos (Customer Manager system)", executor="Willlian Santos").cd_autor == "gex"
    g = c("canceled by Gabriela Penha (Customer Manager system)", executor="Gabriela Penha")
    assert g.cd_autor == "gex" and g.a_confirmar
    assert c("canceled by Hera Balderas (Customer Manager system)", executor="Hera Balderas").cd_autor == "buygoods"


def test_teste_e_devolucao():
    assert c("canceled by Customer TestOrder").cd_autor == "ignorar"
    d = c("canceled by Customer Product Returned")
    assert d.cd_autor == "buygoods" and d.fl_devolucao
