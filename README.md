# Sistema de Agendamento e Atendimento em Clínica

Trabalho prático de INE5611 (Sistemas Operacionais, UFSC): sistema concorrente
com 5 programas em processos independentes (Servidor, Secretárias, Terminal,
Front Ends dos médicos e do plantonista). A arquitetura e as decisões de
sincronização estão em [docs/arquitetura.md](docs/arquitetura.md).

## Requisitos

Python 3.10+ com tkinter. Não há dependências externas.

## Como executar

```bash
python3 main.py                  # 1 hora simulada = 5 s, N = 3, 3 secretárias
python3 main.py --intervalo 2    # modo acelerado
python3 main.py --n 2 --secretarias 4
python3 main.py --nova-agenda    # recria agenda.txt com consultas de exemplo para hoje
python3 main.py --tela 1920x1080 # com vários monitores (ver abaixo)
```

Abrem-se 11 janelas, em grade: Terminal, Servidor, 3 Secretárias, 5 médicos e o
Plantonista. O sistema funciona enquanto a janela do **Terminal** estiver aberta;
feche-a para encerrar tudo (o Servidor grava a agenda antes de sair).

Se `agenda.txt` não existir, ele é criado com consultas para **hoje** (Ana, Bruno,
Caio, Duda, Enzo, Fabi, Gil, Hana, Ivo, Juca e Lia) e amanhã (Mara e Nico). Num
outro dia, use `--nova-agenda` para ter consultas no dia corrente.

### Vários monitores ou gerenciador de janelas lado a lado

- Com vários monitores, o tkinter enxerga todos como uma tela só: informe o
  tamanho de um monitor com `--tela LARGURAxALTURA`.
- Em gerenciadores lado a lado (ex.: Hyprland), as janelas precisam flutuar para
  respeitar a grade. Todas usam a classe `Clinica`; no Hyprland:
  `o.window("^Clinica$", { float = true })`.

## Testes

Rodam sem abrir janelas, a partir da raiz do projeto:

```bash
python3 -m testes.teste_escalonamento  # política N:1 e exceções, almoço, OK preservado, 18h/reinício
python3 -m testes.teste_agenda         # busca, primeiro horário livre, 200 pedidos simultâneos, arquivo
python3 -m testes.teste_integracao     # processos reais: secretária, Servidor, Terminal e Front Ends
```
