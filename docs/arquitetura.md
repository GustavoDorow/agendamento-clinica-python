# Arquitetura e decisões de projeto

Sistema concorrente com 5 programas em processos independentes, que se comunicam
por `multiprocessing.Pipe` e `multiprocessing.Queue`.

## Arquivos

```
main.py                 cria os canais e dispara um processo por instância de programa
clinica/
  servidor.py           Programa Servidor: multilista da agenda, threads por pedido, persistência
  secretaria.py         Programa Secretaria
  terminal.py           Programa Terminal: Contador de Tempo, filas e threads de controle
  janela_terminal.py    janela do Terminal
  medico.py             Programa Front End dos Médicos
  plantonista.py        Programa Front End do Plantonista
  fila.py               fila interna feita pelo grupo (lista + mutex + semáforo)
  comum.py              constantes, horários, protocolo e Registro de mensagens
  janelas.py            grade de janelas e peças de interface compartilhadas
testes/                 testes automáticos (como rodar: README)
docs/                   esta documentação
```

## Janelas

Cada processo tem sua própria janela (Seção 8.5.1 do enunciado), e as 11 janelas
são posicionadas numa grade que ocupa a tela inteira (`clinica/janelas.py`):

```
┌───────────────────┬──────────────┬──────────────┐
│                   │   Servidor   │ Secretária 1 │
│     Terminal      ├──────────────┼──────────────┤
│                   │ Secretária 2 │ Secretária 3 │
├──────┬──────┬─────┴┬──────┬──────┴┬─────────────┤
│ Méd1 │ Méd2 │ Méd3 │ Méd4 │ Méd5  │ Plantonista │
└──────┴──────┴──────┴──────┴───────┴─────────────┘
```

## Comunicação entre processos

```
Secretária i ──(X, Y)── pedidos (Queue) ──> Servidor ──horário livre── pipe i ──> Secretária i
Secretária i ──sim/não── pipe i ──> Servidor ──confirmação final── pipe i ──> Secretária i
Terminal ─────(X, D)─── pedidos (Queue) ──> Servidor ──(Y, horário)── pipe ──> Terminal
Front End ────PRONTO / TERMINEI── pipe ──> Terminal ──nome do paciente── pipe ──> Front End
```

Cada cliente do Servidor tem um pipe só seu e faz um pedido por vez. A secretária
só faz um novo pedido depois da confirmação final, então a Thread Atendente que
cuida do pedido é a única usando aquele pipe.

## Threads e sincronização

### Terminal (`clinica/terminal.py`)

| Thread | O que faz |
|---|---|
| Contador de Tempo | a cada `--intervalo` s incrementa o contador e faz `notify_all`; em 10 descarta quem ainda espera; no tique seguinte reinicia o dia (contador = 0, vagas = 4/4) |
| Atendimento de Chegada | dorme no semáforo da fila `chegadas` até a janela registrar alguém; consulta o Servidor e insere o paciente na fila certa |
| Controle da Fila de Agendados (uma por médico) | recebe o PRONTO do médico, espera haver paciente dentro do expediente, retira a cabeça e envia o nome |
| Controle das Filas de Não Agendados | recebe o PRONTO do plantonista, espera haver paciente dentro do turno, escolhe pela política N:1 e envia o nome |
| principal | janela tkinter, que só lê cópias do estado a cada 200 ms |

- **`mutex`** (Lock): protege contador, dia, vagas do plantonista, contador de
  prioritários e quem está em atendimento.
- **`mudanca`** (Condition sobre o mesmo `mutex`): avisa que o contador mudou ou que
  entrou paciente numa fila. As threads de controle esperam em
  `while not condição: mudanca.wait()`, então não há espera ativa nem sinal perdido.
- **`Fila`** (`fila.py`): lista com mutex próprio e um semáforo que conta os itens;
  `retirar()` dorme no semáforo enquanto a fila está vazia. A Thread de Chegada
  dorme assim na fila `chegadas`. Nas filas de pacientes, as threads de controle
  só chamam `retirar()` depois de ver a fila não vazia com o `mutex` adquirido
  (precisam esperar também pelo turno, o que é feito na variável de condição),
  então ali `retirar()` nunca bloqueia.

O PRONTO de um médico é consumido do pipe e a thread de controle fica esperando na
variável de condição: a disponibilidade não se perde e o médico é chamado assim que
houver paciente. Fora do expediente (contador 4, 5 e 10) ninguém é chamado.

**Ordem de travamento:** `mutex` do Terminal → mutex de uma `Fila` → mutex do
`Registro`. Nenhuma thread espera por mensagem de outro processo segurando o `mutex`.

### Escalonamento dos não agendados (Seção 5.3.2.4)

`prioritarios_restantes` começa em N. Escolhe-se prioritário e decrementa; ao
chegar a 0, escolhe-se um comum e volta a N. Se não há prioritários, chama-se
comum e o contador volta a N (exceção 1). Se não há comuns quando é a vez deles,
começa outro bloco de N prioritários (exceção 2).

### Servidor (`clinica/servidor.py`)

| Thread | O que faz |
|---|---|
| Principal (recepção) | lê a Queue de pedidos e cria uma Thread Atendente por pedido |
| Atendentes | tratam um pedido e terminam |
| Persistência | a cada 5 s grava as consultas confirmadas em `agenda.txt` |
| principal do processo | janela de mensagens |

Cada médico da multilista tem seu próprio mutex: médicos diferentes são agendados
em paralelo e nenhuma thread segura dois mutexes de médico. O horário proposto
fica **reservado** na sub-lista enquanto a secretária decide (sem timeout) e é
confirmado ou removido conforme a resposta. Assim dois pedidos simultâneos nunca
recebem o mesmo horário, e nenhum mutex fica preso esperando a secretária.

**Ordem de travamento:** mutex do arquivo → mutex de um médico → mutex do `Registro`.

### Secretaria e Front Ends

A Thread Pedido da secretária conduz a sessão inteira com o Servidor; a janela só
lhe entrega a decisão (aceitar/recusar) por uma `Fila`, em cujo semáforo a thread
dorme. A Thread de Atendimento dos Front Ends faz a comunicação com o Terminal.
Assim nenhuma janela trava esperando outro processo.

O Front End manda TERMINEI ao fim de cada consulta e PRONTO para pedir o próximo
paciente. A consulta do médico dura entre 60% e 90% de
um tique; a do plantonista, um tique.

## Decisões de projeto

- **Uma Thread de Controle da Fila de Agendados por médico.** Cada uma bloqueia no
  pipe do seu médico, então um médico sem paciente nunca atrasa o OK de outro.
- A janela do Terminal pergunta "comum ou prioritário" no mesmo formulário da chegada;
  a Thread de Chegada só usa essa resposta se houver vaga no turno.
- O dia D do Servidor e do Terminal é a data do computador; o Contador de Tempo
  continua sendo a única unidade de tempo das decisões do Terminal.
- "Próximos 3 meses" = 90 dias a partir de D + 1, com horários 08–11h e 14–17h.
- No contador 10 (18:00) os pacientes que ainda esperam são descartados com
  mensagem; no tique seguinte o dia é reinicializado.
- Não agendados que ainda esperam às 12:00 são atendidos no turno da tarde
  (o plantonista fica "bloqueado até o próximo turno", Seção 5.3.2.3).
- A comparação "horário ≥ contador" usa o contador no momento em que a resposta
  do Servidor chega, como descrito na Seção 5.3.2.1.
- Um paciente agendado só pode registrar chegada uma vez por dia.

## Mensagens (logs)

Cada mensagem aparece na janela do programa e no terminal com o nome do programa e
da thread, por exemplo:

```
[Terminal | controle-agendados-Dr. Alves] [08:00] Dr. Alves chamou Ana.
[Servidor | atendente-3] Terminal: Ana tem consulta com Dr. Alves às 08:00.
```
