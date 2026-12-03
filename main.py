"""Inicia o sistema: cria os canais de comunicação e um processo por instância de programa.

Processos: 1 Servidor, N Secretárias (mínimo 3), 1 Terminal,
5 Front Ends de médico e 1 Front End do plantonista.

Canais (multiprocessing):
- `pedidos` (Queue): Secretárias e Terminal -> Servidor;
- um Pipe por cliente do Servidor, para as respostas daquele cliente;
- um Pipe por médico e um para o plantonista, ligando cada Front End ao Terminal.

O sistema funciona enquanto a janela do Terminal estiver aberta.
"""

from __future__ import annotations

import argparse
import multiprocessing
import os
import re

from clinica.comum import MEDICOS
from clinica.janelas import VARIAVEL_DA_TELA
from clinica.medico import executar_medico
from clinica.plantonista import executar_plantonista
from clinica.secretaria import executar_secretaria
from clinica.servidor import criar_agenda_de_exemplo, executar_servidor
from clinica.terminal import executar_terminal

ARQUIVO_DA_AGENDA = "agenda.txt"


def ler_argumentos() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sistema de Agendamento e Atendimento em Clínica")
    parser.add_argument(
        "--intervalo",
        type=float,
        default=5.0,
        help="segundos reais por hora do Contador de Tempo (padrão: 5)",
    )
    parser.add_argument(
        "--n",
        type=int,
        default=3,
        help="proporção N:1 entre prioritários e comuns (padrão: 3)",
    )
    parser.add_argument(
        "--secretarias",
        type=int,
        default=3,
        help="quantidade de secretárias, no mínimo 3 (padrão: 3)",
    )
    parser.add_argument(
        "--tela",
        help="tamanho da tela para a grade de janelas, ex.: 1920x1080 "
        "(padrão: o informado pelo sistema; use com vários monitores)",
    )
    parser.add_argument(
        "--nova-agenda",
        action="store_true",
        help=f"recria {ARQUIVO_DA_AGENDA} com consultas de exemplo para hoje",
    )
    argumentos = parser.parse_args()
    if argumentos.intervalo <= 0:
        parser.error("--intervalo deve ser positivo")
    if argumentos.n < 1:
        parser.error("--n deve ser pelo menos 1")
    if argumentos.secretarias < 3:
        parser.error("são necessárias pelo menos 3 secretárias")
    if argumentos.tela and not re.fullmatch(r"\d+x\d+", argumentos.tela):
        parser.error("--tela deve ter o formato LARGURAxALTURA, ex.: 1920x1080")
    return argumentos


def main() -> None:
    argumentos = ler_argumentos()
    if argumentos.nova_agenda or not os.path.exists(ARQUIVO_DA_AGENDA):
        criar_agenda_de_exemplo(ARQUIVO_DA_AGENDA)

    if argumentos.tela:
        os.environ[VARIAVEL_DA_TELA] = argumentos.tela  # herdada pelos processos
    contexto = multiprocessing.get_context("spawn")  # igual em Linux e Windows
    pedidos = contexto.Queue()
    pontas_de_pipe = []

    def criar_pipe():
        ponta_a, ponta_b = contexto.Pipe()
        pontas_de_pipe.extend((ponta_a, ponta_b))
        return ponta_a, ponta_b

    conexoes_do_servidor = {}  # cliente -> ponta do Servidor
    processos = []

    conexoes_do_servidor["terminal"], terminal_servidor = criar_pipe()

    terminal_medicos = {}
    for nome in MEDICOS:
        terminal_medicos[nome], ponta_do_medico = criar_pipe()
        processos.append(
            contexto.Process(
                target=executar_medico, args=(nome, ponta_do_medico, argumentos.intervalo)
            )
        )
    terminal_plantonista, ponta_do_plantonista = criar_pipe()
    processos.append(
        contexto.Process(
            target=executar_plantonista, args=(ponta_do_plantonista, argumentos.intervalo)
        )
    )

    for numero in range(1, argumentos.secretarias + 1):
        cliente = f"secretaria-{numero}"
        conexoes_do_servidor[cliente], ponta_da_secretaria = criar_pipe()
        processos.append(
            contexto.Process(
                target=executar_secretaria, args=(numero, pedidos, ponta_da_secretaria)
            )
        )

    servidor = contexto.Process(
        target=executar_servidor, args=(pedidos, conexoes_do_servidor, ARQUIVO_DA_AGENDA)
    )
    terminal = contexto.Process(
        target=executar_terminal,
        args=(
            pedidos,
            terminal_servidor,
            terminal_medicos,
            terminal_plantonista,
            argumentos.intervalo,
            argumentos.n,
        ),
    )
    processos = [servidor, terminal, *processos]
    for processo in processos:
        processo.start()
    # Cada processo já tem suas pontas. Fechar as cópias do main.py faz com
    # que, se um programa for fechado, a outra ponta receba EOF.
    for ponta in pontas_de_pipe:
        ponta.close()

    try:
        terminal.join()
    except KeyboardInterrupt:
        pass
    pedidos.put(None)  # pede ao Servidor para gravar a agenda e fechar
    servidor.join(timeout=5)
    for processo in processos:
        if processo.is_alive():
            processo.terminate()


if __name__ == "__main__":
    main()
