"""Casos (US3). T045: caso provisório 1 conversa = 1 caso, com id_caso = id da conversa-âncora.

O reagrupamento funde os provisórios depois, mantendo o id mais antigo:
- por cliente + grupo de pedido (T061);
- sem pedido: pela mesma pessoa, com até `janela_contato_dias` desde a primeira conversa do caso (sem cadeia) (motor/pessoa.py,
  decisão do Gabriel em 30/09/2026 — o cliente que manda vários e-mails é um caso só).
"""

from __future__ import annotations

from sqlalchemy import text

from motor.fontes.espelho import _dt

# Colunas da Ficha copiadas na fusão de casos. Lista explícita: coluna nova (ex.: 0009) entra no fim da tabela.
_COLS_FICHA = ("cd_gateway, id_grupo_pedido, cd_chave_match, cd_regra_janela, vl_prob_vinculo, fl_fora_garantia, "
               "vl_em_jogo_usd, vl_estornado_usd, vl_estornado_iva_usd, vl_estornado_total_usd, pc_estornado, "
               "vl_retido_usd, cd_desfecho_financeiro, fl_disputa, js_eventos, dt_ultimo_evento_utc, dt_snapshot_utc, "
               "fl_ja_feito_antes, cd_outro_canal_gex, fl_perdido_na_espera, cd_status_devolucao")


def primeira_msg_cliente(msgs: list) -> str | None:
    return next((m.dt_utc for m in msgs if m.autor == "cliente"), None)


def cria_caso_por_conversa(conn, historico: dict[int, list]) -> dict[int, int]:
    """Garante um caso para cada conversa; devolve {id_conversa: id_caso}."""
    ids = list(historico)
    if not ids:
        return {}
    existentes = dict(conn.execute(
        text("SELECT id_conversa, id_caso FROM ponte_caso_conversa WHERE id_conversa IN :ids").bindparams(
            __import__("sqlalchemy").bindparam("ids", expanding=True)), {"ids": ids}).fetchall())
    for idc in ids:
        if idc in existentes:
            continue
        msgs = historico[idc]
        dt1 = _dt(primeira_msg_cliente(msgs)) or _dt(msgs[0].dt_utc)
        conn.execute(text(
            "INSERT IGNORE INTO dim_caso (id_caso, cd_origem, id_conversa_ancora, cd_status_caso, "
            "dt_primeira_msg_cliente_utc, dt_abertura_utc, dt_atualizacao_utc) "
            "VALUES (:c, 'conversa_sem_pedido', :c, 'em_andamento', :d, :d, UTC_TIMESTAMP(3))"), {"c": idc, "d": dt1})
        conn.execute(text("INSERT IGNORE INTO ponte_caso_conversa (id_caso, id_conversa, dt_vinculo_utc) "
                          "VALUES (:c, :c, UTC_TIMESTAMP(3))"), {"c": idc})
        existentes[idc] = idc
    return existentes


# ---------------------------------------------------------------- US3 (T061–T063): reagrupamento
def planejar_fusoes(vinculos: list[tuple[int, str, str, str]],
                    ligacoes_extra: list[tuple[int, int]] = ()) -> dict[int, int]:
    """`vinculos`: (id_caso, id_cliente, cd_gateway, id_grupo_pedido) das Fichas.
    `ligacoes_extra`: pares de casos que também viram um só (sem pedido, mesma pessoa na janela).

    Casos que compartilham cliente + grupo de pedido viram UM caso: o de menor id (o mais antigo) fica.
    Fusão é transitiva (caso A e B pelo grupo 1, B e C pelo grupo 2 → A, B e C). Devolve {caso_absorvido: caso_que_fica}.
    """
    pai: dict[int, int] = {}

    def raiz(x: int) -> int:
        while pai.get(x, x) != x:
            pai[x] = pai.get(pai[x], pai[x])
            x = pai[x]
        return x

    def unir(a: int, b: int) -> None:
        ra, rb = raiz(a), raiz(b)
        if ra != rb:
            pai[max(ra, rb)] = min(ra, rb)

    primeiro_do_grupo: dict[tuple[str, str, str], int] = {}
    for caso, cliente, gw, grupo in vinculos:
        pai.setdefault(caso, caso)
        if not cliente:
            continue
        k = (cliente, gw, grupo)
        if k in primeiro_do_grupo:
            unir(primeiro_do_grupo[k], caso)
        else:
            primeiro_do_grupo[k] = caso
    for a, b in ligacoes_extra:
        pai.setdefault(a, a)
        pai.setdefault(b, b)
        unir(a, b)
    return {c: raiz(c) for c in pai if raiz(c) != c}


def reagrupar(conn) -> dict[int, int]:
    """Aplica as fusões no banco. Idempotente: sem novidade, nada muda."""
    from motor.pessoa import ligacoes_sem_pedido_do_banco

    rows = conn.execute(text("""SELECT f.id_caso, d.id_cliente, f.cd_gateway, f.id_grupo_pedido
                                FROM fct_ficha_pedido f JOIN dim_caso d ON d.id_caso = f.id_caso""")).fetchall()
    fusoes = planejar_fusoes([tuple(r) for r in rows], ligacoes_sem_pedido_do_banco(conn))
    for velho, fica in fusoes.items():
        p = {"v": velho, "f": fica}
        conn.execute(text("INSERT IGNORE INTO ponte_caso_conversa (id_caso, id_conversa, dt_vinculo_utc) "
                          "SELECT :f, id_conversa, UTC_TIMESTAMP(3) FROM ponte_caso_conversa WHERE id_caso = :v"), p)
        conn.execute(text(f"INSERT IGNORE INTO fct_ficha_pedido (id_caso, {_COLS_FICHA}) "
                          f"SELECT :f, {_COLS_FICHA} FROM fct_ficha_pedido WHERE id_caso = :v"), p)
        conn.execute(text("UPDATE dim_caso d JOIN (SELECT LEAST(a.dt_primeira_msg_cliente_utc, b.dt_primeira_msg_cliente_utc) dt "
                          "FROM dim_caso a, dim_caso b WHERE a.id_caso = :f AND b.id_caso = :v) x "
                          "SET d.dt_primeira_msg_cliente_utc = x.dt WHERE d.id_caso = :f"), p)
        for t in ("ponte_caso_conversa", "fct_ficha_pedido", "fct_caso_lancamento", "fct_episodio_silencio",
                  "fct_caso_indicador", "fct_caso_extrato", "dim_caso"):  # indicadores (002): o caso que fica recalcula
            conn.execute(text(f"DELETE FROM {t} WHERE id_caso = :v"), p)  # hist_caso_extrato do absorvido fica
        conn.execute(text("INSERT INTO fct_caso_lancamento (id_caso, nr_seq, dt_lancamento_utc, cd_tipo_lancamento, "
                          "cd_evento, ds_detalhe, cd_faixa) VALUES (:f, 999, UTC_TIMESTAMP(3), 'evento_regra', 'fusao_casos', "
                          "JSON_OBJECT('absorvido', :v), 'alta') ON DUPLICATE KEY UPDATE ds_detalhe = VALUES(ds_detalhe)"), p)
    return fusoes


def possiveis_duplicados(conn, dias: int | None = None) -> dict[str, float]:
    """T063 (conferência residual): casos reais SEM pedido cuja mesma pessoa tem OUTRO caso real na janela.

    Depois do agrupamento pela pessoa, o que sobra aqui é conversa sem pedido de alguém que tem caso com pedido
    (o vínculo não ligou) ou caso fora da janela. Denominador = casos reais (limite combinado: 5%).
    """
    from motor.pessoa import carregar_pessoas, janela_contato_dias

    dias = dias if dias is not None else janela_contato_dias(conn)
    pessoas = carregar_pessoas(conn)
    from motor.caso_real import caso_real

    rows = conn.execute(text(f"""
        SELECT d.id_caso, d.cd_origem, MIN(v.id_contato) id_contato, d.dt_primeira_msg_cliente_utc dt
        FROM dim_caso d
        JOIN ponte_caso_conversa p ON p.id_caso = d.id_caso JOIN dim_conversa v ON v.id_conversa = p.id_conversa
        WHERE {caso_real()}
        GROUP BY d.id_caso, d.cd_origem, d.dt_primeira_msg_cliente_utc""")).fetchall()
    por_pessoa: dict[int, list] = {}
    for r in rows:
        por_pessoa.setdefault(pessoas.get(r.id_contato, -r.id_caso), []).append(r)
    suspeitos = 0
    for lst in por_pessoa.values():
        for r in lst:
            if r.cd_origem != "conversa_sem_pedido" or r.dt is None:
                continue
            if any(o.id_caso != r.id_caso and o.dt is not None and abs((o.dt - r.dt).days) <= dias for o in lst):
                suspeitos += 1
    reais = len(rows)
    sem = sum(r.cd_origem == "conversa_sem_pedido" for r in rows)
    return {"casos_reais": reais, "casos_sem_pedido": sem, "possiveis_duplicados": suspeitos,
            "pc": (suspeitos / reais) if reais else 0.0}
