"""Configuração do motor.

Lê só do ambiente / `.env` (princípio VII da constituição). Nunca lê `~/.claude.json`
nem imprime valores de segredo.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parent.parent


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=RAIZ / ".env", env_file_encoding="utf-8", extra="ignore")

    openrouter_api_key: SecretStr
    chatwoot_dsn: SecretStr
    gex_atendimento_dsn: SecretStr
    aws_profile: str | None = None
    aws_region: str = "us-east-1"
    athena_output: str
    athena_workgroup: str = "primary"

    # Ambiente local de backfill (deploy/local-backfill): lake em parquet + DuckDB, sem Athena
    lake_modo: str = "athena"  # athena | duckdb
    paralelo_ia: int = 0  # 0 = padrão de cada etapa; no backfill local (banco sem latência) dá para subir, ex.: 48
    lake_local_dir: str = str(Path.home() / "gex-lake-local")
    # Só para os scripts de recorte: origem de PRODUÇÃO (somente leitura) quando o .env aponta para o local
    chatwoot_dsn_prod: SecretStr | None = None
    gex_atendimento_dsn_prod: SecretStr | None = None

    # Escopo fixo (constituição, "Restrições de Escopo")
    chatwoot_account_id: int = 1
    caixas_excluidas: tuple[str, ...] = ("Atendimento | Brasil",)
    agentes_nao_humanos: tuple[int, ...] = (2, 161)


@lru_cache
def config() -> Config:
    return Config()


def paralelo(padrao: int) -> int:
    """Chamadas simultâneas às IAs: PARALELO_IA do .env, se definido; senão o padrão da etapa."""
    return config().paralelo_ia or padrao
