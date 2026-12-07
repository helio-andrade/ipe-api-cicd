# ipe-api-cicd

API de clientes da Contabilidade Ipê (FastAPI + SQLite) usada como exemplo de
esteira CI/CD com GitHub Actions no post
[Pipeline CI/CD na prática](https://cod3x.net/pipeline-ci-cd/).

## Rodar localmente

```bash
python -m venv .venv
. .venv/bin/activate        # no Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
ruff check .
pytest
uvicorn app.main:app --reload
```

A documentação interativa fica em http://127.0.0.1:8000/docs.

## Fluxo

1. Cada mudança entra por um pull request para a `main`.
2. O workflow **CI** (`.github/workflows/ci.yml`) roda o ruff e o pytest; a
   `main` só aceita o merge com o CI verde.
3. Cada push na `main` dispara a **Esteira** (`esteira.yml`): testes, imagem
   Docker no GitHub Container Registry (`ghcr.io/helio-andrade/ipe-api-cicd`)
   e deploy automático na **homologação**.
4. Uma tag de versão (`v1.2.3`) percorre a mesma esteira e, depois da
   aprovação manual no environment `producao`, chega à **produção**.
5. O workflow **Implantar** (`implantar.yml`) faz o deploy de qualquer versão
   já publicada; rodado à mão pela aba Actions, serve de rollback.

O deploy roda num runner self-hosted (rótulo `ipe`) num servidor com Docker:
`compose.yaml` sobe a imagem com o projeto `ipe-homologacao` (porta 8081) ou
`ipe-producao` (porta 8080), e a esteira só dá o deploy por concluído quando
`GET /saude` responde com a versão esperada.

Jobs do runner self-hosted só rodam em push, tag ou disparo manual, nunca em
pull request; PRs de contas de fora pedem aprovação antes de rodar.
