"""Testa a política N:1, o almoço, o OK preservado e o fim do dia no Terminal.

Roda sem janelas e sem os outros processos: python3 -m testes.teste_escalonamento
"""

import multiprocessing
import time

from clinica.comum import MEDICOS, PLANTONISTA, PRONTO, TERMINEI
from clinica.terminal import Paciente, Terminal


def criar_terminal(intervalo: float = 1000, n: int = 3):
    """Terminal com pipes de teste; devolve também a ponta do plantonista."""
    medicos = {nome: multiprocessing.Pipe()[0] for nome in MEDICOS}
    terminal_plantonista, plantonista = multiprocessing.Pipe()
    servidor = multiprocessing.Pipe()[0]
    terminal = Terminal(
        multiprocessing.Queue(), servidor, medicos, terminal_plantonista, intervalo, n
    )
    return terminal, plantonista


def escolher(terminal: Terminal, quantidade: int) -> list[str]:
    with terminal.mutex:
        return [terminal._escolher_nao_agendado().nome for _ in range(quantidade)]


def inserir(fila, prefixo: str, quantidade: int, prioritario: bool) -> None:
    for numero in range(1, quantidade + 1):
        fila.inserir(Paciente(f"{prefixo}{numero}", False, prioritario))


def testar_regra_geral() -> None:
    terminal, _ = criar_terminal()
    inserir(terminal.fila_prioritaria, "P", 5, True)
    inserir(terminal.fila_comum, "C", 3, False)
    ordem = escolher(terminal, 8)
    assert ordem == "P1 P2 P3 C1 P4 P5 C2 C3".split(), ordem
    print("regra geral 3:1 ...........", ordem)


def testar_excecao_1() -> None:
    """Sem prioritários, chama comuns; um prioritário que chega reinicia o ciclo."""
    terminal, _ = criar_terminal()
    inserir(terminal.fila_comum, "C", 3, False)
    ordem = escolher(terminal, 2)
    inserir(terminal.fila_prioritaria, "P", 4, True)
    ordem += escolher(terminal, 5)
    assert ordem == "C1 C2 P1 P2 P3 C3 P4".split(), ordem
    print("exceção 1 .................", ordem)


def testar_excecao_2() -> None:
    """Sem comuns, chama prioritários; um comum que chega espera o fim do bloco."""
    terminal, _ = criar_terminal()
    inserir(terminal.fila_prioritaria, "P", 7, True)
    ordem = escolher(terminal, 4)
    terminal.fila_comum.inserir(Paciente("C1", False))
    ordem += escolher(terminal, 4)
    assert ordem == "P1 P2 P3 P4 P5 P6 C1 P7".split(), ordem
    print("exceção 2 .................", ordem)


def mudar_hora(terminal: Terminal, contador: int) -> None:
    with terminal.mudanca:
        terminal.contador = contador
        terminal.mudanca.notify_all()


def testar_almoco_e_ok_preservado() -> None:
    terminal, plantonista = criar_terminal()
    terminal.iniciar()
    terminal.registrar_chegada("Zeca", agendado=False, prioritario=False)
    time.sleep(0.2)
    mudar_hora(terminal, 4)  # almoço
    plantonista.send(PRONTO)
    time.sleep(0.3)
    assert not plantonista.poll(), "chamou paciente durante o almoço"
    mudar_hora(terminal, 6)  # fim do almoço
    assert plantonista.poll(1) and plantonista.recv() == "Zeca"
    print("plantonista bloqueado no almoço: OK")

    plantonista.send(TERMINEI)
    plantonista.send(PRONTO)  # pronto sem ninguém na fila: o OK fica guardado
    time.sleep(0.2)
    terminal.registrar_chegada("Wilma", agendado=False, prioritario=False)
    assert plantonista.poll(1) and plantonista.recv() == "Wilma"
    print("OK do plantonista preservado: OK")

    plantonista.close()
    time.sleep(0.3)
    with terminal.mutex:
        assert terminal.em_atendimento[PLANTONISTA] is None
    print("Front End fechado tratado: OK")


def testar_fim_do_dia() -> None:
    terminal, _ = criar_terminal(intervalo=0.2)
    with terminal.mutex:
        terminal.contador = 9
        terminal.fila_comum.inserir(Paciente("Resto", False))
        terminal.vagas_plantonista["manhã"] = 0
    terminal.iniciar()
    time.sleep(0.3)  # um tique: 18:00
    with terminal.mutex:
        assert terminal.contador == 10 and terminal.fila_comum.vazia()
    time.sleep(0.2)  # outro tique: reinicialização
    with terminal.mutex:
        assert terminal.contador == 0
        assert terminal.vagas_plantonista["manhã"] == 4
        assert terminal.prioritarios_restantes == 3
    print("descarte às 18h e reinício: OK")


if __name__ == "__main__":
    testar_regra_geral()
    testar_excecao_1()
    testar_excecao_2()
    testar_almoco_e_ok_preservado()
    testar_fim_do_dia()
