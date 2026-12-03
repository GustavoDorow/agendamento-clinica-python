"""Fila de espera implementada pelo grupo (sem queue.Queue), com mutex e semáforo próprios."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Generic, TypeVar

T = TypeVar("T")


class Fila(Generic[T]):
    """Fila segura para várias threads: FIFO ou ordenada por uma chave.

    - `_mutex` garante que só uma thread por vez altere a lista de itens;
    - `_quantidade` é um semáforo contador com o número de itens: `retirar()`
      dorme nele enquanto a fila está vazia (padrão produtor/consumidor).

    O semáforo é liberado dentro do mutex, junto com a inserção, e adquirido
    antes da remoção: assim ele nunca indica mais itens do que a lista tem.
    """

    def __init__(self, chave: Callable[[T], int] | None = None) -> None:
        self._itens: list[T] = []
        self._chave = chave
        self._mutex = threading.Lock()
        self._quantidade = threading.Semaphore(0)

    def inserir(self, item: T) -> None:
        """Insere no fim ou, se houver chave, na posição ordenada."""
        with self._mutex:
            posicao = len(self._itens)
            if self._chave is not None:
                # Anda para trás enquanto o anterior tiver chave maior;
                # chaves iguais mantêm a ordem de chegada.
                while posicao > 0 and self._chave(self._itens[posicao - 1]) > self._chave(item):
                    posicao -= 1
            self._itens.insert(posicao, item)
            self._quantidade.release()  # nunca bloqueia

    def retirar(self) -> T:
        """Remove e devolve a cabeça; bloqueia enquanto a fila estiver vazia."""
        self._quantidade.acquire()
        with self._mutex:
            return self._itens.pop(0)

    def tentar_retirar(self) -> T | None:
        """Como `retirar()`, mas devolve None em vez de bloquear."""
        if not self._quantidade.acquire(blocking=False):
            return None
        with self._mutex:
            return self._itens.pop(0)

    def vazia(self) -> bool:
        with self._mutex:
            return not self._itens

    def copiar(self) -> list[T]:
        """Cópia dos itens, da cabeça para o fim (para exibição)."""
        with self._mutex:
            return list(self._itens)

    def esvaziar(self) -> list[T]:
        """Remove e devolve todos os itens."""
        removidos: list[T] = []
        item = self.tentar_retirar()
        while item is not None:
            removidos.append(item)
            item = self.tentar_retirar()
        return removidos
