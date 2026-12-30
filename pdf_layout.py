"""Modelo de layout A4 para o gerador de PDF artesanal."""
from dataclasses import dataclass


@dataclass(frozen=True)
class LayoutA4:
    largura: float = 595.0
    altura: float = 842.0
    margem_esq: float = 50.0
    margem_dir: float = 50.0
    margem_topo: float = 60.0
    margem_base: float = 50.0
    fonte_tamanho: float = 9.5
    entrelinha: float = 13.0
    max_chars: int = 115
    linhas_por_pagina: int = 38
    rodape: bool = True
    rodape_texto: str = "Relatório de monitoramento"


LAYOUT_PADRAO = LayoutA4()
