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
