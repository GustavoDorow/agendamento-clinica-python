"""Programa Front End do Plantonista (Seção 5.5): um único processo.

Mesmo ciclo do Front End dos Médicos (ver medico.py), mas conversando com a
Thread de Controle das Filas de Não Agendados do Terminal.
"""

from __future__ import annotations

from multiprocessing.connection import Connection

from clinica.comum import PLANTONISTA
from clinica.medico import executar_front_end


def executar_plantonista(conexao: Connection, intervalo: float) -> None:
    """Ponto de entrada: cada consulta dura 1 hora simulada (1 tique)."""
    executar_front_end(PLANTONISTA, conexao, lambda: intervalo)
