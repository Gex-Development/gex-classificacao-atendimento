"""Amostras de conferência humana da 002 (T059; quickstart §6). Sem texto de conversa: só o link do Chatwoot e o
que o motor gravou, para o Gabriel bater o olho.

- 35 resultados do pedido de reembolso (5 de cada);
- 20 casos com os indicadores principais e a confiança de cada um;
- 20 irritações (entrada e saída);
- 20 ofertas de restocking convertidas (taxa → o que volta ao cliente) e as ofertas reaproveitadas que houver.
Saída: `legado/backfill/amostras_002.json` (consumido pela página de conferência).
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import text

from motor.persistencia.db import engine

SAIDA = Path("legado/backfill/amostras_002.json")
CW = "https://chat.institutoexperience.com/app/accounts/1/conversations/"
REAIS = "JOIN dim_caso d ON d.id_caso = e.id_caso JOIN vw_caso_real va ON va.id_caso = d.id_caso"


def main() -> None:
    with engine().connect() as c:
        q = lambda s, **k: [dict(r) for r in c.execute(text(s), k).mappings()]  # noqa: E731
        resultado = q(f"""SELECT * FROM (SELECT e.id_caso, CONCAT('{CW}', va.nr_display) AS link, e.cd_resultado_reembolso,
              e.cd_desfecho_caso, e.cd_oferta_aceita, e.fl_ja_feito_antes, e.cd_estado_silencio, e.vl_em_jogo_usd, e.vl_retido_usd,
              ROW_NUMBER() OVER (PARTITION BY e.cd_resultado_reembolso ORDER BY RAND(42)) AS n
            FROM fct_caso_extrato e {REAIS} WHERE e.cd_resultado_reembolso IS NOT NULL) x WHERE n <= 5
            ORDER BY cd_resultado_reembolso""")
        casos = [r["id_caso"] for r in q(f"""SELECT e.id_caso FROM fct_caso_extrato e {REAIS}
            WHERE d.dt_primeira_msg_cliente_utc IS NOT NULL ORDER BY RAND(7) LIMIT 20""")]
        indicadores = []
        for caso in casos:
            linhas = q("""SELECT cd_indicador, ds_resposta, vl_confianca, cd_faixa FROM fct_caso_indicador
                WHERE id_caso = :c AND dt_vigencia_fim IS NULL AND cd_indicador IN
                ('motivo','submotivo','pediu_reembolso','ameacou_disputa','falou_saude','acusou_golpe','tentou_reter','tipo_1a_oferta','estagio_final')""",
                       c=caso)
            link = c.execute(text("SELECT CONCAT(:cw, va.nr_display) FROM dim_caso d JOIN dim_conversa va "
                                  "ON va.id_conversa = d.id_conversa_ancora WHERE d.id_caso = :c"), {"cw": CW, "c": caso}).scalar()
            indicadores.append({"id_caso": caso, "link": link, "indicadores": linhas})
        irritacao = q(f"""SELECT e.id_caso, CONCAT('{CW}', va.nr_display) AS link, e.vl_irritacao_entrada, e.vl_irritacao_saida
            FROM fct_caso_extrato e {REAIS} WHERE e.vl_irritacao_entrada IS NOT NULL ORDER BY RAND(11) LIMIT 20""")
        restocking = q(f"""SELECT x.id_alvo AS id_mensagem, CONCAT('{CW}', v.nr_display) AS link, x.js_resultado
            FROM fct_extracao x JOIN dim_mensagem m ON m.id_mensagem = x.id_alvo JOIN dim_conversa v ON v.id_conversa = m.id_conversa
            WHERE x.cd_tipo = 'valor_oferta' AND JSON_EXTRACT(x.js_resultado, '$.fl_convertido_taxa') = TRUE ORDER BY RAND(5) LIMIT 20""")
        reaproveitadas = q(f"""SELECT x.id_alvo AS id_mensagem, CONCAT('{CW}', v.nr_display) AS link, x.js_resultado
            FROM fct_extracao x JOIN dim_mensagem m ON m.id_mensagem = x.id_alvo JOIN dim_conversa v ON v.id_conversa = m.id_conversa
            WHERE x.cd_tipo = 'valor_oferta' AND x.cd_modelo = 'reaproveitado' ORDER BY RAND(3) LIMIT 20""")
    out = {"resultado_reembolso": resultado, "indicadores": indicadores, "irritacao": irritacao,
           "restocking_convertido": restocking, "ofertas_reaproveitadas": reaproveitadas}
    SAIDA.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    print({k: len(v) for k, v in out.items()})


if __name__ == "__main__":
    main()
