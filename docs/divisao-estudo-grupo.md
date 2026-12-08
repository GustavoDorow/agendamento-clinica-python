# Guia de Estudo e Divisão do Código — Clínica em Python (INE5611)

Este documento divide o entendimento completo do sistema entre **Gustavo, David, Eduardo, Johan e Jonathan**, cobrindo **100% dos arquivos do projeto**, o mapeamento para os requisitos do enunciado (`trabalho INE5611_2026_2 (2).pdf`), os fluxos de comunicação entre processos (IPC), a sincronização entre threads e perguntas prováveis da demonstração em laboratório.

---

## Mapa Geral de Cobertura (100% do repositório)

| Integrante | Papel / Foco | Arquivos sob responsabilidade |
|---|---|---|
| **Gustavo** | Orquestração, Multiprocesso, IPC, Infraestrutura e Teste de Integração | [`main.py`](../main.py), [`clinica/comum.py`](../clinica/comum.py), [`clinica/janelas.py`](../clinica/janelas.py), [`testes/teste_integracao.py`](../testes/teste_integracao.py) |
| **David** | Fila Interna Própria e Programa Servidor (Multilista, Concorrência, Persistência) | [`clinica/fila.py`](../clinica/fila.py), [`clinica/servidor.py`](../clinica/servidor.py), [`testes/teste_agenda.py`](../testes/teste_agenda.py) |
| **Eduardo** | Terminal: Contador de Tempo, Regras de Negócio, Chegada e GUI do Terminal | [`clinica/terminal.py` (L1–L261)](../clinica/terminal.py#L1-L261), [`clinica/janela_terminal.py`](../clinica/janela_terminal.py) |
| **Johan** | Terminal: Sincronização das Threads de Controle e Escalonamento N:1 | [`clinica/terminal.py` (L262–L389)](../clinica/terminal.py#L262-L389), [`testes/teste_escalonamento.py`](../testes/teste_escalonamento.py) |
| **Jonathan** | Programa Secretaria e Front Ends (Médicos e Plantonista) | [`clinica/secretaria.py`](../clinica/secretaria.py), [`clinica/medico.py`](../clinica/medico.py), [`clinica/plantonista.py`](../clinica/plantonista.py) |

### Visão Geral de IPC (Comunicação entre Processos)

```text
Secretária i ──(X, Y)──────► Queue `pedidos` ──► Servidor ──horário livre──► Pipe exclusivo i ──► Secretária i
Secretária i ──True/False──► Pipe exclusivo i ──► Servidor ──confirmação───► Pipe exclusivo i ──► Secretária i

Terminal ──────(X, D)──────► Queue `pedidos` ──► Servidor ──(Y, horário)───► Pipe `terminal`  ──► Terminal

Front End Médico m ───PRONTO / TERMINEI───► Pipe do médico m ──► Terminal ──nome do paciente──► Pipe do médico m
Front End Plantonista ─PRONTO / TERMINEI──► Pipe plantonista ──► Terminal ──nome do paciente──► Pipe plantonista
```

---

## 1. Gustavo — Orquestração, Multiprocesso, IPC e Infraestrutura

### Arquivos
- [`main.py`](../main.py) (L1–L153)
- [`clinica/comum.py`](../clinica/comum.py) (L1–L65)
- [`clinica/janelas.py`](../clinica/janelas.py) (L1–L127)
- [`testes/teste_integracao.py`](../testes/teste_integracao.py) (L1–L107)

### Requisitos do enunciado atendidos aqui
- **Seção 3 (Tabela 1) e Seção 2 (itens 10 e 11):** 5 programas independentes rodando em processos separados — por padrão **11 processos**: 1 Servidor, 1 Terminal, 3 Secretárias (mínimo validado), 5 Médicos agendados (`MEDICOS`), 1 Plantonista.
- **Seção 2 (item 7) e Seção 8.8.3:** comunicação entre processos via `multiprocessing.Queue` e `multiprocessing.Pipe`.
- **Seção 8.8.5:** parâmetro `--intervalo` configurável para o Contador de Tempo (padrão 5 s; modo acelerado ex.: `--intervalo 2`).
- **Seção 8.5.1 e 8.8.4:** cada processo tem sua própria janela GUI não bloqueante.

### Como funciona no código

#### 1.1 Validação de argumentos e criação dos 11 processos + canais IPC
Em [`main.py` (L62–L71)](../main.py#L62-L71), o programa garante `--intervalo > 0`, `--n >= 1` e `--secretarias >= 3`. Depois, em [`main.py` (L81–L135)](../main.py#L81-L135), usa `get_context("spawn")` (comportamento igual em Linux e Windows) e monta os canais:

```python
# main.py (L81-L118)
contexto = multiprocessing.get_context("spawn")  # igual em Linux e Windows
pedidos = contexto.Queue()
pontas_de_pipe = []

def criar_pipe():
    ponta_a, ponta_b = contexto.Pipe()
    pontas_de_pipe.extend((ponta_a, ponta_b))
    return ponta_a, ponta_b

conexoes_do_servidor["terminal"], terminal_servidor = criar_pipe()

terminal_medicos = {}
for nome in MEDICOS:
    terminal_medicos[nome], ponta_do_medico = criar_pipe()
    processos.append(
        contexto.Process(target=executar_medico, args=(nome, ponta_do_medico, argumentos.intervalo))
    )
terminal_plantonista, ponta_do_plantonista = criar_pipe()
```

- **Por que `Queue` para entrada no Servidor e `Pipe` para saída?** Vários processos (3+ Secretárias e Terminal) enviam pedidos concorrentemente para um único leitor (`Servidor`), cenário ideal para `Queue`. Já nas respostas, se houvesse uma única `Queue` compartilhada, a Secretária 2 poderia ler a resposta da Secretária 1. O `Pipe` exclusivo isola a conversa 1-para-1 de cada cliente.
- **Por que fechar as pontas de pipe no `main.py` ([L136–L139](../main.py#L136-L139))?** Depois de `processo.start()`, os processos filhos já têm suas pontas. Se o `main.py` mantivesse sua cópia aberta, o sistema operacional não enviaria `EOFError` para o outro lado quando um processo fechasse.

#### 1.2 Encerramento limpo do sistema
Em [`main.py` (L141–L149)](../main.py#L141-L149):
```python
try:
    terminal.join()
except KeyboardInterrupt:
    pass
pedidos.put(None)  # pede ao Servidor para gravar a agenda e fechar
servidor.join(timeout=5)
for processo in processos:
    if processo.is_alive():
        processo.terminate()
```
- O sistema vive enquanto a janela do **Terminal** estiver aberta (`terminal.join()`).
- Ao fechar o Terminal, o `main.py` envia o sentinela `None` na `Queue` `pedidos` em vez de chamar `servidor.terminate()` direto, para que o Servidor salve `agenda.txt` antes de encerrar.

#### 1.3 Regras compartilhadas, `Registro` e Grade de Janelas
- Em [`clinica/comum.py` (L7–L41)](../clinica/comum.py#L7-L41): constantes `MEDICOS`, `INICIO_DO_ALMOCO = 4`, `FIM_DO_ALMOCO = 6`, `FECHAMENTO_DA_RECEPCAO = 9`, `FIM_DO_EXPEDIENTE = 10`, `PRONTO`, `TERMINEI`, além das funções puras `formatar_horario()`, `turno()` e `recepcao_aberta()`.
- Em [`clinica/comum.py` (L43–L65)](../clinica/comum.py#L43-L65): `Registro` usa `self._mutex = threading.Lock()` para permitir que qualquer thread grave logs com segurança, enquanto a thread principal do tkinter apenas lê mensagens novas (`mensagens_a_partir_de()`).
- Em [`clinica/janelas.py` (L36–L63 e L94–L127)](../clinica/janelas.py#L36-L127): posiciona as 11 janelas em grade (`AREAS_DAS_JANELAS`) e atualiza via `janela.after(200, atualizar)` sem nunca bloquear. No Servidor, `WM_DELETE_WINDOW` é interceptado para que ele só feche via `encerrar` (quando o Terminal fechar).

#### 1.4 Teste de integração
- [`testes/teste_integracao.py` (L53–L104)](../testes/teste_integracao.py#L53-L104): sobe processos reais (Servidor, Terminal, 5 Médicos, Plantonista), simula uma Secretária aceitando `"Novo"` e recusando `"Outro"`, envia chegadas no Terminal e verifica que só `"Novo"` foi persistido em `agenda.txt` após `pedidos.put(None)`.

### Perguntas prováveis na demonstração (Gustavo)
1. *Por que vocês usaram `Queue` para os pedidos ao Servidor e `Pipe` para as respostas?*
2. *O que acontece se remover o loop `for ponta in pontas_de_pipe: ponta.close()` no `main.py`?*
3. *Por que mandar `pedidos.put(None)` em vez de `servidor.terminate()` logo ao fechar o Terminal?*
4. *Como o `Registro` evita travar ou quebrar o tkinter quando várias threads geram logs ao mesmo tempo?*

---

## 2. David — Fila Interna Própria e Programa Servidor

### Arquivos
- [`clinica/fila.py`](../clinica/fila.py) (L1–L70)
- [`clinica/servidor.py`](../clinica/servidor.py) (L1–L273)
- [`testes/teste_agenda.py`](../testes/teste_agenda.py) (L1–L59)

### Requisitos do enunciado atendidos aqui
- **Seção 2 (item 8) e Seção 8.6.2:** filas internas implementadas pelo grupo com **mutex e semáforo próprios** (proibido `queue.Queue` ou `multiprocessing.Queue` internamente).
- **Seção 5.1:** 1 único processo Servidor; multilista da agenda (lista principal de médicos + sub-listas ordenadas por dia/horário para 3 meses / 90 dias); 1 Thread Atendente por pedido; Thread de Persistência periódica em arquivo texto.
- **Seção 5.1.2.2 (Concorrência) e Seção 2 (item 9):** agendamentos em médicos diferentes rodam em paralelo; no mesmo médico são sincronizados sem duplicar horário; **sem timeout** esperando a secretária; consultas do Terminal `(X, D)` **não** comparam com o horário corrente.

### Como funciona no código

#### 2.1 Fila própria com mutex + semáforo ([`clinica/fila.py` (L12–L52)](../clinica/fila.py#L12-L52))
```python
# clinica/fila.py (L23-L45)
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
                while posicao > 0 and self._chave(self._itens[posicao - 1]) > self._chave(item):
                    posicao -= 1
            self._itens.insert(posicao, item)
            self._quantidade.release()  # nunca bloqueia

    def retirar(self) -> T:
        self._quantidade.acquire()
        with self._mutex:
            return self._itens.pop(0)
```
- **Papel de cada primitiva:** `_mutex` garante exclusão mútua sobre `self._itens`; `_quantidade` (semáforo contador) faz `retirar()` dormir sem espera ativa quando a fila está vazia.
- **Por que `acquire()` vem ANTES de `with self._mutex:`?** Se fosse o contrário, uma thread consumidora dormiria em `acquire()` **segurando o `_mutex`**, impedindo qualquer produtor de entrar em `inserir()` para chamar `release()` (**deadlock**).
- **Por que `release()` pode ficar DENTRO de `with self._mutex:`?** Porque `release()` nunca bloqueia; mantê-lo dentro garante que o semáforo nunca indique mais itens do que existem na lista.
- **Ordenada vs FIFO:** quando `chave` é passada (filas de agendados no Terminal), insere ordenado usando `>` (empates mantêm ordem de chegada). Sem `chave`, é FIFO puro.

#### 2.2 Multilista e Mutex por Médico ([`clinica/servidor.py` (L37–L73)](../clinica/servidor.py#L37-L73))
- `Agenda.medicos` é a lista principal (5 objetos `AgendaDoMedico`).
- Cada `AgendaDoMedico` tem seu próprio `self.mutex = threading.Lock()` e sua sub-lista `self.consultas` ordenada por `(dia, horario)`.
- Assim, pedidos para **Dr. Alves** e **Dra. Borges** rodam em paralelo; pedidos para o mesmo médico disputam apenas o `mutex` dele. Nenhuma thread segura dois mutexes de médico simultaneamente (impossibilita deadlock entre médicos).

#### 2.3 Reserva sem travar o mutex durante a espera da Secretária ([`clinica/servidor.py` (L107–L132 e L184–L213)](../clinica/servidor.py#L107-L213))
```python
# clinica/servidor.py (L191-L212)
consulta = self.agenda.reservar_primeiro_horario_livre(medico, paciente, date.today())
...
try:
    conexao.send({"horario_livre": (consulta.dia, consulta.horario)})
    aceito = conexao.recv()  # sem timeout (Seção 2, item 9)
except (EOFError, OSError):
    aceito = False  # a janela da secretária foi fechada
if aceito:
    self.agenda.confirmar(medico, consulta)
else:
    self.agenda.cancelar(medico, consulta)
_responder(conexao, {"agendado": aceito})  # fim da sessão
```
- **Truque fundamental:** em `reservar_primeiro_horario_livre()`, a thread pega `medico.mutex`, encontra o primeiro horário livre a partir de `D + 1` (até `D + 90`), insere `Consulta(..., confirmada=False)` na sub-lista e **solta o `medico.mutex`**.
- Enquanto a Secretária 1 pensa por tempo indefinido (`conexao.recv()`), o mutex está **livre**: a Secretária 2 consegue pedir horário para o **mesmo médico** e, como o horário da Secretária 1 já está em `medico.consultas`, a Secretária 2 recebe o **próximo** horário livre.
- Se a Secretária 1 recusar (ou fechar a janela), `cancelar()` remove a reserva; se aceitar, `confirmar()` marca `confirmada = True`.
- `buscar()` (usada pelo Terminal em [`L133–L144`](../clinica/servidor.py#L133-L144)) e `salvar()` ([`L91–L105`](../clinica/servidor.py#L91-L105)) ignoram consultas com `confirmada == False`!

#### 2.4 Threads do Servidor, Persistência Atômica e Ordem de Travamento
- **Thread Principal (`_receber_pedidos`, [`L163–L174`](../clinica/servidor.py#L163-L174)):** lê `self._pedidos.get()`; se for `None`, seta `self.encerrar` e sai; senão cria uma `Thread Atendente` (`atendente-N`) para tratar o pedido e terminar.
- **Thread de Persistência (`_persistir`, [`L226–L229`](../clinica/servidor.py#L226-L229)):** `while not self.encerrar.wait(5.0): self.agenda.salvar()`. Em `salvar()`, grava em `agenda.txt.tmp` e faz `os.replace(temporario, self.caminho)` (escrita atômica).
- **Ordem de travamento no Servidor:** `_mutex_arquivo` → `medico.mutex` (um por vez) → `Registro._mutex`.

#### 2.5 Teste automatizado
- [`testes/teste_agenda.py` (L34–L55)](../testes/teste_agenda.py#L34-L55): dispara **200 threads simultâneas** reservando/confirmando/cancelando no mesmo médico e comprova que nenhum horário é duplicado, a sub-lista continua ordenada e o arquivo salvo recarrega exatamente as consultas confirmadas.

### Perguntas prováveis na demonstração (David)
1. *Em `fila.py`, o que acontece se inverter `_quantidade.acquire()` e `with self._mutex:` em `retirar()`?*
2. *Como duas secretárias agendam para o mesmo médico ao mesmo tempo sem receber o mesmo horário e sem travar o mutex enquanto uma delas pensa?*
3. *O que acontece se a Thread de Persistência rodar enquanto uma secretária ainda não confirmou a proposta?* (Resposta: `salvar()` só grava `if c.confirmada`.)
4. *Qual a ordem de travamento no Servidor e por que não pode haver deadlock entre `salvar()` e `_agendar()`?*

---

## 3. Eduardo — Terminal: Contador de Tempo, Regras de Negócio e Chegada

### Arquivos
- [`clinica/terminal.py` (L1–L261)](../clinica/terminal.py#L1-L261)
- [`clinica/janela_terminal.py`](../clinica/janela_terminal.py) (L1–L158)

### Requisitos do enunciado atendidos aqui
- **Seção 4 (Contador de Tempo):** contador inteiro de `0` (08:00) a `10` (18:00), mantido no processo Terminal e compartilhado com proteção entre suas threads.
- **Seção 2 (itens 1, 3, 4, 5, 6):** 1 dia com reinicialização ao final; almoço `12:00–14:00` (`4–5`); após `17:00` (`contador >= 9`) nenhuma nova chegada é admitida; sem tolerância de atraso (`horario >= contador`).
- **Seção 5.3.1 e 5.3.2.1:** multilista local de agendados por médico (ordenada por horário), 2 filas de não agendados (prioritária e comum), controle de **4 vagas por turno** para o plantonista (manhã `0–3`, tarde `6–9`), consulta `(X, D)` ao Servidor.
- **Seção 8.8.4:** GUI do Terminal mostrando Contador de Tempo, estado das filas, atendimentos em andamento e mensagens, sem bloquear as threads de sincronização.

### Como funciona no código

#### 3.1 Recursos compartilhados do Terminal ([`clinica/terminal.py` (L87–L109)](../clinica/terminal.py#L87-L109))
- `self.mutex = threading.Lock()` e `self.mudanca = threading.Condition(self.mutex)` protegem: `contador`, `dia`, `vagas_plantonista`, `prioritarios_restantes`, `agendados_admitidos` e `em_atendimento`.
- Filas internas (todas instâncias de `Fila` própria):
  - `self.filas_agendados[medico] = Fila(chave=lambda p: p.horario)` (multilista local ordenada por horário)
  - `self.fila_prioritaria = Fila()` e `self.fila_comum = Fila()` (FIFO)
  - `self.chegadas = Fila()` (desacopla a janela tkinter da Thread Atendimento de Chegada)

#### 3.2 Thread Contador de Tempo ([`clinica/terminal.py` (L153–L186)](../clinica/terminal.py#L153-L186))
```python
# clinica/terminal.py (L153-L167)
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
```
- A cada `--intervalo` segundos, avança o contador e chama `notify_all()` para acordar threads de controle (por exemplo, quando o almoço acaba e o contador vai para `6`).
- Ao atingir `10` (18:00), esvazia todas as filas de espera (`_descartar_pacientes_em_espera()`), mantendo apenas atendimentos já em andamento terminarem.
- No tique seguinte, volta para `0` (08:00) e chama `_preparar_novo_dia()` (vagas `4/4`, `prioritarios_restantes = N`, `agendados_admitidos` vazio).

#### 3.3 Thread Atendimento de Chegada ([`clinica/terminal.py` (L192–L261)](../clinica/terminal.py#L192-L261))
- A janela chama `terminal.registrar_chegada(...)` ([`L132–L134`](../clinica/terminal.py#L132-L134)), que apenas insere em `self.chegadas` e retorna na hora (não trava a GUI).
- `_atender_chegadas()` dorme no semáforo em `self.chegadas.retirar()` até alguém chegar.

**Fluxo Agendado (`_admitir_agendado`, [`L200–L238`](../clinica/terminal.py#L200-L238)):**
```python
# clinica/terminal.py (L201-L238)
with self.mutex:
    dia = self.dia
# Pergunta ao Servidor (X, D) sem segurar o mutex: a resposta pode demorar.
self._pedidos_servidor.put({"tipo": "consultar", "cliente": "terminal", "paciente": paciente.nome, "dia": dia})
consulta = self._conexao_servidor.recv()["consulta"]  # (médico, horário) ou None

with self.mudanca:
    if not recepcao_aberta(self.contador): ...      # bloqueia almoço e >= 17:00
    if consulta is None: ...                        # não tem consulta hoje
    medico, horario = consulta
    if horario < self.contador: ...                 # sem tolerância de atraso!
    if paciente.nome.casefold() in self.agendados_admitidos: ...  # evita duplicata
    self.agendados_admitidos.add(paciente.nome.casefold())
    paciente.horario = horario
    self.filas_agendados[medico].inserir(paciente)
    self.mudanca.notify_all()
```
- **Detalhe crítico de sincronização:** o `mutex` é **solto** antes de mandar a consulta ao Servidor e esperar `recv()`. Se segurasse o `mutex` durante o IPC, o Contador de Tempo e todos os médicos travariam esperando o Servidor!

**Fluxo Não Agendado (`_admitir_nao_agendado`, [`L240–L260`](../clinica/terminal.py#L240-L260)):**
- Adquire `self.mudanca`, verifica `turno(self.contador)` e `recepcao_aberta(self.contador)`.
- Verifica `self.vagas_plantonista[turno_atual] == 0`; se houver vaga, insere em `fila_prioritaria` ou `fila_comum`, decrementa a vaga e chama `self.mudanca.notify_all()`.

#### 3.4 Interface Gráfica do Terminal ([`clinica/janela_terminal.py`](../clinica/janela_terminal.py))
- Roda na thread principal do processo Terminal.
- A cada 200 ms (`atualizar()`, [`L112–L148`](../clinica/janela_terminal.py#L112-L148)), chama `self.terminal.obter_painel()` ([`terminal.py` L136–L147](../clinica/terminal.py#L136-L147)), que tira uma **cópia consistente** de todo o estado sob `self.mutex` e solta o lock imediatamente. Desabilita o botão `Iniciar` fora do horário de recepção aberta.

### Perguntas prováveis na demonstração (Eduardo)
1. *Por que `_admitir_agendado` lê `self.dia` sob `mutex`, solta o `mutex` para falar com o Servidor, e só depois pega `self.mudanca` de novo?*
2. *Onde está garantido que nenhum paciente entra às 17:00 (`contador == 9`), mas quem já entrou às 16:00 com consulta das 17:00 ainda é atendido?* (`recepcao_aberta(9)` é `False`, mas `turno(9)` ainda é `"tarde"`.)
3. *Por que o Terminal precisa de uma fila `self.chegadas` entre a janela e a Thread Atendimento de Chegada?*
4. *O que acontece com os pacientes que ainda estavam na fila quando o contador chega a 10 (18:00)?*

---

## 4. Johan — Terminal: Sincronização das Threads de Controle e Escalonamento N:1

### Arquivos
- [`clinica/terminal.py` (L262–L389)](../clinica/terminal.py#L262-L389)
- [`testes/teste_escalonamento.py`](../testes/teste_escalonamento.py) (L1–L121)

### Requisitos do enunciado atendidos aqui
- **Seção 5.3.2.2:** Thread de Controle da Fila de Agendados aguarda OK do médico, remove a cabeça (menor horário entre os que já chegaram), envia nome; **preserva a disponibilidade do médico** sem perder o sinal nem bloquear indefinidamente.
- **Seção 5.3.2.3:** Thread de Controle das Filas de Não Agendados aguarda OK do plantonista, só seleciona paciente dentro do turno (`0–3` ou `6–9`), bloqueando o plantonista no almoço até o próximo turno, preservando o OK.
- **Seção 5.3.2.4:** Escalonamento de **Múltiplas Filas com Alternância Proporcional (`N:1`)**, incluindo **Exceção 1** (prioritária vazia) e **Exceção 2** (comum vazia).
- **Seção 8.4.3 / 8.5.3:** ordem de travamento documentada e ausência de race conditions, deadlocks e starvation.

### Como funciona no código

#### 4.1 Preservação do `PRONTO`/OK e Variável de Condição (`Condition`)
Em [`clinica/terminal.py` (L266–L298)](../clinica/terminal.py#L266-L298):
```python
# clinica/terminal.py (L266-L280) — uma thread por médico
def _controlar_fila_agendados(self, medico: str) -> None:
    conexao = self._conexoes_medicos[medico]
    fila = self.filas_agendados[medico]
    while self._aguardar_pronto(conexao, medico):
        with self.mudanca:
            while turno(self.contador) is None or fila.vazia():
                self.mudanca.wait()
            paciente = fila.retirar()
            self._iniciar_atendimento(medico, paciente)
        if not self._enviar_paciente(conexao, medico, paciente.nome):
            return
```
- **Por que 1 thread por médico?** Porque `_aguardar_pronto()` chama `conexao.recv()`, que é bloqueante. Se fosse uma única thread para os 5 médicos, um médico ocupado travaria o atendimento dos outros quatro.
- **Como o `PRONTO` nunca se perde?** Quando o médico (ou plantonista) envia `PRONTO`, `_aguardar_pronto()` lê essa mensagem do `Pipe` e retorna `True`. A thread entra em `with self.mudanca:` e, se for almoço (`turno(self.contador) is None`) ou a fila estiver vazia, ela **dorme em `self.mudanca.wait()`**. O `PRONTO` fica "guardado" no próprio estado da thread: assim que o Contador de Tempo muda para `6` (fim do almoço) ou a Thread de Chegada insere um paciente e chama `notify_all()`, a thread acorda, retesta o `while`, retira o paciente e envia pelo `Pipe`.
- **Por que `while` e não `if` no `mudanca.wait()`?** Porque o `notify_all()` pode acordar a thread por outro motivo (ex.: mudou de hora para `5`, ainda é almoço, ou chegou paciente de outro médico). O `while` obriga a reavaliar a condição com o `mutex` readquirido.
- **Por que `fila.retirar()` dentro de `with self.mudanca:` nunca bloqueia?** Porque toda remoção e esvaziamento das filas de pacientes acontece sob o mesmo `self.mutex`. Se `not fila.vazia()` é verdadeiro com o `mutex` na mão, o semáforo da fila com certeza é `>= 1`.

#### 4.2 Protocolo `PRONTO` / `TERMINEI` no lado do Terminal e Ordem de Travamento
- Em [`_aguardar_pronto()` (L325–L343)](../clinica/terminal.py#L325-L343): faz loop em `conexao.recv()`. Se chegar `TERMINEI`, limpa `self.em_atendimento[profissional] = None` sob `self.mutex` e registra o fim da consulta. Quando chegar `PRONTO`, retorna `True`. Se o Front End fechar (`EOFError`/`OSError`), chama `_front_end_fechado()`.
- **Ordem de travamento no Terminal:** `Terminal.mutex` → `Fila._mutex` → `Registro._mutex`. **Nenhuma thread faz `recv()` ou `send()` segurando `mutex`.**

#### 4.3 Escalonamento `N:1` e Exceções 1 e 2 ([`clinica/terminal.py` (L300–L319)](../clinica/terminal.py#L300-L319))
```python
# clinica/terminal.py (L300-L319)
def _escolher_nao_agendado(self) -> Paciente:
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
```
- **Regra geral (`N = 3`):** `prioritarios_restantes` começa em `3`. A cada prioritário chamado, decrementa (`3 → 2 → 1 → 0`). Quando chega a `0` e há comum, chama 1 comum e volta para `3` → `P1, P2, P3, C1, P4...`.
- **Exceção 1 (prioritária vazia):** chama comuns em sequência (`C1, C2...`) e mantém `prioritarios_restantes = N`. Se chegar `P1`, na próxima vez o primeiro `if` é falso e `P1` é chamado imediatamente, iniciando um bloco completo de `N` prioritários (`C1, C2, P1, P2, P3, C3...`).
- **Exceção 2 (comum vazia):** quando `prioritarios_restantes` chega a `0` e não há comuns, reseta para `N` e já decrementa para `N - 1` chamando o próximo prioritário. Se `C1` chegar durante esse novo bloco, ele entra na "reserva" e só é chamado quando o bloco atual de `N` terminar (`P1, P2, P3, P4, P5, P6, C1...`).

#### 4.4 Testes automatizados
- [`testes/teste_escalonamento.py` (L34–L114)](../testes/teste_escalonamento.py#L34-L114): valida exatamente `testar_regra_geral()`, `testar_excecao_1()`, `testar_excecao_2()`, `testar_almoco_e_ok_preservado()` (incluindo fechamento do Front End) e `testar_fim_do_dia()`.

### Perguntas prováveis na demonstração (Johan)
1. *Como você garante que o `PRONTO` do plantonista no horário de almoço não se perde nem causa espera ativa?*
2. *Por que usar `while turno(...) is None or fila.vazia(): self.mudanca.wait()` em vez de `if`?*
3. *Explique passo a passo o que acontece na Exceção 2 com `N = 3` quando já foram chamados 4 prioritários sem nenhum comum e então chega `C1`.*
4. *Por que não existe risco de deadlock entre o `mutex` do Terminal e o `_mutex` interno de `Fila`?*

---

## 5. Jonathan — Programa Secretaria e Front Ends (Médicos e Plantonista)

### Arquivos
- [`clinica/secretaria.py`](../clinica/secretaria.py) (L1–L131)
- [`clinica/medico.py`](../clinica/medico.py) (L1–L47)
- [`clinica/plantonista.py`](../clinica/plantonista.py) (L1–L17)

### Requisitos do enunciado atendidos aqui
- **Seção 5.2 (Programa Secretaria):** ao menos 3 processos independentes; envia `(X, Y)` ao Servidor, recebe proposta de horário livre, confirma (afirmativa) ou recusa (negativa), encerra sessão em caso de recusa; **não tem acesso ao Contador de Tempo** e não decide com base nele.
- **Seção 5.4 (Front End dos Médicos):** 1 processo por médico (5 processos); protocolo explícito `"terminei, estou livre"` (envia `PRONTO`, recebe paciente, simula atendimento com duração **menor** que 1 tique do Contador de Tempo, envia `TERMINEI`, fecha o ciclo).
- **Seção 5.5 (Front End do Plantonista):** 1 único processo; mesmo ciclo do médico, mas conversando com a Thread de Controle das Filas de Não Agendados e com atendimento de **1 hora simulada** (1 tique).

### Como funciona no código

#### 5.1 Programa Secretaria — Threads e Filas Internas ([`clinica/secretaria.py` (L24–L125)](../clinica/secretaria.py#L24-L125))
Cada processo de Secretária tem a **thread principal** (janela tkinter) e cria uma **Thread Pedido** (`_enviar_pedido`) por agendamento para não travar a interface durante o IPC.

A comunicação interna entre a janela e a Thread Pedido usa **3 instâncias da `Fila` própria** (sem `queue.Queue`):
- `self._propostas`: Thread Pedido → janela (texto do horário proposto).
- `self._decisoes`: janela → Thread Pedido (`True` = Aceitar, `False` = Recusar).
- `self._sessoes_encerradas`: Thread Pedido → janela (libera o botão `"Pedir horário"`).

```python
# clinica/secretaria.py (L81-L104)
def _enviar_pedido(self, paciente: str, medico: str) -> None:
    self._pedidos.put(
        {"tipo": "agendar", "cliente": self._cliente, "paciente": paciente, "medico": medico}
    )
    try:
        proposta = self._conexao.recv()["horario_livre"]  # (dia, horário) ou None
        if proposta is None:
            ...
        else:
            dia, horario = proposta
            self._propostas.inserir(f"{paciente}: {dia:%d/%m/%Y} às {formatar_horario(horario)}")
            aceito = self._decisoes.retirar()  # dorme no semáforo até a secretária decidir
            self._conexao.send(aceito)
            if self._conexao.recv()["agendado"]:
                self.registro.adicionar(f"Consulta de {paciente} agendada com {medico}.")
            else:
                self.registro.adicionar("Proposta recusada; sessão encerrada.")
    except (EOFError, OSError):
        self.registro.adicionar("Conexão com o Servidor encerrada.")
    self._sessoes_encerradas.inserir(True)
```
- **Por que esperar a confirmação final `self._conexao.recv()["agendado"]`?** Garante que o botão `"Pedir horário"` só seja reabilitado depois que a Thread Atendente do Servidor terminou de usar o `Pipe` exclusivo daquela secretária. Assim nunca existem duas sessões misturando mensagens no mesmo `Pipe`.
- **Sincronização na espera humana:** `self._decisoes.retirar()` bloqueia a Thread Pedido no semáforo da `Fila` (zero espera ativa), enquanto a janela continua responsiva (`atualizar()` a cada 200 ms) até o usuário clicar em `Aceitar` ou `Recusar` (`_responder()`, [`L119–L124`](../clinica/secretaria.py#L119-L124)).

#### 5.2 Front End dos Médicos e do Plantonista ([`clinica/medico.py`](../clinica/medico.py) e [`clinica/plantonista.py`](../clinica/plantonista.py))
Ambos reutilizam `executar_front_end()` ([`clinica/medico.py` (L21–L43)](../clinica/medico.py#L21-L43)):

```python
# clinica/medico.py (L27-L47)
def atender_pacientes() -> None:
    try:
        while True:
            conexao.send(PRONTO)
            registro.adicionar("Pronto: aguardando o próximo paciente.")
            paciente = conexao.recv()
            duracao = duracao_da_consulta()
            registro.adicionar(f"Atendendo {paciente} ({duracao:.1f} s).")
            time.sleep(duracao)  # atendimento simulado por atraso
            conexao.send(TERMINEI)
            registro.adicionar(f"Terminou o atendimento de {paciente}.")
    except (EOFError, OSError):
        registro.adicionar("Conexão com o Terminal encerrada.")
```
- **Separação janela vs IPC:** a thread `atendimento` roda o loop bloqueante (`recv()` + `sleep()`), enquanto a thread principal roda `abrir_janela_de_registro()` para a janela nunca congelar.
- **Protocolo explícito em duas mensagens:** `TERMINEI` avisa o Terminal que o atendimento anterior acabou (limpando a coluna "Em atendimento" na janela do Terminal); em seguida, `PRONTO` pede o próximo paciente.
- **Diferença entre Médico e Plantonista:**
  - Médico ([`clinica/medico.py` L45–L47](../clinica/medico.py#L45-L47)): duração aleatória `random.uniform(0.6, 0.9) * intervalo` (sempre menor que 1 tique, conforme Seção 5.4).
  - Plantonista ([`clinica/plantonista.py` L15–L17](../clinica/plantonista.py#L15-L17)): duração fixa `intervalo` (1 hora simulada = 1 tique, conforme Seção 5.5).

### Perguntas prováveis na demonstração (Jonathan)
1. *Como a janela da Secretária continua responsiva enquanto espera o Servidor responder e enquanto o usuário decide aceitar ou recusar?*
2. *Por que o Servidor envia uma segunda resposta `{"agendado": aceito}` no fim da sessão da Secretária?*
3. *Por que o protocolo dos Front Ends manda duas mensagens (`TERMINEI` e `PRONTO`) em vez de uma só?*
4. *O que acontece se um médico ou o plantonista estiver no meio de `time.sleep(duracao)` quando o relógio bate 12:00 (almoço) ou 18:00 (fim do expediente)?* (Resposta: ele termina a consulta em andamento, manda `TERMINEI` e `PRONTO`, e então fica bloqueado no Terminal esperando o próximo turno — atendendo à Premissa 3.)

---

## Checklist Rápido para a Demonstração (todos devem saber)

- **Como rodar:** `python3 main.py --intervalo 5` (ou `--intervalo 2` para demonstração mais rápida; `--nova-agenda` para gerar consultas para o dia de hoje).
- **Como rodar os testes automáticos:**
  ```bash
  python3 -m testes.teste_escalonamento
  python3 -m testes.teste_agenda
  python3 -m testes.teste_integracao
  ```
- **Regra de ouro de sincronização no projeto inteiro:** nenhuma thread faz IPC (`recv`/`send`/`put`/`get`) segurando um `mutex`, e todas as filas internas usam `clinica/fila.py` (mutex + semáforo próprios).
