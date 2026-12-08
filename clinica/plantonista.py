from __future__ import annotations

from multiprocessing.connection import Connection

from clinica.comum import PLANTONISTA
from clinica.medico import executar_front_end


def executar_plantonista(conexao: Connection, intervalo: float) -> None:
    executar_front_end(PLANTONISTA, conexao, lambda: intervalo)
