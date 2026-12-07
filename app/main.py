"""API REST de clientes da Contabilidade Ipê (FastAPI)."""
import hashlib
import json
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager
from http import HTTPStatus
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, Query, Request, Response, Security
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import banco

VERSAO = os.environ.get("APP_VERSAO", "dev")

# ---------------------------------------------------------------- chaves
CHAVES = {}
for variavel, perfil in (("IPE_CHAVE_ESCRITA", "escrita"),
                         ("IPE_CHAVE_LEITURA", "leitura")):
    valor = os.environ.get(variavel)
    if not valor:
        raise RuntimeError(f"Defina a variável de ambiente {variavel}")
    CHAVES[valor] = perfil

# ---------------------------------------------------------------- modelos
Regime = Literal["MEI", "Simples Nacional", "Lucro Presumido", "Lucro Real"]
Responsavel = Literal["ana.ribeiro", "bruno.costa", "carla.mendes",
                      "diego.alves"]
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class ClienteEntrada(BaseModel):
    nome: str = Field(min_length=3, max_length=80,
                      examples=["Padaria Pão do Cerrado"])
    regime: Regime = Field(examples=["Simples Nacional"])
    responsavel: Responsavel = Field(examples=["ana.ribeiro"])
    email: str = Field(pattern=EMAIL,
                       examples=["financeiro@paodocerrado.example"])
    ativo: bool = True


class ClienteParcial(BaseModel):
    """Só os campos enviados mudam; null não é aceito."""
    nome: str = Field(None, min_length=3, max_length=80)
    regime: Regime = None
    responsavel: Responsavel = None
    email: str = Field(None, pattern=EMAIL)
    ativo: bool = None


class ComId(BaseModel):
    id: int = Field(examples=[1])


class Cliente(ClienteEntrada, ComId):
    links: dict[str, str] = Field(examples=[{"self": "/v1/clientes/1"}])


class PaginaClientes(BaseModel):
    itens: list[Cliente]
    pagina: int
    por_pagina: int
    total: int
    links: dict[str, str] = Field(
        examples=[{"self": "/v1/clientes?pagina=1&por_pagina=10"}])


class Problema(BaseModel):
    """Erro no formato Problem Details (RFC 9457)."""
    type: str
    title: str
    status: int
    detail: str
    instance: str


class ErroProblema(Exception):
    def __init__(self, status, tipo, titulo, detalhe, headers=None):
        self.status, self.tipo = status, tipo
        self.titulo, self.detalhe = titulo, detalhe
        self.headers = headers


TIPOS = "https://contabilidade-ipe.example/problemas/"


def nao_encontrado(id):
    return ErroProblema(404, TIPOS + "cliente-nao-encontrado",
                        "Cliente não encontrado",
                        f"Não existe cliente com id {id}.")


def email_duplicado(email):
    return ErroProblema(409, TIPOS + "email-duplicado",
                        "E-mail já cadastrado",
                        f"Já existe um cliente com o e-mail {email}.")


# ---------------------------------------------------------------- app
@asynccontextmanager
async def ciclo(app):
    banco.criar_tabela()
    yield

app = FastAPI(
    title="API de clientes da Contabilidade Ipê",
    version=VERSAO,
    description="Cadastro dos clientes do escritório. Toda rota pede a "
                "chave no cabeçalho X-API-Key; incluir, alterar e excluir "
                "pedem a chave de escrita.",
    lifespan=ciclo,
)


def resposta_problema(request, status, tipo, titulo, detalhe,
                      headers=None, extra=None):
    corpo = {"type": tipo, "title": titulo, "status": status,
             "detail": detalhe, "instance": request.url.path}
    corpo.update(extra or {})
    return JSONResponse(corpo, status_code=status, headers=headers,
                        media_type="application/problem+json")


@app.exception_handler(ErroProblema)
async def trata_problema(request, exc):
    return resposta_problema(request, exc.status, exc.tipo, exc.titulo,
                             exc.detalhe, exc.headers)


@app.exception_handler(RequestValidationError)
async def trata_validacao(request, exc):
    erros = [{"onde": e["loc"][0],
              "campo": ".".join(str(p) for p in e["loc"][1:]),
              "mensagem": e["msg"]} for e in exc.errors()]
    return resposta_problema(request, 422, TIPOS + "dados-invalidos",
                             "Dados inválidos",
                             "Um ou mais campos não passaram na validação.",
                             extra={"erros": erros})


@app.exception_handler(StarletteHTTPException)
async def trata_http(request, exc):
    headers = exc.headers
    if exc.status_code == 405:
        # o roteador só lista os métodos da primeira rota que casou
        metodos = set()
        for rota in rotas.routes:
            regex = getattr(rota, "path_regex", None)
            if regex and regex.match(request.url.path):
                metodos |= getattr(rota, "methods", None) or set()
        headers = {"Allow": ", ".join(sorted(metodos - {"HEAD"}))}
    return resposta_problema(request, exc.status_code, "about:blank",
                             HTTPStatus(exc.status_code).phrase,
                             str(exc.detail), headers)


# ---------------------------------------------------------------- chave
esquema = APIKeyHeader(name="X-API-Key", auto_error=False,
                       description="Chave de leitura ou de escrita")


def perfil_da_chave(chave):
    for valida, perfil in CHAVES.items():
        if chave and secrets.compare_digest(chave, valida):
            return perfil
    return None


def exige_leitura(chave: str | None = Security(esquema)):
    if perfil_da_chave(chave) is None:
        raise ErroProblema(401, TIPOS + "chave-invalida",
                           "Chave de API ausente ou inválida",
                           "Envie uma chave válida no cabeçalho X-API-Key.",
                           headers={"WWW-Authenticate": "ApiKey"})


def exige_escrita(chave: str | None = Security(esquema)):
    exige_leitura(chave)
    if perfil_da_chave(chave) != "escrita":
        raise ErroProblema(403, TIPOS + "sem-permissao",
                           "Chave sem permissão de escrita",
                           "Esta chave só pode consultar clientes.")


# ---------------------------------------------------------------- rotas
def erro(status, descricao, tipo, titulo, detalhe,
         instancia="/v1/clientes"):
    """Resposta de erro documentada no OpenAPI, com um exemplo."""
    exemplo = {"type": TIPOS + tipo, "title": titulo, "status": status,
               "detail": detalhe, "instance": instancia}
    return {"model": Problema, "description": descricao,
            "content": {"application/json": {"example": exemplo}}}


ERROS = {
    401: erro(401, "Sem chave válida", "chave-invalida",
              "Chave de API ausente ou inválida",
              "Envie uma chave válida no cabeçalho X-API-Key."),
    404: erro(404, "Cliente não encontrado", "cliente-nao-encontrado",
              "Cliente não encontrado", "Não existe cliente com id 1.",
              "/v1/clientes/1"),
    422: erro(422, "Dados inválidos", "dados-invalidos", "Dados inválidos",
              "Um ou mais campos não passaram na validação."),
}
ESCRITA = {
    **ERROS,
    403: erro(403, "Chave só de leitura", "sem-permissao",
              "Chave sem permissão de escrita",
              "Esta chave só pode consultar clientes."),
    409: erro(409, "E-mail já cadastrado", "email-duplicado",
              "E-mail já cadastrado", "Já existe um cliente com o e-mail "
              "financeiro@paodocerrado.example."),
}
CRIADO = {201: {"description": "Cliente incluído",
                "headers": {"Location": {
                    "description": "URL do cliente criado",
                    "schema": {"type": "string"}}}}}

rotas = APIRouter(prefix="/v1", tags=["clientes"])


def para_cliente(linha):
    c = dict(linha)
    c["ativo"] = bool(c["ativo"])
    c["links"] = {"self": f"/v1/clientes/{c['id']}"}
    return c


def buscar(con, id):
    linha = con.execute("SELECT * FROM clientes WHERE id = ?",
                        (id,)).fetchone()
    if linha is None:
        raise nao_encontrado(id)
    return para_cliente(linha)


def link(request, **params):
    url = request.url.include_query_params(**params)
    return f"{url.path}?{url.query}"


@rotas.get("/clientes", response_model=PaginaClientes,
           dependencies=[Depends(exige_leitura)],
           responses={k: ERROS[k] for k in (401, 422)},
           summary="Lista os clientes, com filtros e paginação")
def listar(request: Request,
           regime: Regime | None = None,
           responsavel: Responsavel | None = None,
           busca: str | None = Query(None, min_length=2, max_length=60,
                                     description="Trecho do nome do cliente"),
           pagina: int = Query(1, ge=1),
           por_pagina: int = Query(10, ge=1, le=50)):
    filtros, valores = [], []
    if regime:
        filtros.append("regime = ?")
        valores.append(regime)
    if responsavel:
        filtros.append("responsavel = ?")
        valores.append(responsavel)
    if busca:
        filtros.append("nome LIKE ?")
        valores.append(f"%{busca}%")
    where = " WHERE " + " AND ".join(filtros) if filtros else ""
    with banco.conectar() as con:
        total = con.execute("SELECT COUNT(*) FROM clientes" + where,
                            valores).fetchone()[0]
        linhas = con.execute(
            "SELECT * FROM clientes" + where + " ORDER BY id"
            " LIMIT ? OFFSET ?",
            valores + [por_pagina, (pagina - 1) * por_pagina]).fetchall()
    links = {"self": link(request, pagina=pagina, por_pagina=por_pagina)}
    if pagina * por_pagina < total:
        links["proxima"] = link(request, pagina=pagina + 1,
                                por_pagina=por_pagina)
    if pagina > 1:
        links["anterior"] = link(request, pagina=pagina - 1,
                                 por_pagina=por_pagina)
    return {"itens": [para_cliente(l) for l in linhas], "pagina": pagina,
            "por_pagina": por_pagina, "total": total, "links": links}


@rotas.get("/clientes/{id}", response_model=Cliente,
           dependencies=[Depends(exige_leitura)],
           responses={304: {"description": "Não mudou desde a última "
                                           "consulta (ETag igual)"},
                      **{k: ERROS[k] for k in (401, 404, 422)}},
           summary="Consulta um cliente")
def obter(id: int, request: Request, response: Response):
    with banco.conectar() as con:
        cliente = buscar(con, id)
    texto = json.dumps(cliente, sort_keys=True, ensure_ascii=False)
    etag = '"' + hashlib.sha256(texto.encode()).hexdigest()[:16] + '"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    return cliente


@rotas.post("/clientes", response_model=Cliente, status_code=201,
            dependencies=[Depends(exige_escrita)],
            responses={**CRIADO,
                       **{k: ESCRITA[k] for k in (401, 403, 409, 422)}},
            summary="Inclui um cliente")
def incluir(dados: ClienteEntrada, response: Response):
    try:
        with banco.conectar() as con:
            cur = con.execute(
                "INSERT INTO clientes (nome, regime, responsavel, email,"
                " ativo) VALUES (?, ?, ?, ?, ?)",
                (dados.nome, dados.regime, dados.responsavel, dados.email,
                 dados.ativo))
            cliente = buscar(con, cur.lastrowid)
    except sqlite3.IntegrityError:
        raise email_duplicado(dados.email)
    response.headers["Location"] = cliente["links"]["self"]
    return cliente


def gravar(id, campos):
    try:
        with banco.conectar() as con:
            buscar(con, id)
            if campos:
                sets = ", ".join(f"{c} = ?" for c in campos)
                con.execute(f"UPDATE clientes SET {sets} WHERE id = ?",
                            [*campos.values(), id])
            return buscar(con, id)
    except sqlite3.IntegrityError:
        raise email_duplicado(campos.get("email"))


@rotas.put("/clientes/{id}", response_model=Cliente,
           dependencies=[Depends(exige_escrita)], responses=ESCRITA,
           summary="Substitui todos os dados de um cliente")
def substituir(id: int, dados: ClienteEntrada):
    return gravar(id, dados.model_dump())


@rotas.patch("/clientes/{id}", response_model=Cliente,
             dependencies=[Depends(exige_escrita)], responses=ESCRITA,
             summary="Altera só os campos enviados")
def alterar(id: int, dados: ClienteParcial):
    return gravar(id, dados.model_dump(exclude_unset=True))


@rotas.delete("/clientes/{id}", status_code=204,
              dependencies=[Depends(exige_escrita)],
              responses={k: ESCRITA[k] for k in (401, 403, 404, 422)},
              summary="Exclui um cliente")
def excluir(id: int):
    with banco.conectar() as con:
        buscar(con, id)
        con.execute("DELETE FROM clientes WHERE id = ?", (id,))
    return Response(status_code=204)


app.include_router(rotas)


@app.get("/saude", tags=["operação"],
         summary="Verificação de saúde, usada pela esteira após o deploy")
def saude():
    with banco.conectar() as con:
        con.execute("SELECT 1")
    return {"status": "ok", "versao": VERSAO}


# ------------------------------------------- erros como problem+json
def openapi_com_problemas():
    if not app.openapi_schema:
        doc = get_openapi(title=app.title, version=app.version,
                          description=app.description, routes=app.routes)
        for caminho in doc["paths"].values():
            for operacao in caminho.values():
                for codigo, resp in operacao["responses"].items():
                    corpo = resp.get("content", {})
                    if codigo[0] in "45" and "application/json" in corpo:
                        corpo["application/problem+json"] = corpo.pop(
                            "application/json")
        app.openapi_schema = doc
    return app.openapi_schema


app.openapi = openapi_com_problemas
