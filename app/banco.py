"""Banco SQLite da API de clientes da Contabilidade Ipê."""
import os
import sqlite3
from contextlib import contextmanager

ARQUIVO = os.environ.get("IPE_BANCO", "clientes.db")

INICIAIS = [
    ("Padaria Pão do Cerrado", "Simples Nacional", "ana.ribeiro",
     "financeiro@paodocerrado.example"),
    ("Oficina Mecânica Asa Norte", "Lucro Presumido", "bruno.costa",
     "contato@oficinaasanorte.example"),
    ("Ateliê Costura Fina", "MEI", "carla.mendes",
     "atelie@costurafina.example"),
    ("Clínica Sorriso Candango", "Lucro Presumido", "diego.alves",
     "adm@sorrisocandango.example"),
    ("Mercadinho Boa Vista", "Simples Nacional", "bruno.costa",
     "compras@mercadinhoboavista.example"),
]


@contextmanager
def conectar():
    """Abre o banco, confirma (ou desfaz, se der erro) e fecha no fim."""
    con = sqlite3.connect(ARQUIVO)
    con.row_factory = sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()


def criar_tabela():
    with conectar() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS clientes (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                nome        TEXT NOT NULL,
                regime      TEXT NOT NULL,
                responsavel TEXT NOT NULL,
                email       TEXT NOT NULL UNIQUE,
                ativo       INTEGER NOT NULL DEFAULT 1
            )""")
        if con.execute("SELECT COUNT(*) FROM clientes").fetchone()[0] == 0:
            con.executemany(
                "INSERT INTO clientes (nome, regime, responsavel, email)"
                " VALUES (?, ?, ?, ?)", INICIAIS)
