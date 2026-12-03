"""Janela do Terminal: chegada de pacientes, Contador de Tempo, filas e atendimentos.

Roda na thread principal do processo Terminal. Nunca bloqueia: só entrega
chegadas à Thread Atendimento de Chegada e lê cópias do estado a cada 200 ms.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING

from clinica.comum import (
    FIM_DO_ALMOCO,
    INICIO_DO_ALMOCO,
    MEDICOS,
    PLANTONISTA,
    VAGAS_DO_PLANTONISTA_POR_TURNO,
    formatar_horario,
    recepcao_aberta,
    turno,
)
from clinica.janelas import AreaDeRegistro, criar_janela

if TYPE_CHECKING:
    from clinica.terminal import Terminal


class JanelaTerminal:
    def __init__(self, terminal: Terminal) -> None:
        self.terminal = terminal
        self.janela = criar_janela("Terminal")
        corpo = ttk.Frame(self.janela, padding=12)
        corpo.pack(fill="both", expand=True)

        self.relogio = ttk.Label(corpo, font=("TkDefaultFont", 15, "bold"))
        self.relogio.pack(anchor="w")
        self.vagas = ttk.Label(corpo)
        self.vagas.pack(anchor="w", pady=(2, 10))
        self._montar_chegada(corpo)
        self._montar_filas(corpo)
        ttk.Label(corpo, text="Mensagens").pack(anchor="w", pady=(10, 0))
        self.area_registro = AreaDeRegistro(corpo, terminal.registro, altura=8)
        self.area_registro.texto.pack(fill="both", expand=True)

    def _montar_chegada(self, corpo: ttk.Frame) -> None:
        """Formulário do paciente: tipo de consulta, nome e prioridade."""
        quadro = ttk.LabelFrame(corpo, text="Chegada de paciente", padding=10)
        quadro.pack(fill="x")
        self.agendada = tk.BooleanVar(value=True)
        self.prioritario = tk.BooleanVar(value=False)

        ttk.Radiobutton(
            quadro,
            text="Consulta agendada",
            variable=self.agendada,
            value=True,
            command=self._atualizar_opcao_prioridade,
        ).grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(
            quadro,
            text="Consulta não agendada",
            variable=self.agendada,
            value=False,
            command=self._atualizar_opcao_prioridade,
        ).grid(row=0, column=1, sticky="w", padx=10)
        self.opcoes_prioridade = [
            ttk.Radiobutton(quadro, text="Comum", variable=self.prioritario, value=False),
            ttk.Radiobutton(quadro, text="Prioritário", variable=self.prioritario, value=True),
        ]
        for coluna, opcao in enumerate(self.opcoes_prioridade, start=2):
            opcao.grid(row=0, column=coluna, sticky="w", padx=5)

        ttk.Label(quadro, text="Nome:").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.nome = ttk.Entry(quadro, width=40)
        self.nome.grid(row=1, column=1, columnspan=3, sticky="ew", pady=(8, 0))
        self.nome.bind("<Return>", lambda _evento: self._iniciar())
        self.botao_iniciar = ttk.Button(quadro, text="Iniciar", command=self._iniciar)
        self.botao_iniciar.grid(row=1, column=4, padx=10, pady=(8, 0))
        self._atualizar_opcao_prioridade()

    def _montar_filas(self, corpo: ttk.Frame) -> None:
        """Tabela com uma linha por fila e quem está sendo atendido."""
        self.filas = ttk.Treeview(
            corpo, columns=("espera", "atendimento"), height=6, selectmode="none"
        )
        self.filas.heading("#0", text="Fila")
        self.filas.heading("espera", text="Pacientes em espera")
        self.filas.heading("atendimento", text="Em atendimento")
        self.filas.column("#0", width=170, stretch=False)
        self.filas.column("espera", width=360)
        self.filas.column("atendimento", width=140, stretch=False)
        for linha in (*MEDICOS, PLANTONISTA):
            self.filas.insert("", "end", iid=linha, text=linha)
        self.filas.pack(fill="x", pady=(10, 0))

    def _atualizar_opcao_prioridade(self) -> None:
        estado = "disabled" if self.agendada.get() else "normal"
        for opcao in self.opcoes_prioridade:
            opcao.configure(state=estado)

    def _iniciar(self) -> None:
        if str(self.botao_iniciar.cget("state")) == "disabled":
            return  # recepção fechada (o Enter também chama este método)
        nome = self.nome.get().strip()
        if not nome:
            messagebox.showinfo("Chegada", "Informe o nome do paciente.")
            return
        self.terminal.registrar_chegada(nome, self.agendada.get(), self.prioritario.get())
        self.nome.delete(0, "end")

    def atualizar(self) -> None:
        painel = self.terminal.obter_painel()
        contador = painel["contador"]

        if recepcao_aberta(contador):
            situacao = "recepção aberta"
        elif turno(contador) is not None:
            situacao = "recepção fechada; atendendo quem já está nas filas"
        elif INICIO_DO_ALMOCO <= contador < FIM_DO_ALMOCO:
            situacao = "almoço"
        else:
            situacao = "fim do expediente"
        self.relogio.configure(
            text=f"Contador de Tempo: {contador}  —  {formatar_horario(contador)}  —  {situacao}"
        )
        vagas = painel["vagas"]
        self.vagas.configure(
            text=f"Vagas do plantonista: manhã {vagas['manhã']}/{VAGAS_DO_PLANTONISTA_POR_TURNO}, "
            f"tarde {vagas['tarde']}/{VAGAS_DO_PLANTONISTA_POR_TURNO}"
            f"  |  prioritários restantes no ciclo: {painel['prioritarios_restantes']}"
        )
        self.botao_iniciar.configure(state="normal" if recepcao_aberta(contador) else "disabled")

        em_atendimento = painel["em_atendimento"]
        for medico, pacientes in painel["filas_agendados"].items():
            espera = ", ".join(f"{p.nome} ({formatar_horario(p.horario)})" for p in pacientes)
            self._preencher_linha(medico, espera, em_atendimento[medico])
        prioritarios = ", ".join(p.nome for p in painel["prioritaria"]) or "—"
        comuns = ", ".join(p.nome for p in painel["comum"]) or "—"
        self._preencher_linha(
            PLANTONISTA,
            f"Prioritários: {prioritarios}   |   Comuns: {comuns}",
            em_atendimento[PLANTONISTA],
        )

        self.area_registro.atualizar()
        self.janela.after(200, self.atualizar)

    def _preencher_linha(self, linha: str, espera: str, atendimento: str | None) -> None:
        self.filas.item(linha, values=(espera or "—", atendimento or "—"))


def abrir_janela(terminal: Terminal) -> None:
    """Abre a janela e bloqueia até ela ser fechada."""
    janela = JanelaTerminal(terminal)
    janela.atualizar()
    janela.janela.mainloop()
