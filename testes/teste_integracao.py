"""Teste de integração: processos reais e pipes, com as janelas trocadas por esperas.

Secretária simulada (aceita uma proposta e recusa outra) e chegadas no Terminal.
python3 -m testes.teste_integracao
"""

import multiprocessing
import os
import tempfile
import time

from clinica.comum import MEDICOS


def rodar_servidor(pedidos, conexoes, caminho):
    from clinica import servidor

    servidor.abrir_janela_de_registro = lambda titulo, registro, encerrar: encerrar.wait()
    servidor.executar_servidor(pedidos, conexoes, caminho)


def rodar_medico(nome, conexao, intervalo):
    from clinica import medico

    medico.abrir_janela_de_registro = lambda *argumentos: time.sleep(30)
    medico.executar_medico(nome, conexao, intervalo)


def rodar_plantonista(conexao, intervalo):
    from clinica import medico, plantonista

    medico.abrir_janela_de_registro = lambda *argumentos: time.sleep(30)
    plantonista.executar_plantonista(conexao, intervalo)


def rodar_terminal(*argumentos):
    from clinica import terminal

    def chegadas(t):
        t.registrar_chegada("Ana", agendado=True, prioritario=False)
        t.registrar_chegada("ana", agendado=True, prioritario=False)  # repetida
        t.registrar_chegada("Bruno", agendado=True, prioritario=False)
        t.registrar_chegada("Zé", agendado=True, prioritario=False)  # sem consulta
        t.registrar_chegada("P1", agendado=False, prioritario=True)
        t.registrar_chegada("C1", agendado=False, prioritario=False)
        t.registrar_chegada("P2", agendado=False, prioritario=True)
        time.sleep(4)

    terminal.abrir_janela = chegadas
    terminal.executar_terminal(*argumentos)


def main() -> None:
    from clinica.servidor import criar_agenda_de_exemplo

    caminho = os.path.join(tempfile.mkdtemp(), "agenda.txt")
    criar_agenda_de_exemplo(caminho)
    contexto = multiprocessing.get_context("spawn")
    pedidos = contexto.Queue()
    servidor_terminal, terminal_servidor = contexto.Pipe()
    servidor_secretaria, secretaria = contexto.Pipe()
    terminal_medicos, medicos = {}, {}
    for nome in MEDICOS:
        terminal_medicos[nome], medicos[nome] = contexto.Pipe()
    terminal_plantonista, plantonista = contexto.Pipe()

    conexoes = {"terminal": servidor_terminal, "secretaria-1": servidor_secretaria}
    servidor = contexto.Process(target=rodar_servidor, args=(pedidos, conexoes, caminho))
    terminal = contexto.Process(
        target=rodar_terminal,
        args=(pedidos, terminal_servidor, terminal_medicos, terminal_plantonista, 1.0, 3),
    )
    front_ends = [
        contexto.Process(target=rodar_medico, args=(nome, medicos[nome], 1.0), daemon=True)
        for nome in MEDICOS
    ]
    front_ends.append(
        contexto.Process(target=rodar_plantonista, args=(plantonista, 1.0), daemon=True)
    )
    for processo in (servidor, terminal, *front_ends):
        processo.start()

    for paciente, aceita in (("Novo", True), ("Outro", False)):
        pedidos.put(
            {
                "tipo": "agendar",
                "cliente": "secretaria-1",
                "paciente": paciente,
                "medico": MEDICOS[0],
            }
        )
        print("proposta:", secretaria.recv())
        secretaria.send(aceita)
        print("confirmação final:", secretaria.recv())

    terminal.join()
    pedidos.put(None)
    servidor.join(5)
    assert not servidor.is_alive()
    with open(caminho, encoding="utf-8") as arquivo:
        gravadas = [linha.strip() for linha in arquivo if "Novo" in linha or "Outro" in linha]
    assert len(gravadas) == 1 and "Novo" in gravadas[0], gravadas
    print("agenda gravada:", gravadas)


if __name__ == "__main__":
    main()
