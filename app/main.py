"""API da loja online (FastAPI + PostgreSQL).

Pontos de design:
- Cada pedido corre numa única transação: ou fica tudo gravado, ou nada.
- O stock é descontado com um UPDATE atómico condicionado (stock >= quantidade),
  o que evita vender a mesma unidade a duas pessoas em simultâneo.
- Os produtos de um pedido são processados por ordem de id, para evitar deadlocks.
- As análises são feitas na própria base de dados (CTEs e funções de janela).
"""
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .schemas import (
    PedidoIn,
    PedidoOut,
    ProdutoOut,
    SegmentoClientes,
    TopProduto,
    VendaMensal,
)

DEFAULT_URL = "postgresql://loja:loja@localhost:5432/loja"


@asynccontextmanager
async def lifespan(app: FastAPI):
    url = os.environ.get("DATABASE_URL", DEFAULT_URL)
    pool = ConnectionPool(
        url, min_size=1, max_size=10, kwargs={"row_factory": dict_row}, open=False
    )
    pool.open(wait=True, timeout=15)
    app.state.pool = pool
    yield
    pool.close()


app = FastAPI(
    title="Loja Online API",
    description="API em FastAPI sobre PostgreSQL: catálogo, pedidos com stock "
    "transacional e análises de vendas em SQL.",
    version="1.0.0",
    lifespan=lifespan,
)


def get_pool(request: Request) -> ConnectionPool:
    return request.app.state.pool


# ----------------------------------------------------------------- saúde
@app.get("/health", tags=["Sistema"])
def health(pool: ConnectionPool = Depends(get_pool)):
    with pool.connection() as conn:
        conn.execute("SELECT 1")
    return {"estado": "ok"}


# -------------------------------------------------------------- produtos
@app.get("/produtos", response_model=list[ProdutoOut], tags=["Produtos"])
def listar_produtos(
    categoria: str | None = Query(None, description="Nome exato da categoria"),
    q: str | None = Query(None, description="Texto a procurar no nome"),
    limite: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    pool: ConnectionPool = Depends(get_pool),
):
    with pool.connection() as conn:
        return conn.execute(
            """
            SELECT p.id_produto, p.sku, p.nome, p.preco, p.stock, c.nome AS categoria
            FROM produto p
            JOIN categoria c USING (id_categoria)
            WHERE (%(cat)s::text IS NULL OR c.nome = %(cat)s)
              AND (%(q)s::text IS NULL OR p.nome ILIKE '%%' || %(q)s || '%%')
            ORDER BY p.id_produto
            LIMIT %(limite)s OFFSET %(offset)s
            """,
            {"cat": categoria, "q": q, "limite": limite, "offset": offset},
        ).fetchall()


@app.get("/produtos/{id_produto}", response_model=ProdutoOut, tags=["Produtos"])
def obter_produto(id_produto: int, pool: ConnectionPool = Depends(get_pool)):
    with pool.connection() as conn:
        row = conn.execute(
            """
            SELECT p.id_produto, p.sku, p.nome, p.preco, p.stock, c.nome AS categoria
            FROM produto p JOIN categoria c USING (id_categoria)
            WHERE p.id_produto = %s
            """,
            (id_produto,),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Produto não encontrado")
    return row


# --------------------------------------------------------------- pedidos
def _ler_pedido(cur, id_pedido: int) -> dict | None:
    cur.execute(
        """
        SELECT id_pedido, id_cliente, estado, criado_em, total
        FROM vw_pedido_total WHERE id_pedido = %s
        """,
        (id_pedido,),
    )
    pedido = cur.fetchone()
    if pedido is None:
        return None
    cur.execute(
        """
        SELECT pr.id_produto, pr.nome, i.quantidade, i.preco_unitario,
               i.quantidade * i.preco_unitario AS subtotal
        FROM item_pedido i
        JOIN produto pr USING (id_produto)
        WHERE i.id_pedido = %s
        ORDER BY pr.id_produto
        """,
        (id_pedido,),
    )
    pedido["itens"] = cur.fetchall()
    return pedido


@app.post("/pedidos", response_model=PedidoOut, status_code=201, tags=["Pedidos"])
def criar_pedido(dados: PedidoIn, pool: ConnectionPool = Depends(get_pool)):
    # Se for lançada uma exceção dentro do "with", a transação inteira é revertida.
    with pool.connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM cliente WHERE id_cliente = %s", (dados.id_cliente,))
        if cur.fetchone() is None:
            raise HTTPException(404, "Cliente não encontrado")

        cur.execute(
            "INSERT INTO pedido (id_cliente) VALUES (%s) RETURNING id_pedido",
            (dados.id_cliente,),
        )
        id_pedido = cur.fetchone()["id_pedido"]

        for item in sorted(dados.itens, key=lambda i: i.id_produto):
            cur.execute(
                """
                UPDATE produto SET stock = stock - %s
                WHERE id_produto = %s AND stock >= %s
                RETURNING preco
                """,
                (item.quantidade, item.id_produto, item.quantidade),
            )
            produto = cur.fetchone()
            if produto is None:
                cur.execute(
                    "SELECT nome, stock FROM produto WHERE id_produto = %s",
                    (item.id_produto,),
                )
                existente = cur.fetchone()
                if existente is None:
                    raise HTTPException(404, f"Produto {item.id_produto} não existe")
                raise HTTPException(
                    409,
                    f"Stock insuficiente para '{existente['nome']}' "
                    f"(disponível: {existente['stock']})",
                )
            cur.execute(
                """
                INSERT INTO item_pedido (id_pedido, id_produto, quantidade, preco_unitario)
                VALUES (%s, %s, %s, %s)
                """,
                (id_pedido, item.id_produto, item.quantidade, produto["preco"]),
            )
        return _ler_pedido(cur, id_pedido)


@app.get("/pedidos/{id_pedido}", response_model=PedidoOut, tags=["Pedidos"])
def obter_pedido(id_pedido: int, pool: ConnectionPool = Depends(get_pool)):
    with pool.connection() as conn:
        pedido = _ler_pedido(conn.cursor(), id_pedido)
    if pedido is None:
        raise HTTPException(404, "Pedido não encontrado")
    return pedido


@app.post("/pedidos/{id_pedido}/cancelar", response_model=PedidoOut, tags=["Pedidos"])
def cancelar_pedido(id_pedido: int, pool: ConnectionPool = Depends(get_pool)):
    with pool.connection() as conn:
        cur = conn.cursor()
        # A condição no WHERE impede cancelar duas vezes, mesmo em pedidos simultâneos.
        cur.execute(
            """
            UPDATE pedido SET estado = 'cancelado'
            WHERE id_pedido = %s AND estado IN ('pendente', 'pago')
            RETURNING id_pedido
            """,
            (id_pedido,),
        )
        if cur.fetchone() is None:
            cur.execute("SELECT estado FROM pedido WHERE id_pedido = %s", (id_pedido,))
            atual = cur.fetchone()
            if atual is None:
                raise HTTPException(404, "Pedido não encontrado")
            raise HTTPException(
                409, f"Não é possível cancelar um pedido no estado '{atual['estado']}'"
            )
        # Repõe o stock dos produtos do pedido.
        cur.execute(
            """
            UPDATE produto p SET stock = p.stock + i.quantidade
            FROM item_pedido i
            WHERE i.id_pedido = %s AND p.id_produto = i.id_produto
            """,
            (id_pedido,),
        )
        return _ler_pedido(cur, id_pedido)


# ------------------------------------------------------------- análises
@app.get(
    "/analytics/vendas-mensais",
    response_model=list[VendaMensal],
    tags=["Análises"],
    summary="Receita por mês, crescimento face ao mês anterior e total acumulado",
)
def vendas_mensais(pool: ConnectionPool = Depends(get_pool)):
    with pool.connection() as conn:
        return conn.execute(
            """
            WITH mensal AS (
                SELECT date_trunc('month', criado_em)::date AS mes,
                       COUNT(*)   AS pedidos,
                       SUM(total) AS receita
                FROM vw_pedido_total
                WHERE estado <> 'cancelado'
                GROUP BY 1
            )
            SELECT mes,
                   pedidos,
                   receita,
                   ROUND(100.0 * (receita - LAG(receita) OVER w)
                         / NULLIF(LAG(receita) OVER w, 0), 1) AS crescimento_pct,
                   SUM(receita) OVER (ORDER BY mes)           AS receita_acumulada
            FROM mensal
            WINDOW w AS (ORDER BY mes)
            ORDER BY mes
            """
        ).fetchall()


@app.get(
    "/analytics/top-produtos",
    response_model=list[TopProduto],
    tags=["Análises"],
    summary="Produtos mais rentáveis em cada categoria",
)
def top_produtos(
    por_categoria: int = Query(3, ge=1, le=10),
    pool: ConnectionPool = Depends(get_pool),
):
    with pool.connection() as conn:
        return conn.execute(
            """
            WITH vendas AS (
                SELECT pr.id_produto, pr.nome, pr.id_categoria,
                       SUM(i.quantidade)                     AS unidades,
                       SUM(i.quantidade * i.preco_unitario)  AS receita
                FROM item_pedido i
                JOIN pedido  p  USING (id_pedido)
                JOIN produto pr USING (id_produto)
                WHERE p.estado <> 'cancelado'
                GROUP BY pr.id_produto
            ),
            ordenado AS (
                SELECT c.nome AS categoria, v.nome AS produto, v.unidades, v.receita,
                       RANK() OVER (PARTITION BY v.id_categoria
                                    ORDER BY v.receita DESC) AS posicao
                FROM vendas v
                JOIN categoria c USING (id_categoria)
            )
            SELECT categoria, posicao, produto, unidades, receita
            FROM ordenado
            WHERE posicao <= %s
            ORDER BY categoria, posicao
            """,
            (por_categoria,),
        ).fetchall()


@app.get(
    "/analytics/segmentos-clientes",
    response_model=list[SegmentoClientes],
    tags=["Análises"],
    summary="Clientes divididos em 4 grupos (quartis) pelo valor gasto",
)
def segmentos_clientes(pool: ConnectionPool = Depends(get_pool)):
    with pool.connection() as conn:
        return conn.execute(
            """
            WITH gasto AS (
                SELECT c.id_cliente,
                       COALESCE(SUM(t.total), 0) AS total_gasto
                FROM cliente c
                LEFT JOIN vw_pedido_total t
                       ON t.id_cliente = c.id_cliente AND t.estado <> 'cancelado'
                GROUP BY c.id_cliente
            ),
            grupos AS (
                SELECT total_gasto,
                       NTILE(4) OVER (ORDER BY total_gasto DESC) AS quartil
                FROM gasto
            )
            SELECT quartil,
                   COUNT(*)                                   AS clientes,
                   ROUND(AVG(total_gasto), 2)                 AS gasto_medio,
                   ROUND(SUM(total_gasto), 2)                 AS receita,
                   ROUND(100.0 * SUM(total_gasto)
                         / SUM(SUM(total_gasto)) OVER (), 1)  AS pct_receita
            FROM grupos
            GROUP BY quartil
            ORDER BY quartil
            """
        ).fetchall()
