"""Configuração dos testes.

Os testes usam uma base de dados PRÓPRIA (nome terminado em _test), criada
automaticamente. Antes de cada teste o esquema e os dados são repostos, por isso
os testes nunca tocam nos dados da base de dados normal.
"""
import os
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

TEST_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://loja:loja@localhost:5432/loja_test"
)
SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


@pytest.fixture(scope="session", autouse=True)
def criar_base_de_testes():
    nome = conninfo_to_dict(TEST_URL)["dbname"]
    if not nome.endswith("_test"):
        pytest.exit(f"Recuso-me a correr testes na base de dados '{nome}'.")
    admin = make_conninfo(TEST_URL, dbname="postgres")
    with psycopg.connect(admin, autocommit=True) as conn:
        existe = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (nome,)
        ).fetchone()
        if not existe:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))


@pytest.fixture(autouse=True)
def repor_dados(criar_base_de_testes):
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        for ficheiro in ("01_schema.sql", "02_seed.sql"):
            conn.execute((SQL_DIR / ficheiro).read_text(encoding="utf-8"))


@pytest.fixture
def db(repor_dados):
    """Ligação direta à base de dados, para preparar e verificar dados."""
    with psycopg.connect(TEST_URL, autocommit=True, row_factory=dict_row) as conn:
        yield conn


@pytest.fixture
def client(repor_dados):
    os.environ["DATABASE_URL"] = TEST_URL
    from app.main import app

    with TestClient(app) as c:
        yield c
