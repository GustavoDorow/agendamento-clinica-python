"""Programa Servidor (Seção 5.1): mantém a agenda dos 5 médicos para os próximos 3 meses.

Threads deste processo:
- Thread Principal (recepção): lê os pedidos e cria uma Thread Atendente por pedido;
- Threads Atendentes: tratam um pedido e terminam;
- Thread de Persistência: grava a agenda no arquivo periodicamente;
- thread da janela (a thread inicial do processo, exigida pelo tkinter).

Sincronização: cada médico tem seu próprio mutex, então pedidos para médicos
diferentes rodam em paralelo e pedidos para o mesmo médico são serializados.
Uma thread nunca segura dois mutexes de médico ao mesmo tempo. O horário
proposto à secretária fica reservado enquanto ela decide, para que nenhum
outro pedido receba o mesmo horário.

Ordem de travamento: mutex do arquivo -> mutex de um médico -> mutex do Registro.

Formato do arquivo (uma consulta por linha): médico;DDMMAAAA;contador;paciente
Exemplo: Dr. Alves;04122026;07;Maria  (07 = 15:00)
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from multiprocessing.connection import Connection
from multiprocessing.queues import Queue

from clinica.comum import HORARIOS_DE_CONSULTA, MEDICOS, Registro, formatar_horario
from clinica.janelas import abrir_janela_de_registro

DIAS_DE_AGENDA = 90  # "próximos 3 meses"
INTERVALO_DE_PERSISTENCIA = 5.0  # segundos reais entre gravações do arquivo


@dataclass(eq=False)  # eq=False: duas consultas só são "iguais" se forem o mesmo objeto
class Consulta:
    dia: date
    horario: int  # Contador de Tempo (0 = 08:00)
    paciente: str
    confirmada: bool = True  # False enquanto a secretária decide


class AgendaDoMedico:
    """Nó da lista principal da multilista: o médico e sua sub-lista de consultas."""

    def __init__(self, nome: str) -> None:
        self.nome = nome
        self.mutex = threading.Lock()
        self.consultas: list[Consulta] = []  # ordenada por (dia, horário)

    def inserir(self, consulta: Consulta) -> None:
        """Insere mantendo a ordem por dia/horário. Chamar com `mutex` adquirido."""
        posicao = 0
        while posicao < len(self.consultas) and (
            self.consultas[posicao].dia,
            self.consultas[posicao].horario,
        ) < (consulta.dia, consulta.horario):
            posicao += 1
        self.consultas.insert(posicao, consulta)


class Agenda:
    """Multilista: lista principal de médicos, cada um com sua sub-lista de consultas."""

    def __init__(self, caminho: str) -> None:
        self.caminho = caminho
        self.medicos = [AgendaDoMedico(nome) for nome in MEDICOS]
        self._mutex_arquivo = threading.Lock()

    def medico(self, nome: str) -> AgendaDoMedico:
        return next(medico for medico in self.medicos if medico.nome == nome)

    def carregar(self) -> int:
        """Lê o arquivo texto; devolve quantas consultas foram carregadas."""
        total = 0
        with open(self.caminho, encoding="utf-8") as arquivo:
            for linha in arquivo:
                linha = linha.strip()
                if not linha or linha.startswith("#"):
                    continue
                nome_medico, dia, horario, paciente = linha.split(";", 3)
                medico = self.medico(nome_medico)
                consulta = Consulta(datetime.strptime(dia, "%d%m%Y").date(), int(horario), paciente)
                with medico.mutex:
                    medico.inserir(consulta)
                total += 1
        return total

    def salvar(self) -> None:
        """Grava as consultas confirmadas (escrita atômica: arquivo temporário + rename)."""
        with self._mutex_arquivo:
            linhas = ["# médico;DDMMAAAA;contador;paciente\n"]
            for medico in self.medicos:  # um mutex de médico por vez
                with medico.mutex:
                    linhas.extend(
                        f"{medico.nome};{c.dia:%d%m%Y};{c.horario:02d};{c.paciente}\n"
                        for c in medico.consultas
                        if c.confirmada
                    )
            temporario = self.caminho + ".tmp"
            with open(temporario, "w", encoding="utf-8") as arquivo:
                arquivo.writelines(linhas)
            os.replace(temporario, self.caminho)

    def reservar_primeiro_horario_livre(
        self, nome_medico: str, paciente: str, hoje: date
    ) -> Consulta | None:
        """Reserva o primeiro horário livre do médico a partir de D + 1."""
        medico = self.medico(nome_medico)
        with medico.mutex:
            ocupados = {(c.dia, c.horario) for c in medico.consultas}
            for dias in range(1, DIAS_DE_AGENDA + 1):
                dia = hoje + timedelta(days=dias)
                for horario in HORARIOS_DE_CONSULTA:
                    if (dia, horario) not in ocupados:
                        consulta = Consulta(dia, horario, paciente, confirmada=False)
                        medico.inserir(consulta)
                        return consulta
        return None

    def confirmar(self, nome_medico: str, consulta: Consulta) -> None:
        medico = self.medico(nome_medico)
        with medico.mutex:
            consulta.confirmada = True

    def cancelar(self, nome_medico: str, consulta: Consulta) -> None:
        medico = self.medico(nome_medico)
        with medico.mutex:
            medico.consultas.remove(consulta)

    def buscar(self, paciente: str, dia: date) -> tuple[str, int] | None:
        """Procura em todas as sub-listas o médico que atende `paciente` no `dia`."""
        for medico in self.medicos:  # um mutex de médico por vez
            with medico.mutex:
                for consulta in medico.consultas:
                    if (
                        consulta.confirmada
                        and consulta.dia == dia
                        and consulta.paciente.casefold() == paciente.casefold()
                    ):
                        return medico.nome, consulta.horario
        return None


class Servidor:
    def __init__(
        self, pedidos: Queue, conexoes: dict[str, Connection], caminho_agenda: str
    ) -> None:
        self._pedidos = pedidos
        self._conexoes = conexoes  # cliente -> pipe exclusivo daquele cliente
        self.agenda = Agenda(caminho_agenda)
        self.registro = Registro("Servidor")
        self.encerrar = threading.Event()

    def iniciar(self) -> None:
        total = self.agenda.carregar()
        self.registro.adicionar(f"Agenda carregada de {self.agenda.caminho}: {total} consultas.")
        threading.Thread(target=self._receber_pedidos, name="principal", daemon=True).start()
        threading.Thread(target=self._persistir, name="persistencia", daemon=True).start()

    def _receber_pedidos(self) -> None:
        """Thread Principal: aceita pedidos e cria uma Thread Atendente para cada um."""
        numero = 0
        while True:
            pedido = self._pedidos.get()
            if pedido is None:  # pedido de desligamento enviado pelo main.py
                self.encerrar.set()
                return
            numero += 1
            threading.Thread(
                target=self._atender, args=(pedido,), name=f"atendente-{numero}", daemon=True
            ).start()

    def _atender(self, pedido: dict) -> None:
        """Thread Atendente: trata um pedido e termina."""
        conexao = self._conexoes[pedido["cliente"]]
        if pedido["tipo"] == "agendar":
            self._agendar(conexao, pedido["cliente"], pedido["paciente"], pedido["medico"])
        elif pedido["tipo"] == "consultar":
            self._consultar(conexao, pedido["paciente"], pedido["dia"])

    def _agendar(self, conexao: Connection, cliente: str, paciente: str, medico: str) -> None:
        """Pedido (X, Y) de uma secretária.

        Sessão: proposta -> resposta da secretária -> confirmação final. A
        confirmação final garante que a secretária só faz um novo pedido depois
        que esta thread parou de usar o pipe dela.
        """
        consulta = self.agenda.reservar_primeiro_horario_livre(medico, paciente, date.today())
        if consulta is None:
            self.registro.adicionar(f"{cliente}: ({paciente}, {medico}) — sem horário livre.")
            _responder(conexao, {"horario_livre": None})
            return
        data_hora = f"{consulta.dia:%d/%m/%Y} {formatar_horario(consulta.horario)}"
        self.registro.adicionar(f"{cliente}: ({paciente}, {medico}) — proposto {data_hora}.")

        try:
            conexao.send({"horario_livre": (consulta.dia, consulta.horario)})
            aceito = conexao.recv()  # sem timeout (Seção 2, item 9)
        except (EOFError, OSError):
            aceito = False  # a janela da secretária foi fechada
        if aceito:
            self.agenda.confirmar(medico, consulta)
            self.registro.adicionar(
                f"{cliente}: {paciente} agendado(a) com {medico} em {data_hora}."
            )
        else:
            self.agenda.cancelar(medico, consulta)
            self.registro.adicionar(f"{cliente}: proposta de {data_hora} recusada.")
        _responder(conexao, {"agendado": aceito})  # fim da sessão

    def _consultar(self, conexao: Connection, paciente: str, dia: date) -> None:
        """Pedido (X, D) do Terminal. O Servidor não compara com o horário corrente."""
        consulta = self.agenda.buscar(paciente, dia)
        if consulta is None:
            self.registro.adicionar(f"Terminal: {paciente} não tem consulta em {dia:%d/%m/%Y}.")
        else:
            medico, horario = consulta
            self.registro.adicionar(
                f"Terminal: {paciente} tem consulta com {medico} às {formatar_horario(horario)}."
            )
        _responder(conexao, {"consulta": consulta})

    def _persistir(self) -> None:
        """Thread de Persistência."""
        while not self.encerrar.wait(INTERVALO_DE_PERSISTENCIA):
            self.agenda.salvar()


def _responder(conexao: Connection, mensagem: dict) -> None:
    """Envia a resposta; se o cliente já foi fechado, não há a quem avisar."""
    try:
        conexao.send(mensagem)
    except OSError:
        pass


def criar_agenda_de_exemplo(caminho: str) -> None:
    """Gera um arquivo com consultas para hoje e amanhã, para testar o sistema."""
    hoje = date.today()
    amanha = hoje + timedelta(days=1)
    exemplos = [
        (0, hoje, 0, "Ana"),
        (0, hoje, 2, "Bruno"),
        (0, hoje, 7, "Caio"),
        (1, hoje, 1, "Duda"),
        (1, hoje, 6, "Enzo"),
        (2, hoje, 3, "Fabi"),
        (2, hoje, 9, "Gil"),
        (3, hoje, 0, "Hana"),
        (3, hoje, 8, "Ivo"),
        (4, hoje, 2, "Juca"),
        (4, hoje, 9, "Lia"),
        (0, amanha, 0, "Mara"),
        (0, amanha, 1, "Nico"),
    ]
    agenda = Agenda(caminho)
    for indice_medico, dia, horario, paciente in exemplos:
        medico = agenda.medicos[indice_medico]
        with medico.mutex:
            medico.inserir(Consulta(dia, horario, paciente))
    agenda.salvar()


def executar_servidor(pedidos: Queue, conexoes: dict[str, Connection], caminho_agenda: str) -> None:
    """Ponto de entrada do processo Servidor."""
    servidor = Servidor(pedidos, conexoes, caminho_agenda)
    servidor.iniciar()
    abrir_janela_de_registro("Servidor", servidor.registro, servidor.encerrar)
    servidor.encerrar.set()
    servidor.agenda.salvar()  # gravação final ao fechar
