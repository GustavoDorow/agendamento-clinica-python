from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Generic, TypeVar

T = TypeVar("T")


class Fila(Generic[T]):

    def __init__(self, chave: Callable[[T], int] | None = None) -> None:
        self._itens: list[T] = []
        self._chave = chave
        self._mutex = threading.Lock()
        self._quantidade = threading.Semaphore(0)

    def inserir(self, item: T) -> None:
        with self._mutex:
            posicao = len(self._itens)
            if self._chave is not None:
                # Anda para trás enquanto o anterior tiver chave maior;
                # chaves iguais mantêm a ordem de chegada.
                while posicao > 0 and self._chave(self._itens[posicao - 1]) > self._chave(item):
                    posicao -= 1
            self._itens.insert(posicao, item)
            self._quantidade.release()

    def retirar(self) -> T:
        self._quantidade.acquire()
        with self._mutex:
            return self._itens.pop(0)

    def tentar_retirar(self) -> T | None:
        if not self._quantidade.acquire(blocking=False):
            return None
        with self._mutex:
            return self._itens.pop(0)

    def vazia(self) -> bool:
        with self._mutex:
            return not self._itens

    def copiar(self) -> list[T]:
        with self._mutex:
            return list(self._itens)

    def esvaziar(self) -> list[T]:
        removidos: list[T] = []
        item = self.tentar_retirar()
        while item is not None:
            removidos.append(item)
            item = self.tentar_retirar()
        return removidos
