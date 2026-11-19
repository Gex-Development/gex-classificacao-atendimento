"""CLI do motor (`python -m motor <comando>`). Contrato: specs/001-classificacao-atendimentos/contracts/cli.md"""

import typer

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Motor de classificação de atendimentos GEX")
catalogo_app = typer.Typer(no_args_is_help=True, help="Catálogo de perguntas")
prova_app = typer.Typer(no_args_is_help=True, help="Provas offline (fase 2)")
app.add_typer(catalogo_app, name="catalogo")
app.add_typer(prova_app, name="prova")
gabarito_app = typer.Typer(no_args_is_help=True, help="Gabarito humano (rótulos)")
app.add_typer(gabarito_app, name="gabarito")


@app.command()
def saude() -> None:
    """Confere Chatwoot, MySQL, Athena e OpenRouter sem escrever nada."""
    from motor.saude import rodar

    raise typer.Exit(0 if rodar() else 1)


@app.command()
def ciclo(
    desde: str = typer.Option(None, help="Só no 1º ciclo: início em UTC, AAAA-MM-DDTHH:MM:SSZ (padrão: última hora)"),
) -> None:
    """Ciclo horário: mensagens novas, casos com evento financeiro novo, falhas pendentes."""
    import motor.pipeline  # noqa: F401 — registra as etapas
    from motor.ciclo import rodar

    status = rodar(desde_utc=desde)
    raise typer.Exit({"ok": 0, "parcial": 2}.get(status, 1))


@app.command()
def certificar(pergunta: str = typer.Option(None)) -> None:
    """Acurácia da faixa alta contra o gabarito; atualiza o status das perguntas."""
    raise typer.Exit(_pendente("certificar"))


@app.command()
def reprocessar(
    pergunta: str = typer.Option(None), casos: bool = typer.Option(False), desde: str = typer.Option(...)
) -> None:
    """Reclassifica uma pergunta (blocos A/B) ou refaz regras/Extrato (sem IA) desde uma data (AAAA-MM-DD)."""
    from motor.reprocessar import reprocessar_casos, reprocessar_pergunta

    if pergunta:
        reprocessar_pergunta(pergunta, desde)
    if casos:
        reprocessar_casos(desde)
    if not pergunta and not casos:
        typer.echo("informe --pergunta <cod> e/ou --casos", err=True)
        raise typer.Exit(2)


@app.command()
def backfill(dias: int = typer.Option(30)) -> None:
    """Processa os últimos N dias (só depois de a régua bater)."""
    raise typer.Exit(_pendente("backfill"))


@catalogo_app.command("validar")
def catalogo_validar(versao: str) -> None:
    """Só valida os YAML de catalogo/<versao>/ (offline, sem banco)."""
    from motor.catalogo import CatalogoInvalido, relatorio, validar

    try:
        cat = validar(versao)
    except CatalogoInvalido as e:
        for erro in e.erros:
            typer.echo(f"ERRO {erro}", err=True)
        typer.echo(f"{len(e.erros)} erro(s); catálogo {versao} inválido.", err=True)
        raise typer.Exit(1) from None
    typer.echo(relatorio(cat))
    typer.echo("OK")


@catalogo_app.command("publicar")
def catalogo_publicar(versao: str) -> None:
    """Valida e carrega catalogo/<versao>/ em cat_pergunta/cat_opcao/cat_parametro; imprime o diff."""
    from motor.catalogo import CatalogoInvalido, publicar
    from motor.persistencia.db import engine

    try:
        with engine().begin() as conn:
            diff = publicar(conn, versao)
    except CatalogoInvalido as e:
        for erro in e.erros:
            typer.echo(f"ERRO {erro}", err=True)
        raise typer.Exit(1) from None
    typer.echo(diff.resumo())


@prova_app.command("por-mensagem")
def prova_por_mensagem() -> None:
    raise typer.Exit(_pendente("prova por-mensagem"))


@prova_app.command("extracao")
def prova_extracao(
    modelos: str = typer.Option("google/gemini-2.5-flash,openai/gpt-4.1-mini,anthropic/claude-haiku-4.5"),
) -> None:
    """Bake-off do LLM de extração (identificadores + valor da oferta), via OpenRouter com ZDR."""
    from motor.prova.extracao_bakeoff import rodar

    rodar([m.strip() for m in modelos.split(",") if m.strip()])


@prova_app.command("pergunta")
def prova_pergunta(
    casos_por_estrato: int = typer.Option(150, help="casos com sinal de A7/A13 e casos sem sinal (cada)"),
    semente: int = typer.Option(2026),
) -> None:
    """A7 antiga × A7 nova × A13 na mesma chamada do Jev (002, FR-016). Saída: legado/prova/a7_v31.json."""
    import json

    from motor.prova.pergunta import rodar

    typer.echo(json.dumps(rodar(casos_por_estrato, semente), ensure_ascii=False, indent=1))


@app.command("reprocessa-002")
def reprocessa_002(
    etapa: int = typer.Option(None, help="3 = ofertas, 4 = fechamento + Extrato, 5 = Extrato sem IA (padrão: 3 a 5); "
                                         "6 = Ficha com falha pendente; 7 = remontar Extrato (sem IA); 8 = por que "
                                         "perdeu (C5); 9 = reidentificar sem pedido; 10 = satisfação (C13)"),
    limite: int = typer.Option(None, help="só K casos na etapa 4, para medir o custo antes (SC-010)"),
) -> None:
    """Reprocessamento da spec 002 no backfill LOCAL, sem reler mensagens; retomável (002/US8)."""
    from motor.reprocesso_002 import rodar

    rodar(etapa, limite)


@app.command()
def custo(dia: str = typer.Option(..., help="AAAA-MM-DD (UTC): ciclos que rodaram neste dia")) -> None:
    """Custo por etapa e por mil casos de um dia (ctl_ciclo_etapa, 002/FR-025)."""
    from sqlalchemy import text

    from motor.persistencia.db import engine

    with engine().connect() as c:
        etapas = c.execute(text(
            "SELECT e.cd_etapa, SUM(e.qt_itens), SUM(e.qt_chamadas_ia), SUM(e.qt_reaproveitados), SUM(e.vl_custo_usd), "
            "SUM(e.qt_segundos) FROM ctl_ciclo_etapa e JOIN ctl_ciclo c ON c.id_ciclo = e.id_ciclo "
            "WHERE c.dt_ini_utc >= :d AND c.dt_ini_utc < :d + INTERVAL 1 DAY GROUP BY 1 ORDER BY 5 DESC"), {"d": dia}).fetchall()
        casos = c.execute(text("SELECT COUNT(*) FROM dim_caso WHERE dt_abertura_utc >= :d AND dt_abertura_utc < :d + INTERVAL 1 DAY"),
                          {"d": dia}).scalar()
    total = sum(float(r[4] or 0) for r in etapas)
    typer.echo(f"{dia}: US$ {total:.4f} · {casos} casos abertos · US$ {total / max(casos, 1) * 1000:.2f} por mil casos")
    for nome, itens, chamadas, reap, v, seg in etapas:
        typer.echo(f"  {nome:<13} US$ {float(v or 0):8.4f} · {int(itens or 0):>6} itens · {int(chamadas or 0):>6} chamadas"
                   f" · {int(reap or 0):>6} reaproveitados · {float(seg or 0):7.0f} s")


@gabarito_app.command("importar-rotulador")
def gabarito_importar(
    origem: str = typer.Option("legado/prova/rotulos_motivo", help="pasta com os JSON exportados do artifact"),
    com_ia: bool = typer.Option(True, help="importa também os rótulos da IA (marcados ia:, não calibram)"),
) -> None:
    """Rótulos do Rotulador de Motivo → fct_gabarito (002/US6). A exportação do artifact é feita pelo ArtifactData."""
    from pathlib import Path

    from motor.config import RAIZ
    from motor.gabarito import importar
    from motor.persistencia.db import engine

    with engine().begin() as conn:
        r = importar(conn, RAIZ / Path(origem), com_ia)
    typer.echo(f"humanos: {r['humanos']} · ia: {r['ia']}")
    for a in r["avisos"]:
        typer.echo(f"aviso: {a}")


@app.command()
def calibrar(
    pergunta: str = typer.Option(..., help="código da pergunta (ex.: C1, C2_saude, A2)"),
    meta: float = typer.Option(None, help="acerto mínimo na faixa alta (padrão: meta_acuracia do catálogo)"),
    aplicar: bool = typer.Option(False, help="grava o corte no catálogo e republica (só com amostra suficiente)"),
) -> None:
    """Acerto por faixa nos rótulos humanos e corte "alta" sugerido (002/US6, FR-026)."""
    from motor.calibracao import aplicar_corte, pares_do_banco, sugerir
    from motor.catalogo import carregar
    from motor.persistencia.db import engine
    from motor.sensor.etapa import VERSAO_CATALOGO

    cat, _ = carregar(VERSAO_CATALOGO)
    q = next((p for p in cat.perguntas if p.codigo == pergunta), None)
    if q is None:
        typer.echo(f"pergunta {pergunta} não existe no catálogo {VERSAO_CATALOGO}", err=True)
        raise typer.Exit(2)
    with engine().connect() as conn:
        s = sugerir(pares_do_banco(conn, pergunta), meta or q.meta_acuracia)
    typer.echo(f"{pergunta}: {s.qt_rotulos} rótulos humanos · {s.qt_zona} entre 0,65 e 0,85 · {s.motivo}")
    for faixa, v in s.por_faixa.items():
        typer.echo(f"  {faixa:>10}: n={v['n']:<4} acerto={v['acerto']}")
    if s.corte is not None:
        typer.echo(f"corte sugerido: {s.corte:.2f} (acerto {s.acuracia_no_corte:.1%}; hoje {q.cortes.alto:.2f})")
        if aplicar:
            aplicar_corte(VERSAO_CATALOGO, pergunta, s)
            typer.echo("aplicado e republicado.")


def _pendente(nome: str) -> int:
    typer.echo(f"'{nome}' ainda não implementado (ver tasks.md).", err=True)
    return 2


if __name__ == "__main__":
    app()
