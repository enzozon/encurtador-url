# encurtador-url

Encurtador de URL em Python **stdlib pura** (zero dependências): `http.server` + SQLite.

Construído como projeto de teste da skill [agent-flow](https://github.com/enzozon/skills_claude) — 5 times de agentes (Backend, Frontend, Testes, Segurança e Revisão de código) trabalhando em um workflow visual ao vivo.

## Como rodar

```
python app.py
```

Abra http://localhost:8000 — cole uma URL, clique em **Encurtar** e copie o link curto.

### API

| Rota | Descrição |
| --- | --- |
| `POST /encurtar` com `{"url": "https://exemplo.com"}` | devolve `{"curta": "...", "codigo": "abc123"}` ou `400 {"erro": "..."}` |
| `GET /<codigo>` | redireciona `301` para a URL original, ou `404` |
| `GET /` | página do formulário |

## Testes

```
python app.py --check   # self-check das funções puras
python test_app.py      # 8 testes de integração (servidor real, banco isolado)
```

## Segurança

O código passou por revisão de segurança e de qualidade feitas por agentes especializados, que bloquearam o merge até corrigir:

- **CRLF/response splitting** — URLs com caracteres de controle são rejeitadas na validação (iriam cruas para o header `Location`)
- **Concorrência no SQLite** — colisão de código curto tem retry; erros de banco respondem `500` em vez de derrubar a conexão
- Somente `http://`/`https://` são aceitos (nada de `javascript:`), SQL sempre parametrizado, frontend sem `innerHTML`, headers `nosniff`/`X-Frame-Options`, timeout de socket contra slowloris

**Limite conhecido:** feito para uso local (bind em `127.0.0.1`). Para expor publicamente, adicione rate limiting e HTTPS via proxy reverso.
