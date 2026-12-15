# 🛒 Loja Online: API em FastAPI + PostgreSQL

API REST para uma loja online, construída com **Python (FastAPI)** sobre **PostgreSQL** e pronta a correr com **Docker**. O projeto mostra o que se pede num backend real: modelação de dados, **pedidos transacionais com controlo de stock seguro em concorrência**, **análises de vendas em SQL avançado** e **testes automáticos**.

## O que este projeto demonstra

- **Modelação relacional** com chaves, restrições (`CHECK`, `UNIQUE`, `FOREIGN KEY`) e índices
- **Transações**: um pedido grava tudo ou não grava nada
- **Concorrência**: dois clientes nunca compram a mesma última unidade (testado com 8 pedidos simultâneos)
- **SQL avançado**: CTEs, `LAG()`, `RANK()`, `NTILE()` e somas acumuladas, tudo calculado na base de dados
- **API documentada automaticamente** (Swagger em `/docs`), com validação de dados
- **Testes automáticos** (pytest) contra um PostgreSQL real, com base de dados própria
- **Docker Compose**: base de dados + API com um só comando

## Modelo de dados

```mermaid
erDiagram
    CATEGORIA ||--o{ PRODUTO : agrupa
    CLIENTE ||--o{ PEDIDO : faz
    PEDIDO ||--|{ ITEM_PEDIDO : contem
    PRODUTO ||--o{ ITEM_PEDIDO : "aparece em"

    CATEGORIA {
        int id_categoria PK
        string nome UK
    }
    PRODUTO {
        int id_produto PK
        string sku UK
        string nome
        numeric preco
        int stock
        int id_categoria FK
    }
    CLIENTE {
        int id_cliente PK
        string nome
        string email UK
        string cidade
        timestamptz criado_em
    }
    PEDIDO {
        int id_pedido PK
        int id_cliente FK
        string estado
        timestamptz criado_em
    }
    ITEM_PEDIDO {
        int id_pedido PK
        int id_produto PK
        int quantidade
        numeric preco_unitario
    }
```

O preço fica guardado em `item_pedido.preco_unitario` (uma "fotografia" do momento da compra), para que alterar o preço de um produto não mude o valor de pedidos antigos.

## Endpoints

| Método | Rota | Descrição |
|---|---|---|
| GET | `/produtos` | Lista produtos (filtros `categoria`, `q`, paginação `limite`/`offset`) |
| GET | `/produtos/{id}` | Detalhe de um produto |
| POST | `/pedidos` | Cria um pedido e desconta o stock (transação) |
| GET | `/pedidos/{id}` | Consulta um pedido com os itens |
| POST | `/pedidos/{id}/cancelar` | Cancela o pedido e repõe o stock |
| GET | `/analytics/vendas-mensais` | Receita por mês, crescimento e total acumulado |
| GET | `/analytics/top-produtos` | Produtos mais rentáveis por categoria |
| GET | `/analytics/segmentos-clientes` | Clientes em 4 quartis por valor gasto |
| GET | `/health` | Estado do serviço |

## Como correr

Requisito: [Docker](https://www.docker.com/).

```bash
git clone https://github.com/liminhaprof/loja-api-postgres.git
cd loja-api-postgres
docker compose up -d --build
```

Depois abre **http://localhost:8000/docs**. Aí podes experimentar todos os endpoints no browser (botão *Try it out*).

A base de dados é criada com 20 produtos, 200 clientes e 2000 pedidos de exemplo (fictícios), gerados em SQL.

Para parar e apagar tudo: `docker compose down -v`.

## Exemplos

**Criar um pedido** (em Git Bash, macOS ou Linux; no Windows usa a página `/docs`):

```bash
curl -X POST http://localhost:8000/pedidos \
  -H "Content-Type: application/json" \
  -d '{"id_cliente": 1, "itens": [{"id_produto": 1, "quantidade": 1}, {"id_produto": 17, "quantidade": 2}]}'
```

```json
{
  "id_pedido": 2001,
  "id_cliente": 1,
  "estado": "pendente",
  "total": 1318.8,
  "itens": [
    {"id_produto": 1,  "nome": "Portátil Pro 14\"", "quantidade": 1, "preco_unitario": 1299.0, "subtotal": 1299.0},
    {"id_produto": 17, "nome": "Cabo USB-C 2m",     "quantidade": 2, "preco_unitario": 9.9,    "subtotal": 19.8}
  ]
}
```

**Sem stock suficiente** devolve `409` e **nada** fica gravado:

```json
{"detail": "Stock insuficiente para 'Portátil Air 13\"' (disponível: 3)"}
```

**Segmentação de clientes** (`/analytics/segmentos-clientes`): os 25% de clientes que mais gastam geram cerca de 41% da receita.

| Quartil | Clientes | Gasto médio | % da receita |
|---|---|---|---|
| 1 | 50 | 22 161,88 | 40,6 |
| 2 | 50 | 15 350,05 | 28,1 |
| 3 | 50 | 10 695,71 | 19,6 |
| 4 | 50 | 6 431,17 | 11,8 |

## Decisões técnicas

**Stock sem "corridas" (race conditions).** Em vez de ler o stock e depois atualizá-lo (duas operações, que dois pedidos podem intercalar), o desconto é uma só instrução atómica:

```sql
UPDATE produto SET stock = stock - :qtd
WHERE id_produto = :id AND stock >= :qtd
RETURNING preco
```

Se não houver linha devolvida, não havia stock e o pedido inteiro é revertido. O teste `test_concorrencia_ultima_unidade` lança 8 pedidos simultâneos para a última unidade e confirma que exatamente 1 tem sucesso.

**Sem deadlocks.** Os produtos de um pedido são processados sempre por ordem de `id_produto`, para que dois pedidos com os mesmos produtos nunca fiquem à espera um do outro.

**Cancelamento seguro.** O estado só muda se ainda for `pendente` ou `pago` (condição no `WHERE`), por isso cancelar duas vezes não repõe o stock duas vezes.

**Análises na base de dados.** As agregações correm em SQL (onde estão os dados e os índices) e não em Python. A receita exclui pedidos cancelados.

**Valores monetários.** Ficam em `NUMERIC(10,2)` na base de dados, sem erros de arredondamento. A API devolve-os como número para facilitar a leitura.

## Testes

Os testes correm contra um PostgreSQL real, numa base de dados separada (`loja_test`, criada automaticamente) que é reposta antes de cada teste. Nunca tocam nos dados normais.

```bash
docker compose up -d db
python -m venv .venv
source .venv/bin/activate        # no Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
```

São 15 testes: filtros e paginação, cálculo do total, reversão por falta de stock, validação, cancelamento, concorrência e as três análises.

## Estrutura

```
loja-api-postgres/
├── app/
│   ├── main.py        # endpoints e SQL
│   └── schemas.py     # validação de entrada e saída
├── sql/
│   ├── 01_schema.sql  # tabelas, índices, view
│   └── 02_seed.sql    # dados de exemplo
├── tests/
│   ├── conftest.py
│   └── test_api.py
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

## Próximos passos possíveis

- Autenticação (JWT) e clientes só verem os seus pedidos
- Migrações com Alembic
- Integração contínua (GitHub Actions) a correr os testes
- Cache das análises mais pesadas

## Tecnologias

Python 3.12 · FastAPI · PostgreSQL 16 · psycopg 3 · Pydantic · pytest · Docker Compose
