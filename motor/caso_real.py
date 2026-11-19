"""Caso real no nível do caso (A3 da revisão caso a caso, decisão do Gabriel em 01/10/2026).

O caso é real quando ALGUMA conversa dele é real (sem etiqueta de lixo, `dim_conversa.fl_caso_real`). Antes o motor olhava
só a conversa-âncora (a 1ª do caso): o cliente que escreve para duas caixas tem uma conversa marcada `duplicado`, e se
era a âncora o caso inteiro saía de "casos reais" (1.413 casos no backfill, inclusive o 002 da revisão).

E precisa ter ao menos uma mensagem do cliente (A1, decisão do Gabriel em 02/10): conversa só nossa (confirmação de
endereço, bônus, aviso, resposta a pedido feito por telefone) sem resposta do cliente não é caso real. Se o cliente
responder depois, o caso vira real sozinho.

A mesma regra está na visão `vw_caso_real` (migration 0024), para as consultas e os dashboards.
"""


def caso_real(alias: str = "d") -> str:
    """Condição SQL (para WHERE/AND) de caso real, para o `dim_caso` com o apelido dado."""
    return ("EXISTS (SELECT 1 FROM ponte_caso_conversa pr_ JOIN dim_conversa cr_ ON cr_.id_conversa = pr_.id_conversa "
            f"WHERE pr_.id_caso = {alias}.id_caso AND cr_.fl_caso_real = 1) "
            "AND EXISTS (SELECT 1 FROM ponte_caso_conversa pm_ JOIN dim_mensagem mm_ ON mm_.id_conversa = pm_.id_conversa "
            f"WHERE pm_.id_caso = {alias}.id_caso AND mm_.cd_autor = 'cliente')")
