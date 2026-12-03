"""Definições compartilhadas pelos cinco programas do sistema."""

from __future__ import annotations

import threading

# Corpo clínico agendado (Seção 2, item 11): cinco médicos.
MEDICOS = ("Dr. Alves", "Dra. Borges", "Dr. Cardoso", "Dra. Duarte", "Dr. Esteves")
PLANTONISTA = "Plantonista"

# Contador de Tempo (Seção 4): cada unidade é 1 hora; 0 = 08:00 ... 10 = 18:00.
INICIO_DO_ALMOCO = 4  # 12:00
FIM_DO_ALMOCO = 6  # 14:00
FECHAMENTO_DA_RECEPCAO = 9  # 17:00: nenhuma nova chegada a partir daqui.
FIM_DO_EXPEDIENTE = 10  # 18:00: fim do dia; no tique seguinte o dia reinicia.
VAGAS_DO_PLANTONISTA_POR_TURNO = 4
HORARIOS_DE_CONSULTA = (0, 1, 2, 3, 6, 7, 8, 9)  # 08–11h e 14–17h.

# Protocolo entre os Front Ends (médicos e plantonista) e o Terminal.
PRONTO = "pronto"  # "estou livre: envie o próximo paciente"
TERMINEI = "terminei"  # "terminei o atendimento anterior"


def formatar_horario(contador: int) -> str:
    """Converte o Contador de Tempo no horário da clínica (0 -> '08:00')."""
    return f"{8 + contador:02d}:00"


def turno(contador: int) -> str | None:
    """Turno de trabalho: 'manhã' (0–3), 'tarde' (6–9) ou None (almoço/fim do dia)."""
    if 0 <= contador < INICIO_DO_ALMOCO:
        return "manhã"
    if FIM_DO_ALMOCO <= contador < FIM_DO_EXPEDIENTE:
        return "tarde"
    return None


def recepcao_aberta(contador: int) -> bool:
    """Chegadas só são admitidas dentro de um turno e antes das 17:00."""
    return turno(contador) is not None and contador < FECHAMENTO_DA_RECEPCAO


class Registro:
    """Mensagens de log escritas por várias threads e exibidas pela janela.

    O tkinter só pode ser usado pela thread da interface. As demais threads
    apenas acrescentam mensagens aqui (com exclusão mútua) e a janela as
    busca periodicamente. Cada mensagem também vai para o terminal (stdout)
    com o nome da thread, servindo de evidência para os testes.
    """

    def __init__(self, origem: str) -> None:
        self._origem = origem
        self._mutex = threading.Lock()
        self._mensagens: list[str] = []

    def adicionar(self, mensagem: str) -> None:
        with self._mutex:
            self._mensagens.append(mensagem)
        thread = threading.current_thread().name
        print(f"[{self._origem} | {thread}] {mensagem}", flush=True)

    def mensagens_a_partir_de(self, inicio: int) -> list[str]:
        with self._mutex:
            return self._mensagens[inicio:]
