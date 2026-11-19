from motor.casos import planejar_fusoes


def test_maria_mesmo_grupo_vira_um_caso_e_outro_grupo_fica_separado():
    # conv 101/102/103 (e-mail + SMS) no grupo 1234 = caso 1; conv 104 no grupo 5678 = caso 2
    v = [(101, "maria", "buygoods", "1234"), (102, "maria", "buygoods", "1234"), (103, "maria", "buygoods", "1234"),
         (104, "maria", "buygoods", "5678")]
    assert planejar_fusoes(v) == {102: 101, 103: 101}


def test_sem_pedido_cada_conversa_e_um_caso():
    assert planejar_fusoes([(201, None, "", ""), (202, None, "", "")]) == {}


def test_fusao_transitiva_mantem_o_mais_antigo():
    v = [(10, "c", "bg", "g1"), (20, "c", "bg", "g1"), (20, "c", "bg", "g2"), (30, "c", "bg", "g2")]
    assert planejar_fusoes(v) == {20: 10, 30: 10}
