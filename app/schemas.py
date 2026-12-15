"""Modelos de entrada e saída da API (validação com Pydantic).

Os valores monetários saem como números (float) para facilitar a leitura da API.
Na base de dados ficam sempre em NUMERIC, sem perda de precisão.
"""
from datetime import date, datetime

from pydantic import BaseModel, Field, model_validator


class ProdutoOut(BaseModel):
    id_produto: int
    sku: str
    nome: str
    preco: float
    stock: int
    categoria: str


class ItemIn(BaseModel):
    id_produto: int
    quantidade: int = Field(gt=0, le=100)


class PedidoIn(BaseModel):
    id_cliente: int
    itens: list[ItemIn] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def sem_produtos_repetidos(self):
        ids = [i.id_produto for i in self.itens]
        if len(ids) != len(set(ids)):
            raise ValueError("O mesmo produto aparece mais do que uma vez no pedido")
        return self


class ItemOut(BaseModel):
    id_produto: int
    nome: str
    quantidade: int
    preco_unitario: float
    subtotal: float


class PedidoOut(BaseModel):
    id_pedido: int
    id_cliente: int
    estado: str
    criado_em: datetime
    total: float
    itens: list[ItemOut]


class VendaMensal(BaseModel):
    mes: date
    pedidos: int
    receita: float
    crescimento_pct: float | None
    receita_acumulada: float


class TopProduto(BaseModel):
    categoria: str
    posicao: int
    produto: str
    unidades: int
    receita: float


class SegmentoClientes(BaseModel):
    quartil: int
    clientes: int
    gasto_medio: float
    receita: float
    pct_receita: float
