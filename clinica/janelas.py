from __future__ import annotations

import os
import threading
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from clinica.comum import MEDICOS, PLANTONISTA, Registro

# Classe (WM_CLASS) de todas as janelas, para regras do gerenciador de janelas.
CLASSE_DAS_JANELAS = "Clinica"
# Tamanho da tela a usar, no formato "LARGURAxALTURA" (opção --tela do main.py).
# Útil com vários monitores, em que o tkinter enxerga todos como uma tela só.
VARIAVEL_DA_TELA = "CLINICA_TELA"
ESPACO_DA_BARRA_DE_TITULO = 40  # pixels descontados da altura de cada janela

# Área de cada janela, em frações da tela: (x, y, largura, altura).
AREAS_DAS_JANELAS = {
    "Terminal": (0.0, 0.0, 0.5, 0.7),
    "Servidor": (0.5, 0.0, 0.25, 0.35),
    "Secretária 1": (0.75, 0.0, 0.25, 0.35),
    "Secretária 2": (0.5, 0.35, 0.25, 0.35),
    "Secretária 3": (0.75, 0.35, 0.25, 0.35),
}
for _posicao, _nome in enumerate((*MEDICOS, PLANTONISTA)):
    AREAS_DAS_JANELAS[_nome] = (_posicao / 6, 0.7, 1 / 6, 0.3)


def titulo_da_janela(nome: str) -> str:
    if nome == "Terminal":
        return "Terminal"
    if nome == "Servidor":
        return "Servidor"
    if nome.startswith("Secretária"):
        return f"{nome} "
    if nome == PLANTONISTA:
        return "Plantonista"
    if nome in MEDICOS:
        return f"{nome}"
    return nome


def criar_janela(nome: str) -> tk.Tk:
    janela = tk.Tk(className=CLASSE_DAS_JANELAS)
    janela.title(titulo_da_janela(nome))
    # O Hyprland não desenha barra de título: o título também fica dentro da janela.
    cabecalho = ttk.Label(
        janela,
        text=titulo_da_janela(nome),
        font=("TkDefaultFont", 12, "bold"),
        justify="left",
        padding=(10, 8, 10, 0),
    )
    cabecalho.pack(fill="x")
    cabecalho.bind("<Configure>", lambda evento: cabecalho.configure(wraplength=evento.width - 20))
    area = AREAS_DAS_JANELAS.get(nome)
    if area is not None:
        x, y, largura, altura = area
        tela_largura, tela_altura = _tamanho_da_tela(janela)
        janela.geometry(
            f"{int(largura * tela_largura)}x"
            f"{int(altura * tela_altura) - ESPACO_DA_BARRA_DE_TITULO}"
            f"+{int(x * tela_largura)}+{int(y * tela_altura)}"
        )
    return janela


def _tamanho_da_tela(janela: tk.Tk) -> tuple[int, int]:
    tela = os.environ.get(VARIAVEL_DA_TELA)
    if tela:
        largura, altura = tela.lower().split("x")
        return int(largura), int(altura)
    return janela.winfo_screenwidth(), janela.winfo_screenheight()


class AreaDeRegistro:

    def __init__(self, pai: tk.Misc, registro: Registro, altura: int = 15) -> None:
        self.texto = ScrolledText(pai, height=altura, wrap="word", state="disabled")
        self._registro = registro
        self._exibidas = 0

    def atualizar(self) -> list[str]:
        novas = self._registro.mensagens_a_partir_de(self._exibidas)
        if novas:
            self._exibidas += len(novas)
            self.texto.configure(state="normal")
            self.texto.insert("end", "\n".join(novas) + "\n")
            self.texto.see("end")
            self.texto.configure(state="disabled")
        return novas


def abrir_janela_de_registro(
    titulo: str, registro: Registro, encerrar: threading.Event | None = None
) -> None:
    janela = criar_janela(titulo)
    corpo = ttk.Frame(janela, padding=8)
    corpo.pack(fill="both", expand=True)
    ultima = ttk.Label(corpo, text="—", font=("TkDefaultFont", 11, "bold"))
    ultima.pack(fill="x", pady=(0, 6))
    corpo.bind("<Configure>", lambda evento: ultima.configure(wraplength=evento.width - 16))
    area = AreaDeRegistro(corpo, registro, altura=8)
    area.texto.pack(fill="both", expand=True)

    def atualizar() -> None:
        if encerrar is not None and encerrar.is_set():
            janela.destroy()
            return
        novas = area.atualizar()
        if novas:
            ultima.configure(text=novas[-1])
        janela.after(200, atualizar)

    if encerrar is not None:
        janela.protocol(
            "WM_DELETE_WINDOW",
            lambda: registro.adicionar("Feche a janela do Terminal para encerrar o sistema."),
        )
    atualizar()
    janela.mainloop()
