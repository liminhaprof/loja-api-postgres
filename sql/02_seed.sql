-- Dados de exemplo (fictícios e reproduzíveis)
SELECT setseed(0.42);

INSERT INTO categoria (nome) VALUES
 ('Computadores'), ('Telemóveis'), ('Áudio'), ('Casa Inteligente'), ('Acessórios');

INSERT INTO produto (sku, nome, preco, stock, id_categoria) VALUES
 ('PC-001', 'Portátil Pro 14"',        1299.00, 500, 1),
 ('PC-002', 'Portátil Air 13"',         999.00, 500, 1),
 ('PC-003', 'Mini PC Compacto',         499.00, 500, 1),
 ('PC-004', 'Monitor 27" 4K',           389.90, 500, 1),
 ('TM-001', 'Smartphone X Max',         899.00, 500, 2),
 ('TM-002', 'Smartphone Lite',          299.00, 500, 2),
 ('TM-003', 'Tablet 11"',               449.00, 500, 2),
 ('TM-004', 'Smartwatch Sport',         199.90, 500, 2),
 ('AU-001', 'Auscultadores sem fios',   249.00, 500, 3),
 ('AU-002', 'Auriculares True Wireless',129.00, 500, 3),
 ('AU-003', 'Coluna Bluetooth',          79.90, 500, 3),
 ('AU-004', 'Barra de som',             299.00, 500, 3),
 ('CI-001', 'Lâmpada inteligente',       14.90, 500, 4),
 ('CI-002', 'Câmara de segurança',       59.90, 500, 4),
 ('CI-003', 'Termóstato inteligente',   129.00, 500, 4),
 ('CI-004', 'Tomada inteligente',        19.90, 500, 4),
 ('AC-001', 'Cabo USB-C 2m',              9.90, 500, 5),
 ('AC-002', 'Carregador rápido 65W',     34.90, 500, 5),
 ('AC-003', 'Rato sem fios',             24.90, 500, 5),
 ('AC-004', 'Teclado mecânico',          89.90, 500, 5);

-- 200 clientes
INSERT INTO cliente (nome, email, cidade, criado_em)
SELECT 'Cliente ' || g,
       'cliente' || g || '@exemplo.pt',
       (ARRAY['Lisboa','Porto','Braga','Coimbra','Faro','Aveiro','Viseu','Chaves'])[1 + (g % 8)],
       now() - (random() * 400) * INTERVAL '1 day'
FROM generate_series(1, 200) AS g;

-- 2000 pedidos nos últimos 12 meses (mais vendas em novembro/dezembro)
INSERT INTO pedido (id_cliente, estado, criado_em)
SELECT 1 + floor(random() * 200)::int,
       (ARRAY['pago','pago','pago','enviado','enviado','enviado','cancelado','pendente'])
           [1 + floor(random() * 8)::int],
       date_trunc('day', now()) - (power(random(), 1.3) * 365) * INTERVAL '1 day'
FROM generate_series(1, 2000);

-- 1 a 4 produtos por pedido
INSERT INTO item_pedido (id_pedido, id_produto, quantidade, preco_unitario)
SELECT ped.id_pedido, pr.id_produto, 1 + floor(random() * 3)::int, pr.preco
FROM pedido ped
CROSS JOIN LATERAL (
    SELECT id_produto, preco
    FROM produto
    WHERE ped.id_pedido IS NOT NULL      -- força a avaliação por pedido
    ORDER BY random()
    LIMIT 1 + (ped.id_pedido % 4)
) pr;

ANALYZE;
