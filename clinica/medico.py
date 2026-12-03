"""Programa Front End dos Médicos (Seção 5.4): um processo por médico agendado.

Protocolo com a Thread de Controle da Fila de Agendados do Terminal:
  médico -> PRONTO      (pede paciente)
  Terminal -> nome      (paciente a ser atendido)
  médico -> TERMINEI    (terminou o atendimento) e, em seguida, PRONTO de novo.
"""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from multiprocessing.connection import Connection

from clinica.comum import PRONTO, TERMINEI, Registro
from clinica.janelas import abrir_janela_de_registro


def executar_front_end(
    titulo: str, conexao: Connection, duracao_da_consulta: Callable[[], float]
) -> None:
    """Janela + Thread de Atendimento, que repete o ciclo pronto/atende/terminei."""
    registro = Registro(titulo)

    def atender_pacientes() -> None:
        try:
            while True:
                conexao.send(PRONTO)
                registro.adicionar("Pronto: aguardando o próximo paciente.")
                paciente = conexao.recv()
                duracao = duracao_da_consulta()
                registro.adicionar(f"Atendendo {paciente} ({duracao:.1f} s).")
                time.sleep(duracao)  # atendimento simulado por atraso
                conexao.send(TERMINEI)
                registro.adicionar(f"Terminou o atendimento de {paciente}.")
        except (EOFError, OSError):
            registro.adicionar("Conexão com o Terminal encerrada.")

    threading.Thread(target=atender_pacientes, name="atendimento", daemon=True).start()
    abrir_janela_de_registro(titulo, registro)


def executar_medico(nome: str, conexao: Connection, intervalo: float) -> None:
    """Ponto de entrada: a consulta dura menos que 1 tique do Contador de Tempo."""
    executar_front_end(nome, conexao, lambda: random.uniform(0.6, 0.9) * intervalo)
