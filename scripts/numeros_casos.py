"""Números de casos reais (com/sem pedido, duplicados residuais) — antes/depois de reprocessos."""

from sqlalchemy import text

from motor.casos import possiveis_duplicados
from motor.persistencia.db import engine

with engine().connect() as c:
    r = c.execute(text("""SELECT COUNT(*) n, SUM(d.cd_origem='pedido') com, SUM(d.cd_origem='conversa_sem_pedido') sem,
        SUM(d.cd_origem='conversa_sem_pedido' AND (e.cd_motivo_sem_pedido IS NULL)) nunca
        FROM dim_caso d JOIN vw_caso_real vr ON vr.id_caso=d.id_caso
        LEFT JOIN fct_caso_extrato e ON e.id_caso=d.id_caso""")).one()
    print(f"casos reais {r.n} | com pedido {r.com} ({r.com / r.n:.1%}) | sem pedido {r.sem} | nunca fichados {r.nunca}")
    print("possíveis duplicados:", possiveis_duplicados(c))
