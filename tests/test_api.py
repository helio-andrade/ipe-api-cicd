"""Testes da API de clientes (pytest)."""
import os

import pytest

os.environ["IPE_CHAVE_ESCRITA"] = "chave-de-escrita-de-teste"
os.environ["IPE_CHAVE_LEITURA"] = "chave-de-leitura-de-teste"
ESCRITA = {"X-API-Key": "chave-de-escrita-de-teste"}
LEITURA = {"X-API-Key": "chave-de-leitura-de-teste"}

NOVO = {"nome": "Floricultura Jardim do Lago", "regime": "MEI",
        "responsavel": "carla.mendes", "email": "flores@jardimdolago.example"}


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    from app import banco
    monkeypatch.setattr(banco, "ARQUIVO", str(tmp_path / "teste.db"))
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as c:
        yield c


def test_saude_sem_chave(cliente):
    r = cliente.get("/saude")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_sem_chave_da_401(cliente):
    r = cliente.get("/v1/clientes")
    assert r.status_code == 401
    assert r.headers["content-type"] == "application/problem+json"


def test_lista_com_filtro_e_paginacao(cliente):
    r = cliente.get("/v1/clientes?responsavel=bruno.costa&por_pagina=1",
                    headers=LEITURA)
    corpo = r.json()
    assert r.status_code == 200
    assert corpo["total"] == 2 and len(corpo["itens"]) == 1
    assert "proxima" in corpo["links"]


def test_busca_por_trecho_do_nome(cliente):
    r = cliente.get("/v1/clientes?busca=padaria", headers=LEITURA)
    corpo = r.json()
    assert r.status_code == 200
    assert corpo["total"] == 1
    assert corpo["itens"][0]["nome"] == "Padaria Pão do Cerrado"


def test_inclui_e_devolve_location(cliente):
    r = cliente.post("/v1/clientes", json=NOVO, headers=ESCRITA)
    assert r.status_code == 201
    assert r.headers["location"] == f"/v1/clientes/{r.json()['id']}"


def test_chave_de_leitura_nao_inclui(cliente):
    r = cliente.post("/v1/clientes", json=NOVO, headers=LEITURA)
    assert r.status_code == 403


def test_email_repetido_da_409(cliente):
    cliente.post("/v1/clientes", json=NOVO, headers=ESCRITA)
    r = cliente.post("/v1/clientes", json=NOVO, headers=ESCRITA)
    assert r.status_code == 409


def test_dados_invalidos_dao_422(cliente):
    r = cliente.post("/v1/clientes", json={**NOVO, "regime": "Outro"},
                     headers=ESCRITA)
    assert r.status_code == 422
    assert r.json()["erros"][0]["campo"] == "regime"


def test_patch_muda_so_o_campo_enviado(cliente):
    r = cliente.patch("/v1/clientes/3", json={"regime": "Simples Nacional"},
                      headers=ESCRITA)
    assert r.json()["regime"] == "Simples Nacional"
    assert r.json()["nome"] == "Ateliê Costura Fina"


def test_etag_devolve_304(cliente):
    r = cliente.get("/v1/clientes/1", headers=LEITURA)
    r2 = cliente.get("/v1/clientes/1",
                     headers={**LEITURA, "If-None-Match": r.headers["etag"]})
    assert r2.status_code == 304


def test_delete_e_depois_404(cliente):
    assert cliente.delete("/v1/clientes/5", headers=ESCRITA).status_code == 204
    assert cliente.get("/v1/clientes/5", headers=LEITURA).status_code == 404


def test_metodo_errado_da_405_com_allow(cliente):
    r = cliente.delete("/v1/clientes", headers=ESCRITA)
    assert r.status_code == 405
    assert r.headers["allow"] == "GET, POST"
