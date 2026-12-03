"""Programa Terminal (Seção 5.3): recebe pacientes, mantém as filas e o Contador de Tempo.

Threads deste processo:
- Thread Contador de Tempo: incrementa o contador e avisa as mudanças de hora;
- Thread Atendimento de Chegada: consulta o Servidor e insere pacientes nas filas;
- Thread de Controle da Fila de Agendados: uma por médico, atende o OK daquele médico;
- Thread de Controle das Filas de Não Agendados: atende o OK do plantonista;
- thread principal do processo: janela (tkinter).

Sincronização:
- `mutex` protege contador, dia, vagas, contador de prioritários, pacientes
  admitidos e atendimentos em andamento;
- `mudanca` (variável de condição sobre o mesmo mutex) avisa que o contador
  mudou ou que um paciente entrou numa fila, acordando quem espera por isso.
  O código usa `with self.mudanca` onde há wait/notify e `with self.mutex`
  nos demais casos (é o mesmo lock);
- cada Fila tem seu próprio mutex e semáforo (ver fila.py). Toda inserção,
  retirada e esvaziamento das filas de pacientes ocorre com `mutex` adquirido;
  por isso, depois de verificar `not fila.vazia()` sob o `mutex`,
  `fila.retirar()` nunca bloqueia.

Ordem de travamento: `mutex` do Terminal -> mutex interno de uma Fila ->
mutex do Registro. Nenhuma thread espera por IPC segurando o `mutex`.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import date
from multiprocessing.connection import Connection
from multiprocessing.queues import Queue

from clinica.comum import (
    FECHAMENTO_DA_RECEPCAO,
    FIM_DO_ALMOCO,
    FIM_DO_EXPEDIENTE,
    INICIO_DO_ALMOCO,
    MEDICOS,
    PLANTONISTA,
    PRONTO,
    TERMINEI,
    VAGAS_DO_PLANTONISTA_POR_TURNO,
    Registro,
    formatar_horario,
    recepcao_aberta,
    turno,
)
from clinica.fila import Fila
from clinica.janela_terminal import abrir_janela

AVISOS_DE_HORA = {
    INICIO_DO_ALMOCO: "Almoço: a clínica fecha até as 14:00.",
    FIM_DO_ALMOCO: "Fim do almoço: começa o turno da tarde.",
    FECHAMENTO_DA_RECEPCAO: "Recepção fechada: só são atendidos os pacientes já nas filas.",
    FIM_DO_EXPEDIENTE: "Fim do expediente.",
}


@dataclass
class Paciente:
    nome: str
    agendado: bool
    prioritario: bool = False  # só para não agendados
    horario: int = 0  # Contador de Tempo da consulta; preenchido após consultar o Servidor


class Terminal:
    def __init__(
        self,
        pedidos_servidor: Queue,
        conexao_servidor: Connection,
        conexoes_medicos: dict[str, Connection],
        conexao_plantonista: Connection,
        intervalo: float,
        proporcao_n: int,
    ) -> None:
        self._pedidos_servidor = pedidos_servidor
        self._conexao_servidor = conexao_servidor
        self._conexoes_medicos = conexoes_medicos
        self._conexao_plantonista = conexao_plantonista
        self._intervalo = intervalo
        self._n = proporcao_n
        self.registro = Registro("Terminal")

        # Recursos compartilhados protegidos por `mutex`.
        self.mutex = threading.Lock()
        self.mudanca = threading.Condition(self.mutex)
        self.contador = 0
        self.dia: date
        self.vagas_plantonista: dict[str, int]
        self.prioritarios_restantes: int
        self.agendados_admitidos: set[str]  # nomes que já chegaram hoje
        self._preparar_novo_dia()  # define os quatro atributos acima
        self.em_atendimento: dict[str, str | None] = {
            nome: None for nome in (*MEDICOS, PLANTONISTA)
        }

        # Multilista local: médico -> pacientes agendados que já chegaram,
        # ordenados pelo horário da consulta.
        self.filas_agendados: dict[str, Fila[Paciente]] = {
            nome: Fila(chave=lambda paciente: paciente.horario) for nome in MEDICOS
        }
        self.fila_prioritaria: Fila[Paciente] = Fila()
        self.fila_comum: Fila[Paciente] = Fila()
        # Chegadas registradas na janela, aguardando a Thread Atendimento de Chegada.
        self.chegadas: Fila[Paciente] = Fila()

    def iniciar(self) -> None:
        threads = [
            threading.Thread(target=self._contar_tempo, name="contador-de-tempo"),
            threading.Thread(target=self._atender_chegadas, name="atendimento-de-chegada"),
            threading.Thread(
                target=self._controlar_filas_nao_agendados, name="controle-nao-agendados"
            ),
        ]
        for medico in MEDICOS:
            threads.append(
                threading.Thread(
                    target=self._controlar_fila_agendados,
                    args=(medico,),
                    name=f"controle-agendados-{medico}",
                )
            )
        with self.mutex:
            self._registrar("Dia iniciado. Clínica aberta.")
        for thread in threads:
            thread.daemon = True  # terminam junto com a janela
            thread.start()

    def registrar_chegada(self, nome: str, agendado: bool, prioritario: bool) -> None:
        """Chamado pela janela: entrega a chegada à Thread Atendimento de Chegada."""
        self.chegadas.inserir(Paciente(nome, agendado, prioritario))

    def obter_painel(self) -> dict:
        """Cópia consistente do estado, para a janela exibir."""
        with self.mutex:
            return {
                "contador": self.contador,
                "filas_agendados": {m: f.copiar() for m, f in self.filas_agendados.items()},
                "prioritaria": self.fila_prioritaria.copiar(),
                "comum": self.fila_comum.copiar(),
                "vagas": dict(self.vagas_plantonista),
                "prioritarios_restantes": self.prioritarios_restantes,
                "em_atendimento": dict(self.em_atendimento),
            }

    # ------------------------------------------------------------------
    # Thread Contador de Tempo
    # ------------------------------------------------------------------

    def _contar_tempo(self) -> None:
        while True:
            time.sleep(self._intervalo)
            with self.mudanca:
                if self.contador == FIM_DO_EXPEDIENTE:
                    self.contador = 0
                    self._preparar_novo_dia()
                    self._registrar("Dia reinicializado: o Contador de Tempo voltou a 0.")
                else:
                    self.contador += 1
                    aviso = AVISOS_DE_HORA.get(self.contador, "")
                    self._registrar(f"Contador de Tempo = {self.contador}. {aviso}".strip())
                    if self.contador == FIM_DO_EXPEDIENTE:
                        self._descartar_pacientes_em_espera()
                self.mudanca.notify_all()  # sinaliza a mudança de hora

    def _descartar_pacientes_em_espera(self) -> None:
        """No fim do expediente, quem ainda espera não será atendido.

        Chamar com `mutex` adquirido.
        """
        for fila in (*self.filas_agendados.values(), self.fila_prioritaria, self.fila_comum):
            for paciente in fila.esvaziar():
                self._registrar(f"{paciente.nome} não foi atendido(a) até o fim do expediente.")

    def _preparar_novo_dia(self) -> None:
        """Valores do início do dia. Chamar com `mutex` adquirido (ou no __init__)."""
        self.dia = date.today()
        self.vagas_plantonista = {
            "manhã": VAGAS_DO_PLANTONISTA_POR_TURNO,
            "tarde": VAGAS_DO_PLANTONISTA_POR_TURNO,
        }
        self.prioritarios_restantes = self._n
        self.agendados_admitidos = set()

    # ------------------------------------------------------------------
    # Thread Atendimento de Chegada
    # ------------------------------------------------------------------

    def _atender_chegadas(self) -> None:
        while True:
            paciente = self.chegadas.retirar()  # dorme no semáforo até alguém chegar
            if paciente.agendado:
                self._admitir_agendado(paciente)
            else:
                self._admitir_nao_agendado(paciente)

    def _admitir_agendado(self, paciente: Paciente) -> None:
        with self.mutex:
            dia = self.dia
        # Pergunta ao Servidor (X, D) sem segurar o mutex: a resposta pode demorar.
        self._pedidos_servidor.put(
            {"tipo": "consultar", "cliente": "terminal", "paciente": paciente.nome, "dia": dia}
        )
        try:
            consulta = self._conexao_servidor.recv()["consulta"]  # (médico, horário) ou None
        except (EOFError, OSError):
            with self.mutex:
                self._registrar(f"{paciente.nome}: o Servidor não respondeu.")
            return

        with self.mudanca:
            if not recepcao_aberta(self.contador):
                self._registrar(f"{paciente.nome}: chegada recusada, a recepção está fechada.")
                return
            if consulta is None:
                self._registrar(f"{paciente.nome} não tem horário agendado para hoje.")
                return
            medico, horario = consulta
            if horario < self.contador:  # sem tolerância de atraso
                self._registrar(
                    f"{paciente.nome} não tem horário agendado para hoje "
                    f"(a consulta das {formatar_horario(horario)} já passou)."
                )
                return
            if paciente.nome.casefold() in self.agendados_admitidos:
                self._registrar(f"{paciente.nome} já registrou a chegada hoje.")
                return
            self.agendados_admitidos.add(paciente.nome.casefold())
            paciente.horario = horario
            self.filas_agendados[medico].inserir(paciente)
            self._registrar(
                f"{paciente.nome} entrou na fila de {medico} "
                f"(consulta às {formatar_horario(horario)})."
            )
            self.mudanca.notify_all()

    def _admitir_nao_agendado(self, paciente: Paciente) -> None:
        with self.mudanca:
            turno_atual = turno(self.contador)
            if turno_atual is None or not recepcao_aberta(self.contador):
                self._registrar(f"{paciente.nome}: chegada recusada, a recepção está fechada.")
                return
            if self.vagas_plantonista[turno_atual] == 0:
                self._registrar(
                    f"{paciente.nome}: não há mais atendimentos sem agendamento "
                    f"no turno da {turno_atual}."
                )
                return
            if paciente.prioritario:
                self.fila_prioritaria.inserir(paciente)
                tipo = "prioritária"
            else:
                self.fila_comum.inserir(paciente)
                tipo = "comum"
            self.vagas_plantonista[turno_atual] -= 1
            self._registrar(f"{paciente.nome} entrou na fila {tipo} do plantonista.")
            self.mudanca.notify_all()

    # ------------------------------------------------------------------
    # Thread de Controle da Fila de Agendados (uma por médico)
    # ------------------------------------------------------------------

    def _controlar_fila_agendados(self, medico: str) -> None:
        conexao = self._conexoes_medicos[medico]
        fila = self.filas_agendados[medico]
        while self._aguardar_pronto(conexao, medico):
            # O OK já foi recebido e fica "guardado" nesta espera: não se perde,
            # e o médico é atendido assim que houver paciente no expediente.
            with self.mudanca:
                while turno(self.contador) is None or fila.vazia():
                    self.mudanca.wait()
                # Não bloqueia (ver docstring do módulo). A cabeça é o menor
                # horário entre os pacientes que já chegaram.
                paciente = fila.retirar()
                self._iniciar_atendimento(medico, paciente)
            if not self._enviar_paciente(conexao, medico, paciente.nome):
                return

    # ------------------------------------------------------------------
    # Thread de Controle das Filas de Não Agendados
    # ------------------------------------------------------------------

    def _controlar_filas_nao_agendados(self) -> None:
        conexao = self._conexao_plantonista
        while self._aguardar_pronto(conexao, PLANTONISTA):
            # Fora do turno (almoço/fim do dia) o plantonista fica bloqueado aqui.
            with self.mudanca:
                while turno(self.contador) is None or (
                    self.fila_prioritaria.vazia() and self.fila_comum.vazia()
                ):
                    self.mudanca.wait()
                paciente = self._escolher_nao_agendado()
                self._iniciar_atendimento(PLANTONISTA, paciente)
            if not self._enviar_paciente(conexao, PLANTONISTA, paciente.nome):
                return

    def _escolher_nao_agendado(self) -> Paciente:
        """Múltiplas Filas com Alternância Proporcional (Seção 5.3.2.4).

        Chamar com `mutex` adquirido e com ao menos uma fila não vazia
        (assim nenhum `retirar()` abaixo bloqueia).
        """
        if self.fila_prioritaria.vazia():
            # Exceção 1: só há comuns. Chama-os em sequência; um prioritário
            # que chegar será o próximo, começando um ciclo completo de N.
            self.prioritarios_restantes = self._n
            return self.fila_comum.retirar()
        if self.prioritarios_restantes == 0 and not self.fila_comum.vazia():
            # Regra geral: após N prioritários, um comum.
            self.prioritarios_restantes = self._n
            return self.fila_comum.retirar()
        if self.prioritarios_restantes == 0:
            # Exceção 2: não há comuns; começa outro bloco de N prioritários.
            self.prioritarios_restantes = self._n
        self.prioritarios_restantes -= 1
        return self.fila_prioritaria.retirar()

    # ------------------------------------------------------------------
    # Auxiliares
    # ------------------------------------------------------------------

    def _aguardar_pronto(self, conexao: Connection, profissional: str) -> bool:
        """Espera o próximo PRONTO do Front End, tratando os avisos de TERMINEI.

        `profissional` é um médico ou o plantonista. Devolve False se o Front
        End foi fechado.
        """
        try:
            while True:
                mensagem = conexao.recv()
                if mensagem == PRONTO:
                    return True
                if mensagem == TERMINEI:
                    with self.mutex:
                        paciente = self.em_atendimento[profissional]
                        self.em_atendimento[profissional] = None
                        self._registrar(f"{profissional} terminou o atendimento de {paciente}.")
        except (EOFError, OSError):
            self._front_end_fechado(profissional)
            return False

    def _enviar_paciente(self, conexao: Connection, profissional: str, paciente: str) -> bool:
        """Envia o nome ao Front End. Devolve False se o Front End foi fechado."""
        try:
            conexao.send(paciente)
            return True
        except OSError:
            self._front_end_fechado(profissional, paciente)
            return False

    def _front_end_fechado(self, profissional: str, paciente: str | None = None) -> None:
        with self.mutex:
            self.em_atendimento[profissional] = None
            self._registrar(f"O Front End de {profissional} foi fechado.")
            if paciente is not None:
                self._registrar(f"{paciente} não será atendido(a).")

    def _iniciar_atendimento(self, profissional: str, paciente: Paciente) -> None:
        """Chamar com `mutex` adquirido."""
        self.em_atendimento[profissional] = paciente.nome
        self._registrar(f"{profissional} chamou {paciente.nome}.")

    def _registrar(self, mensagem: str) -> None:
        """Registra com o horário da clínica. Chamar com `mutex` adquirido."""
        self.registro.adicionar(f"[{formatar_horario(self.contador)}] {mensagem}")


def executar_terminal(
    pedidos_servidor: Queue,
    conexao_servidor: Connection,
    conexoes_medicos: dict[str, Connection],
    conexao_plantonista: Connection,
    intervalo: float,
    proporcao_n: int,
) -> None:
    """Ponto de entrada do processo Terminal."""
    terminal = Terminal(
        pedidos_servidor,
        conexao_servidor,
        conexoes_medicos,
        conexao_plantonista,
        intervalo,
        proporcao_n,
    )
    terminal.iniciar()
    abrir_janela(terminal)
