"""Catálogo de perguntas: `motor catalogo validar|publicar <versao>` (T033).

Contrato: specs/001-classificacao-atendimentos/contracts/catalogo-perguntas.md. Os YAML em
`catalogo/<versao>/` são a fonte da verdade; o banco (`cat_pergunta`, `cat_opcao`, `cat_parametro`)
é só uma cópia versionada (princípio IV).

- `validar` é offline (não abre conexão).
- `publicar` valida, faz upsert idempotente com `cd_versao` e devolve o diff contra a versão anterior.
  Regra 5 do contrato: pergunta nova ou alterada (instrução, critério ou opção) entra
  `em_certificacao`; pergunta igual à da versão anterior herda o status que tinha lá. Republicar a
  mesma versão com instrução/critério/opção diferentes é recusado (tem de virar versão nova); mudar só
  cortes/meta numa republicação é permitido (recalibração).
- `cat_parametro` não tem versão no schema (migração 0004: PK `cd_parametro`): publicar sobrescreve o
  valor vigente de cada parâmetro presente em `parametros.yaml`.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import Connection, text

from motor.config import RAIZ

DIR_CATALOGO = RAIZ / "catalogo"
OPCOES_FALLBACK = ("outro", "indefinido")
MAX_OPCOES_CHOICE = 255
NIVEIS_SCORE = (2, 10)


# ---------------------------------------------------------------- modelos


class Exemplo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    texto: str
    esperado: str
    motivo: str | None = None

    @field_validator("esperado", mode="before")
    @classmethod
    def _bool_para_str(cls, v: Any) -> Any:
        return str(v).lower() if isinstance(v, bool) else str(v) if isinstance(v, int) else v


class Cortes(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alto: float
    baixo: float

    @model_validator(mode="after")
    def _ordem(self) -> "Cortes":
        if not 0.0 < self.baixo < self.alto < 1.0:
            raise ValueError(f"cortes devem ter 0 < baixo < alto < 1 (alto={self.alto}, baixo={self.baixo})")
        return self


@dataclass(frozen=True)
class Opcao:
    cd_opcao: str
    ds_criterio: str
    cd_pai: str | None = None


class Pergunta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    codigo: str = Field(min_length=1, max_length=64)
    bloco: Literal["A_cliente", "B_agente", "C_fechamento"]
    tipo: Literal["choice", "noul", "score"]
    instrucao: str = Field(min_length=1)
    criterios: dict[str, Any] | list[Any]
    exemplos_fronteira: list[Exemplo] = []
    cortes: Cortes
    meta_acuracia: float = Field(gt=0, le=1)
    status: Literal["em_certificacao", "certificada"] = "em_certificacao"
    alimenta: list[str] = []

    @field_validator("criterios", mode="before")
    @classmethod
    def _chaves_str(cls, v: Any) -> Any:
        # YAML: `true:` sem aspas vira bool; normaliza para "true"/"false".
        if isinstance(v, Mapping):
            return {(str(k).lower() if isinstance(k, bool) else str(k)): x for k, x in v.items()}
        return v

    @model_validator(mode="after")
    def _regras(self) -> "Pergunta":
        c = self.criterios
        if self.tipo == "noul":
            if not isinstance(c, dict) or set(c) != {"true", "false"}:
                raise ValueError("noul: criterios devem ter exatamente as chaves 'true' e 'false'")
        elif self.tipo == "choice":
            if not isinstance(c, dict) or not c:
                raise ValueError("choice: criterios devem ser um mapa opção→descrição")
            if len(c) > MAX_OPCOES_CHOICE:
                raise ValueError(f"choice: {len(c)} opções (máximo {MAX_OPCOES_CHOICE})")
            if not any(k in OPCOES_FALLBACK for k in c):
                raise ValueError("choice: falta a opção 'outro' ou 'indefinido'")
            minusc = [k.strip().lower() for k in c]
            if len(set(minusc)) != len(minusc):
                raise ValueError("choice: opções repetidas (ignorando maiúsculas)")
        else:  # score
            if not isinstance(c, list):
                raise ValueError("score: criterios devem ser uma lista ordenada de níveis")
            lo, hi = NIVEIS_SCORE
            if not lo <= len(c) <= hi:
                raise ValueError(f"score: {len(c)} níveis (precisa de {lo} a {hi})")
        opcoes = self.opcoes()
        for o in opcoes:
            if not o.ds_criterio.strip():
                raise ValueError(f"opção '{o.cd_opcao}' sem descrição")
            if len(o.cd_opcao) > 64:
                raise ValueError(f"código de opção longo demais: '{o.cd_opcao[:20]}…'")
        if len({o.cd_opcao for o in opcoes}) != len(opcoes):
            raise ValueError("códigos de opção repetidos")
        validos = {o.cd_opcao for o in opcoes}
        for e in self.exemplos_fronteira:
            if e.esperado not in validos:
                raise ValueError(f"exemplo com esperado '{e.esperado}' fora das opções")
        return self

    def opcoes(self) -> list[Opcao]:
        c = self.criterios
        if isinstance(c, dict):
            return [_opcao(k, v) for k, v in c.items()]
        out = []
        for i, v in enumerate(c, start=1):
            if isinstance(v, Mapping):
                out.append(Opcao(str(v.get("nivel", i)), str(v.get("descricao", "")), None))
            else:
                out.append(Opcao(str(i), str(v), None))
        return out

    def assinatura(self) -> dict[str, Any]:
        """O que, se mudar, exige versão nova (regra 5): tipo, bloco, instrução, critérios e opções."""
        return _assinatura(self.bloco, self.tipo, self.instrucao, self.opcoes())


def _opcao(cd: str, v: Any) -> Opcao:
    if isinstance(v, Mapping):
        pai = v.get("pai")
        return Opcao(cd, str(v.get("descricao", "")), str(pai) if pai is not None else None)
    return Opcao(cd, "" if v is None else str(v), None)


def _assinatura(bloco: str, tipo: str, instrucao: str, opcoes: list[Opcao]) -> dict[str, Any]:
    return {
        "bloco": bloco,
        "tipo": tipo,
        "instrucao": " ".join(instrucao.split()),
        "opcoes": sorted((o.cd_opcao, " ".join(o.ds_criterio.split()), o.cd_pai) for o in opcoes),
    }


class Parametro(BaseModel):
    """`parametros.yaml`: `nome: 60` ou `nome: {valor: 0.8, unidade: pc, descricao: ...}` (valor numérico)."""

    model_config = ConfigDict(extra="forbid")
    valor: float
    unidade: str | None = Field(default=None, max_length=16)
    descricao: str | None = Field(default=None, max_length=255)


@dataclass
class Catalogo:
    versao: str
    perguntas: list[Pergunta]
    parametros: dict[str, Parametro] = field(default_factory=dict)
    manifesto: dict[str, Any] = field(default_factory=dict)


class CatalogoInvalido(Exception):
    def __init__(self, erros: list[str]):
        super().__init__(f"{len(erros)} erro(s) no catálogo")
        self.erros = erros


# ---------------------------------------------------------------- carga / validação


def _ler_yaml(arq: Path) -> Any:
    with arq.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _fmt_erro(e: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(p) for p in x['loc']) or 'pergunta'}: {x['msg']}" for x in e.errors())


def carregar(versao: str, raiz: Path = DIR_CATALOGO) -> tuple[Catalogo, list[str]]:
    """Lê `raiz/<versao>/`. Devolve o catálogo (só com as perguntas válidas) e a lista de erros."""
    pasta = raiz / versao
    erros: list[str] = []
    if not pasta.is_dir():
        return Catalogo(versao, []), [f"pasta do catálogo não existe: {pasta}"]

    perguntas: list[Pergunta] = []
    arquivos = sorted(pasta.glob("bloco_*.yaml"))
    if not arquivos:
        erros.append(f"nenhum bloco_*.yaml em {pasta}")
    vistos: dict[str, str] = {}
    for arq in arquivos:
        try:
            dados = _ler_yaml(arq)
        except yaml.YAMLError as e:
            erros.append(f"{arq.name}: YAML inválido ({e})")
            continue
        if isinstance(dados, Mapping):
            dados = dados.get("perguntas")
        if dados is None:
            continue
        if not isinstance(dados, list):
            erros.append(f"{arq.name}: esperava uma lista de perguntas")
            continue
        for i, item in enumerate(dados):
            cod = item.get("codigo", f"#{i}") if isinstance(item, Mapping) else f"#{i}"
            try:
                p = Pergunta.model_validate(item)
            except ValidationError as e:
                erros.append(f"{arq.name}:{cod}: {_fmt_erro(e)}")
                continue
            if p.codigo in vistos:
                erros.append(f"{arq.name}:{p.codigo}: código repetido (já em {vistos[p.codigo]})")
                continue
            vistos[p.codigo] = arq.name
            perguntas.append(p)

    parametros: dict[str, Parametro] = {}
    arq_par = pasta / "parametros.yaml"
    if arq_par.exists():
        dados = _ler_yaml(arq_par) or {}
        if isinstance(dados, Mapping):
            for k, v in dados.items():
                try:
                    parametros[str(k)] = Parametro.model_validate(
                        v if isinstance(v, Mapping) else {"valor": v}
                    )
                except ValidationError as e:
                    erros.append(f"parametros.yaml:{k}: {_fmt_erro(e)}")
        else:
            erros.append("parametros.yaml: esperava um mapa nome→valor")

    manifesto: dict[str, Any] = {}
    arq_man = pasta / "manifesto.yaml"
    if arq_man.exists():
        manifesto = _ler_yaml(arq_man) or {}
        mv = manifesto.get("versao") if isinstance(manifesto, Mapping) else None
        if mv is not None and str(mv) != versao:
            erros.append(f"manifesto.yaml: versao '{mv}' ≠ pasta '{versao}'")

    return Catalogo(versao, perguntas, parametros, manifesto), erros


def validar(versao: str, raiz: Path = DIR_CATALOGO) -> Catalogo:
    """Valida offline. Levanta `CatalogoInvalido` com todos os erros encontrados."""
    cat, erros = carregar(versao, raiz)
    if erros:
        raise CatalogoInvalido(erros)
    return cat


def relatorio(cat: Catalogo) -> str:
    linhas = [f"catálogo {cat.versao}: {len(cat.perguntas)} perguntas, {len(cat.parametros)} parâmetros"]
    contagem: dict[tuple[str, str], int] = {}
    for p in cat.perguntas:
        contagem[(p.bloco, p.tipo)] = contagem.get((p.bloco, p.tipo), 0) + 1
    for (bloco, tipo), n in sorted(contagem.items()):
        linhas.append(f"  {bloco:<13} {tipo:<7} {n}")
    return "\n".join(linhas)


# ---------------------------------------------------------------- publicação


@dataclass
class Diff:
    versao: str
    anterior: str | None
    novas: list[str] = field(default_factory=list)
    removidas: list[str] = field(default_factory=list)
    alteradas: list[str] = field(default_factory=list)
    iguais: list[str] = field(default_factory=list)

    def resumo(self) -> str:
        base = self.anterior or "(nenhuma)"
        out = [
            f"{self.versao} vs {base}: +{len(self.novas)} novas, -{len(self.removidas)} removidas, "
            f"~{len(self.alteradas)} alteradas, ={len(self.iguais)} iguais"
        ]
        for rot, lst in (("novas", self.novas), ("removidas", self.removidas), ("alteradas", self.alteradas)):
            if lst:
                out.append(f"  {rot}: {', '.join(sorted(lst))}")
        return "\n".join(out)


def _assinaturas_db(conn: Connection, versao: str) -> dict[str, tuple[dict[str, Any], str]]:
    """{cd_pergunta: (assinatura, cd_status)} de uma versão já publicada."""
    perg = conn.execute(
        text(
            "SELECT cd_pergunta, cd_bloco, cd_tipo, ds_instrucao, cd_status "
            "FROM cat_pergunta WHERE cd_versao = :v"
        ),
        {"v": versao},
    ).all()
    opcoes: dict[str, list[Opcao]] = {}
    for cd, op, crit, pai in conn.execute(
        text("SELECT cd_pergunta, cd_opcao, ds_criterio, cd_pai FROM cat_opcao WHERE cd_versao = :v"),
        {"v": versao},
    ):
        opcoes.setdefault(cd, []).append(Opcao(op, crit or "", pai))
    return {r[0]: (_assinatura(r[1], r[2], r[3], opcoes.get(r[0], [])), r[4]) for r in perg}


def _versao_anterior(conn: Connection, versao: str) -> str | None:
    row = conn.execute(
        text(
            "SELECT cd_versao FROM cat_pergunta WHERE cd_versao <> :v "
            "GROUP BY cd_versao ORDER BY MAX(dt_publicacao) DESC, cd_versao DESC LIMIT 1"
        ),
        {"v": versao},
    ).first()
    return row[0] if row else None


def calcular_diff(cat: Catalogo, anterior: str | None, sig_ant: Mapping[str, tuple[dict, str]]) -> Diff:
    d = Diff(cat.versao, anterior)
    atuais = {p.codigo: p for p in cat.perguntas}
    for cod, p in atuais.items():
        if cod not in sig_ant:
            d.novas.append(cod)
        elif sig_ant[cod][0] != p.assinatura():
            d.alteradas.append(cod)
        else:
            d.iguais.append(cod)
    d.removidas = [c for c in sig_ant if c not in atuais]
    return d


def publicar(conn: Connection, versao: str, raiz: Path = DIR_CATALOGO, agora: datetime | None = None) -> Diff:
    """Valida e publica em `cat_pergunta`/`cat_opcao`/`cat_parametro`. Idempotente. Devolve o diff."""
    from motor.persistencia.repositorio import upsert

    cat = validar(versao, raiz)
    agora = (agora or datetime.now(UTC)).astimezone(UTC).replace(tzinfo=None)

    mesma = _assinaturas_db(conn, versao)
    conflito = [p.codigo for p in cat.perguntas if p.codigo in mesma and mesma[p.codigo][0] != p.assinatura()]
    if conflito:
        raise CatalogoInvalido(
            [
                f"{versao} já publicada com instrução/critério/opção diferente em: "
                f"{', '.join(sorted(conflito))} "
                "— crie uma versão nova (regra 5)"
            ]
        )

    anterior = _versao_anterior(conn, versao)
    sig_ant = _assinaturas_db(conn, anterior) if anterior else {}
    diff = calcular_diff(cat, anterior, sig_ant)

    dt_pub = {
        r[0]: r[1]
        for r in conn.execute(
            text("SELECT cd_pergunta, dt_publicacao FROM cat_pergunta WHERE cd_versao = :v"), {"v": versao}
        )
    }
    linhas_p, linhas_o = [], []
    for p in cat.perguntas:
        if p.codigo in mesma:  # republicação: preserva o status que o `certificar` deu
            status = mesma[p.codigo][1]
        elif p.codigo in diff.iguais:
            status = sig_ant[p.codigo][1]
        else:
            status = "em_certificacao"
        linhas_p.append(
            {
                "cd_pergunta": p.codigo,
                "cd_versao": versao,
                "cd_bloco": p.bloco,
                "cd_tipo": p.tipo,
                "ds_instrucao": p.instrucao.strip(),
                "vl_corte_alto": p.cortes.alto,
                "vl_corte_baixo": p.cortes.baixo,
                "cd_status": status,
                "vl_meta_acuracia": p.meta_acuracia,
                "dt_publicacao": dt_pub.get(p.codigo, agora),
            }
        )
        for o in p.opcoes():
            exemplos = [
                e.model_dump(exclude_none=True) for e in p.exemplos_fronteira if e.esperado == o.cd_opcao
            ]
            linhas_o.append(
                {
                    "cd_pergunta": p.codigo,
                    "cd_versao": versao,
                    "cd_opcao": o.cd_opcao,
                    "ds_criterio": o.ds_criterio.strip(),
                    "ds_exemplos_fronteira": json.dumps(exemplos, ensure_ascii=False) if exemplos else None,
                    "cd_pai": o.cd_pai,
                }
            )
    upsert(conn, "cat_pergunta", ["cd_pergunta", "cd_versao"], linhas_p)
    upsert(conn, "cat_opcao", ["cd_pergunta", "cd_versao", "cd_opcao"], linhas_o)
    if cat.parametros:
        upsert(
            conn,
            "cat_parametro",
            ["cd_parametro"],
            [
                {
                    "cd_parametro": k,
                    "vl_parametro": v.valor,
                    "ds_unidade": v.unidade,
                    "ds_descricao": v.descricao,
                    "dt_atualizacao_utc": agora,
                }
                for k, v in cat.parametros.items()
            ],
        )
    return diff
