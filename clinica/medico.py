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
    registro = Registro(titulo)

    def atender_pacientes() -> None:
        try:
            while True:
                conexao.send(PRONTO)
                registro.adicionar("Pronto: aguardando o próximo paciente.")
                paciente = conexao.recv()
                duracao = duracao_da_consulta()
                registro.adicionar(f"Atendendo {paciente} ({duracao:.1f} s).")
                time.sleep(duracao)
                conexao.send(TERMINEI)
                registro.adicionar(f"Terminou o atendimento de {paciente}.")
        except (EOFError, OSError):
            registro.adicionar("Conexão com o Terminal encerrada.")

    threading.Thread(target=atender_pacientes, name="atendimento", daemon=True).start()
    abrir_janela_de_registro(titulo, registro)


def executar_medico(nome: str, conexao: Connection, intervalo: float) -> None:
    executar_front_end(nome, conexao, lambda: random.uniform(0.6, 0.9) * intervalo)
