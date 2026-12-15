from concurrent.futures import ThreadPoolExecutor


def stock(db, id_produto):
    return db.execute(
        "SELECT stock FROM produto WHERE id_produto = %s", (id_produto,)
    ).fetchone()["stock"]


# ------------------------------------------------------------- produtos
def test_health(client):
    assert client.get("/health").json() == {"estado": "ok"}


def test_filtrar_por_categoria(client):
    r = client.get("/produtos", params={"categoria": "Áudio"})
    assert r.status_code == 200
    produtos = r.json()
    assert len(produtos) == 4
    assert {p["categoria"] for p in produtos} == {"Áudio"}


def test_pesquisar_por_nome(client):
    r = client.get("/produtos", params={"q": "portátil"})
    assert [p["sku"] for p in r.json()] == ["PC-001", "PC-002"]


def test_paginacao(client):
    r = client.get("/produtos", params={"limite": 5, "offset": 5})
    assert [p["id_produto"] for p in r.json()] == [6, 7, 8, 9, 10]


def test_produto_inexistente(client):
    assert client.get("/produtos/9999").status_code == 404


# -------------------------------------------------------------- pedidos
def test_criar_pedido_calcula_total_e_desconta_stock(client, db):
    r = client.post(
        "/pedidos",
        json={
            "id_cliente": 1,
            "itens": [
                {"id_produto": 1, "quantidade": 2},   # 2 x 1299,00
                {"id_produto": 17, "quantidade": 3},  # 3 x 9,90
            ],
        },
    )
    assert r.status_code == 201
    pedido = r.json()
    assert pedido["estado"] == "pendente"
    assert pedido["total"] == 2627.70
    assert len(pedido["itens"]) == 2
    assert stock(db, 1) == 498
    assert stock(db, 17) == 497


def test_pedido_sem_stock_reverte_tudo(client, db):
    db.execute("UPDATE produto SET stock = 1 WHERE id_produto = 1")
    pedidos_antes = db.execute("SELECT COUNT(*) AS n FROM pedido").fetchone()["n"]

    r = client.post(
        "/pedidos",
        json={
            "id_cliente": 1,
            "itens": [
                {"id_produto": 1, "quantidade": 2},   # sem stock suficiente
                {"id_produto": 17, "quantidade": 1},  # este não pode ficar descontado
            ],
        },
    )
    assert r.status_code == 409
    assert "Stock insuficiente" in r.json()["detail"]
    assert stock(db, 1) == 1
    assert stock(db, 17) == 500
    assert db.execute("SELECT COUNT(*) AS n FROM pedido").fetchone()["n"] == pedidos_antes


def test_cliente_e_produto_inexistentes(client):
    r = client.post(
        "/pedidos", json={"id_cliente": 9999, "itens": [{"id_produto": 1, "quantidade": 1}]}
    )
    assert r.status_code == 404
    r = client.post(
        "/pedidos", json={"id_cliente": 1, "itens": [{"id_produto": 9999, "quantidade": 1}]}
    )
    assert r.status_code == 404


def test_validacao_de_entrada(client):
    # quantidade zero
    r = client.post(
        "/pedidos", json={"id_cliente": 1, "itens": [{"id_produto": 1, "quantidade": 0}]}
    )
    assert r.status_code == 422
    # produto repetido
    r = client.post(
        "/pedidos",
        json={
            "id_cliente": 1,
            "itens": [
                {"id_produto": 1, "quantidade": 1},
                {"id_produto": 1, "quantidade": 1},
            ],
        },
    )
    assert r.status_code == 422
    # pedido vazio
    assert client.post("/pedidos", json={"id_cliente": 1, "itens": []}).status_code == 422


def test_cancelar_repoe_stock_e_nao_cancela_duas_vezes(client, db):
    pedido = client.post(
        "/pedidos", json={"id_cliente": 2, "itens": [{"id_produto": 5, "quantidade": 4}]}
    ).json()
    assert stock(db, 5) == 496

    r = client.post(f"/pedidos/{pedido['id_pedido']}/cancelar")
    assert r.status_code == 200
    assert r.json()["estado"] == "cancelado"
    assert stock(db, 5) == 500

    r = client.post(f"/pedidos/{pedido['id_pedido']}/cancelar")
    assert r.status_code == 409
    assert stock(db, 5) == 500  # não repôs duas vezes


def test_nao_cancela_pedido_enviado(client, db):
    id_enviado = db.execute(
        "SELECT id_pedido FROM pedido WHERE estado = 'enviado' LIMIT 1"
    ).fetchone()["id_pedido"]
    assert client.post(f"/pedidos/{id_enviado}/cancelar").status_code == 409


def test_concorrencia_ultima_unidade(client, db):
    """8 clientes tentam comprar ao mesmo tempo a única unidade em stock."""
    db.execute("UPDATE produto SET stock = 1 WHERE id_produto = 2")

    def comprar(id_cliente):
        return client.post(
            "/pedidos",
            json={"id_cliente": id_cliente, "itens": [{"id_produto": 2, "quantidade": 1}]},
        ).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        codigos = list(pool.map(comprar, range(1, 9)))

    assert codigos.count(201) == 1
    assert codigos.count(409) == 7
    assert stock(db, 2) == 0


# ------------------------------------------------------------- análises
def test_vendas_mensais(client, db):
    meses = client.get("/analytics/vendas-mensais").json()
    assert len(meses) >= 12
    assert [m["mes"] for m in meses] == sorted(m["mes"] for m in meses)
    assert meses[0]["crescimento_pct"] is None

    receita_sql = db.execute(
        "SELECT SUM(total) AS t FROM vw_pedido_total WHERE estado <> 'cancelado'"
    ).fetchone()["t"]
    assert round(meses[-1]["receita_acumulada"], 2) == float(round(receita_sql, 2))


def test_top_produtos(client):
    linhas = client.get("/analytics/top-produtos", params={"por_categoria": 2}).json()
    assert linhas
    assert all(l["posicao"] <= 2 for l in linhas)
    categorias = {l["categoria"] for l in linhas}
    assert len(categorias) == 5


def test_segmentos_de_clientes(client):
    quartis = client.get("/analytics/segmentos-clientes").json()
    assert [q["quartil"] for q in quartis] == [1, 2, 3, 4]
    assert sum(q["clientes"] for q in quartis) == 200
    assert abs(sum(q["pct_receita"] for q in quartis) - 100) < 0.5
    gastos = [q["gasto_medio"] for q in quartis]
    assert gastos == sorted(gastos, reverse=True)
