-- =====================================================
-- Loja online: esquema relacional (PostgreSQL)
-- =====================================================

DROP VIEW  IF EXISTS vw_pedido_total CASCADE;
DROP TABLE IF EXISTS item_pedido CASCADE;
DROP TABLE IF EXISTS pedido CASCADE;
DROP TABLE IF EXISTS cliente CASCADE;
DROP TABLE IF EXISTS produto CASCADE;
DROP TABLE IF EXISTS categoria CASCADE;

CREATE TABLE categoria (
    id_categoria SERIAL PRIMARY KEY,
    nome         VARCHAR(60) NOT NULL UNIQUE
);

CREATE TABLE produto (
    id_produto   SERIAL PRIMARY KEY,
    sku          VARCHAR(20) NOT NULL UNIQUE,
    nome         VARCHAR(120) NOT NULL,
    preco        NUMERIC(10,2) NOT NULL CHECK (preco > 0),
    stock        INT NOT NULL DEFAULT 0 CHECK (stock >= 0),
    id_categoria INT NOT NULL REFERENCES categoria(id_categoria)
);

CREATE TABLE cliente (
    id_cliente SERIAL PRIMARY KEY,
    nome       VARCHAR(120) NOT NULL,
    email      VARCHAR(150) NOT NULL UNIQUE,
    cidade     VARCHAR(60),
    criado_em  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE pedido (
    id_pedido  SERIAL PRIMARY KEY,
    id_cliente INT NOT NULL REFERENCES cliente(id_cliente),
    estado     VARCHAR(10) NOT NULL DEFAULT 'pendente'
               CHECK (estado IN ('pendente', 'pago', 'enviado', 'cancelado')),
    criado_em  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- O preço fica guardado no item (snapshot): alterar o preço do produto
-- no futuro não pode mudar o valor de pedidos antigos.
CREATE TABLE item_pedido (
    id_pedido      INT NOT NULL REFERENCES pedido(id_pedido) ON DELETE CASCADE,
    id_produto     INT NOT NULL REFERENCES produto(id_produto),
    quantidade     INT NOT NULL CHECK (quantidade > 0),
    preco_unitario NUMERIC(10,2) NOT NULL CHECK (preco_unitario > 0),
    PRIMARY KEY (id_pedido, id_produto)
);

CREATE INDEX idx_produto_categoria ON produto(id_categoria);
CREATE INDEX idx_pedido_cliente    ON pedido(id_cliente);
CREATE INDEX idx_pedido_criado_em  ON pedido(criado_em);
CREATE INDEX idx_item_produto      ON item_pedido(id_produto);

-- Total de cada pedido
CREATE VIEW vw_pedido_total AS
SELECT p.id_pedido,
       p.id_cliente,
       p.estado,
       p.criado_em,
       SUM(i.quantidade * i.preco_unitario) AS total
FROM pedido p
JOIN item_pedido i ON i.id_pedido = p.id_pedido
GROUP BY p.id_pedido;
