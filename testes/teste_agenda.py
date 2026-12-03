"""Testa a agenda do Servidor: busca, reserva, concorrência e persistência.

python3 -m testes.teste_agenda
"""

import os
import tempfile
import threading
from datetime import date, timedelta

from clinica.comum import MEDICOS
from clinica.servidor import Agenda, criar_agenda_de_exemplo


def main() -> None:
    caminho = os.path.join(tempfile.mkdtemp(), "agenda.txt")
    criar_agenda_de_exemplo(caminho)
    agenda = Agenda(caminho)
    assert agenda.carregar() == 13
    hoje = date.today()

    assert agenda.buscar("ana", hoje) == (MEDICOS[0], 0)
    assert agenda.buscar("Mara", hoje) is None  # Mara é amanhã
    print("busca (X, D): OK")

    # Amanhã às 08:00 e 09:00 o Dr. Alves já tem consultas: o primeiro livre é 10:00.
    consulta = agenda.reservar_primeiro_horario_livre(MEDICOS[0], "Teste", hoje)
    assert consulta is not None
    assert (consulta.dia, consulta.horario) == (hoje + timedelta(days=1), 2)
    assert agenda.buscar("Teste", hoje + timedelta(days=1)) is None  # só reservada
    agenda.cancelar(MEDICOS[0], consulta)
    print("primeiro horário livre a partir de D + 1: OK")

    def pedir(numero: int) -> None:
        reservada = agenda.reservar_primeiro_horario_livre(MEDICOS[1], f"X{numero}", hoje)
        assert reservada is not None
        if numero % 2:
            agenda.confirmar(MEDICOS[1], reservada)
        else:
            agenda.cancelar(MEDICOS[1], reservada)

    threads = [threading.Thread(target=pedir, args=(numero,)) for numero in range(200)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    horarios = [(c.dia, c.horario) for c in agenda.medico(MEDICOS[1]).consultas]
    assert len(horarios) == len(set(horarios)), "horário atribuído a dois pacientes"
    assert horarios == sorted(horarios)
    assert len(horarios) == 2 + 100  # 2 do exemplo + 100 confirmadas
    print("200 pedidos simultâneos no mesmo médico, sem horário duplicado: OK")

    agenda.salvar()
    assert Agenda(caminho).carregar() == 13 + 100
    print("persistência e recarga do arquivo: OK")


if __name__ == "__main__":
    main()
