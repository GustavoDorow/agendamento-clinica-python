"""Programa Secretaria (Seção 5.2): pede ao Servidor horários para pacientes.

Threads deste processo:
- thread principal: janela (recebe o pedido e a decisão da secretária);
- Thread Pedido: conduz a sessão com o Servidor sem travar a janela: envia
  (X, Y), recebe o horário proposto, espera a decisão da secretária, envia a
  resposta e recebe a confirmação final. Só há um pedido em andamento por vez.

A Secretaria não tem acesso ao Contador de Tempo nem decide nada com base nele.
"""

from __future__ import annotations

import threading
from multiprocessing.connection import Connection
from multiprocessing.queues import Queue
from tkinter import messagebox, ttk

from clinica.comum import MEDICOS, Registro, formatar_horario
from clinica.fila import Fila
from clinica.janelas import AreaDeRegistro, criar_janela


class Secretaria:
    def __init__(self, numero: int, pedidos: Queue, conexao: Connection) -> None:
        self._cliente = f"secretaria-{numero}"
        self._pedidos = pedidos
        self._conexao = conexao
        self.registro = Registro(f"Secretária {numero}")
        # Thread Pedido -> janela: texto do horário proposto, a exibir.
        self._propostas: Fila[str] = Fila()
        # Thread Pedido -> janela: aviso de que a sessão acabou (libera novo pedido).
        self._sessoes_encerradas: Fila[bool] = Fila()
        # Janela -> Thread Pedido: decisão da secretária (True = aceitar).
        self._decisoes: Fila[bool] = Fila()

        self.janela = criar_janela(f"Secretária {numero}")
        corpo = ttk.Frame(self.janela, padding=10)
        corpo.pack(fill="both", expand=True)

        pedido = ttk.LabelFrame(corpo, text="Pedido de agendamento (X, Y)", padding=10)
        pedido.pack(fill="x")
        ttk.Label(pedido, text="Paciente:").grid(row=0, column=0, sticky="w")
        self.paciente = ttk.Entry(pedido, width=22)
        self.paciente.grid(row=0, column=1, sticky="ew", padx=5)
        ttk.Label(pedido, text="Médico:").grid(row=1, column=0, sticky="w", pady=5)
        self.medico = ttk.Combobox(pedido, values=MEDICOS, state="readonly", width=20)
        self.medico.current(0)
        self.medico.grid(row=1, column=1, sticky="ew", padx=5)
        self.botao_pedir = ttk.Button(pedido, text="Pedir horário", command=self._pedir)
        self.botao_pedir.grid(row=0, column=2, rowspan=2, padx=5)

        resposta = ttk.LabelFrame(corpo, text="Resposta do Servidor", padding=10)
        resposta.pack(fill="x", pady=10)
        self.proposta = ttk.Label(resposta, text="—")
        self.proposta.pack(side="left")
        self.botao_recusar = ttk.Button(
            resposta, text="Recusar", state="disabled", command=lambda: self._responder(False)
        )
        self.botao_recusar.pack(side="right")
        self.botao_aceitar = ttk.Button(
            resposta, text="Aceitar", state="disabled", command=lambda: self._responder(True)
        )
        self.botao_aceitar.pack(side="right", padx=5)

        self.area_registro = AreaDeRegistro(corpo, self.registro, altura=6)
        self.area_registro.texto.pack(fill="both", expand=True)

    def _pedir(self) -> None:
        paciente = self.paciente.get().strip()
        if not paciente:
            messagebox.showinfo("Pedido", "Informe o nome do paciente.")
            return
        medico = self.medico.get()
        self.botao_pedir.configure(state="disabled")
        self.proposta.configure(text="Aguardando o Servidor...")
        threading.Thread(
            target=self._enviar_pedido, args=(paciente, medico), name="pedido", daemon=True
        ).start()

    def _enviar_pedido(self, paciente: str, medico: str) -> None:
        """Thread Pedido: uma sessão completa de agendamento."""
        self.registro.adicionar(f"Pedido enviado: ({paciente}, {medico}).")
        self._pedidos.put(
            {"tipo": "agendar", "cliente": self._cliente, "paciente": paciente, "medico": medico}
        )
        try:
            proposta = self._conexao.recv()["horario_livre"]  # (dia, horário) ou None
            if proposta is None:
                self.registro.adicionar(f"Não há horário livre para {paciente} com {medico}.")
            else:
                dia, horario = proposta
                self._propostas.inserir(
                    f"{paciente}: {dia:%d/%m/%Y} às {formatar_horario(horario)}"
                )
                aceito = self._decisoes.retirar()  # dorme no semáforo até a secretária decidir
                self._conexao.send(aceito)
                if self._conexao.recv()["agendado"]:
                    self.registro.adicionar(f"Consulta de {paciente} agendada com {medico}.")
                else:
                    self.registro.adicionar("Proposta recusada; sessão encerrada.")
        except (EOFError, OSError):
            self.registro.adicionar("Conexão com o Servidor encerrada.")
        self._sessoes_encerradas.inserir(True)

    def atualizar(self) -> None:
        """Busca, a cada 200 ms, respostas que a Thread Pedido recebeu."""
        proposta = self._propostas.tentar_retirar()
        if proposta is not None:
            self.proposta.configure(text=proposta)
            self.botao_aceitar.configure(state="normal")
            self.botao_recusar.configure(state="normal")
        if self._sessoes_encerradas.tentar_retirar() is not None:
            self.proposta.configure(text="—")
            self.botao_pedir.configure(state="normal")
        self.area_registro.atualizar()
        self.janela.after(200, self.atualizar)

    def _responder(self, aceito: bool) -> None:
        """Entrega a decisão (afirmativa ou negativa) à Thread Pedido."""
        self._decisoes.inserir(aceito)
        self.botao_aceitar.configure(state="disabled")
        self.botao_recusar.configure(state="disabled")
        self.paciente.delete(0, "end")


def executar_secretaria(numero: int, pedidos: Queue, conexao: Connection) -> None:
    """Ponto de entrada do processo de uma Secretaria."""
    secretaria = Secretaria(numero, pedidos, conexao)
    secretaria.atualizar()
    secretaria.janela.mainloop()
