# apex-code

CLI agêntica em Python para codificação diária: um sistema composto que combina roteamento de modelos, edição cirúrgica de código, mapeamento do repositório por AST, execução em sandbox e integração com ferramentas externas via MCP.

## O que é

O apex-code não é um modelo de linguagem novo. Ele é a camada de orquestração em volta de modelos que já existem (locais ou em nuvem), organizada para responder rápido em tarefas rotineiras e pensar fundo em tarefas complexas, sempre com verificação automática do que foi alterado.

O fluxo principal roda em três papéis:

1. **Arquiteto** (modelo profundo, somente leitura): inspeciona o mapa do repositório, lê trechos relevantes, consulta servidores MCP e devolve um plano em JSON com subtarefas de escopo disjunto.
2. **Codificadores** (modelo rápido, em paralelo): executam as subtarefas ao mesmo tempo, aplicando mudanças pontuais com `patch_file`.
3. **Revisor** (modelo profundo): analisa o `git diff` em paralelo com a execução dos testes no sandbox. Se reprovar, um codificador de correção é acionado e o ciclo se repete até o limite configurado.

## Arquitetura

### Camada 1: Roteamento cognitivo

Cada papel usa um nível (`tier`) de modelo:

- `fast`: autocomplete, refatorações simples, leitura de logs, geração de testes e aplicação de diffs.
- `deep`: planejamento arquitetural, depuração complexa, revisão de segurança e revisão final.

A troca de provedor é só uma troca de perfil no YAML, porque todas as chamadas passam pelo LiteLLM: Ollama e vLLM locais, ou Gemini, Claude e OpenAI na nuvem.

### Camada 2: Edição cirúrgica por diffs

Em vez de reescrever arquivos inteiros, o agente emite blocos exatos de busca e substituição (`search_block` e `replace_block`). Se o bloco não existir ou aparecer mais de uma vez, a operação é recusada com erro explícito. Isso reduz tokens, latência e o risco de regressões fora do escopo.

### Camada 3: Loop Plan, Act, Verify

Nenhuma alteração é dada como pronta sem verificação: depois de editar, o sistema roda o comando de teste configurado dentro do sandbox, entrega diff e resultado ao Revisor e só conclui com aprovação. Sem comando de teste definido, o padrão é `git status --short` e o plano do Arquiteto pode sugerir um comando melhor.

### Componentes de apoio

- **Mapa AST (Tree-sitter):** varre o repositório e extrai só assinaturas de classes, funções, métodos, interfaces e tipos, com número de linha. O mapa substitui o envio de arquivos inteiros e economiza a maior parte dos tokens de contexto.
- **Prompt caching:** o mapa AST e os arquivos centrais fixados (`pinned_files`) formam um prefixo estático e imutável no topo do contexto. Com `enable_cache_control` ativo, esse prefixo vai como bloco `cache_control: ephemeral` (Claude e Gemini); nos demais provedores, a ordem determinística do prefixo aproveita o cache automático de prefixo (OpenAI, vLLM e Ollama).
- **Sandbox Docker efêmero:** comandos rodam em container descartável com rede desligada por padrão, limites de CPU, memória e PIDs e `--cap-drop=ALL`. Sem Docker, é possível desligar o sandbox e executar no host.
- **MCP (Model Context Protocol):** servidores externos são declarados em `.apex/mcp.json`, conectados na inicialização e as ferramentas descobertas são expostas aos agentes com o prefixo `mcp__<servidor>__<ferramenta>`. O exemplo incluído traz GitHub, Linear, Postgres somente leitura e Context7, todos desligados por padrão.

## Estrutura de pastas

```text
apex-code/
├── pyproject.toml
├── .apex/
│   └── mcp.json            # Exemplo de servidores MCP (cópia do padrão do config.py)
└── src/
    └── apex/
        ├── __init__.py     # Stub mínimo com a versão do pacote
        ├── config.py       # Perfis local e nuvem, sandbox e contexto (Pydantic + YAML)
        ├── ast_map.py      # Mapeamento do repositório por AST (Tree-sitter)
        ├── sandbox.py      # Ferramentas de workspace e execução em Docker efêmero
        ├── mcp_hub.py      # Cliente multi-MCP: descoberta e roteamento de ferramentas
        ├── context.py      # Prefixo estático para prompt caching
        ├── orchestrator.py # Arquiteto, Codificadores em paralelo e Revisor
        └── cli.py          # CLI Typer: apex init, apex map, apex run
```

## Requisitos

- Python 3.11 ou superior.
- Docker instalado e acessível no `PATH`, se o sandbox ficar ligado (padrão).
- Para o modo local: Ollama ou vLLM em execução.
- Para o modo nuvem: chave de API do provedor escolhido, via variável de ambiente.
- Para os servidores MCP do exemplo: Node.js com `npx`, apenas nos servidores que forem habilitados.

## Instalação

```bash
cd apex-code
pip install -e .
```

Isso instala as dependências (LiteLLM, MCP, Tree-sitter, Typer, Rich, PyYAML e Pydantic) e cria o comando global `apex`.

## Configuração

Inicialize a pasta de configuração dentro do projeto alvo:

```bash
cd /caminho/do/seu-projeto
apex init
```

São criados dois arquivos em `.apex/`:

- `config.yaml`: perfil ativo, modelos `fast` e `deep` de cada perfil, opções do sandbox (imagem, rede, CPU, memória) e arquivos fixados no cache de prompt.
- `mcp.json`: servidores MCP, cada um com `enabled`, `command`, `args` e `env`.

Perfis disponíveis no arquivo padrão: `local_ollama`, `local_vllm`, `gemini`, `claude` e `openai`. O perfil padrão é `gemini`.

### Variáveis de ambiente

Nenhuma chave fica gravada no código ou nos arquivos de configuração. Os nomes esperados são:

| Variável | Uso |
|---|---|
| `GEMINI_API_KEY` | Provedor Gemini no modo nuvem |
| `ANTHROPIC_API_KEY` | Provedor Claude no modo nuvem |
| `OPENAI_API_KEY` | Provedor OpenAI no modo nuvem |
| `GITHUB_TOKEN` | Servidor MCP do GitHub (referenciado no `mcp.json`) |
| `DATABASE_RO_URL` | Servidor MCP do Postgres somente leitura (referenciado no `mcp.json`) |

Valores no formato `${NOME}` dentro do `.apex/mcp.json` são expandidos a partir do ambiente na inicialização.

## Uso básico

Inspecionar o mapa AST que será enviado como contexto:

```bash
apex map
```

Executar uma tarefa no modo nuvem:

```bash
export GEMINI_API_KEY="sua-chave"
apex run "Corrija o bug de concorrência no checkout e adicione testes" --test "pytest -q"
```

Executar 100% local com Ollama:

```bash
ollama pull qwen2.5-coder:14b
ollama pull deepseek-r1:32b
apex run "Refatore o módulo de autenticação para usar async/await" --profile local_ollama
```

Outras opções úteis do `apex run`: `--profile` (`-p`) troca o perfil sem editar o YAML e `--no-sandbox` desliga o container Docker e executa os comandos no host.

## Estado atual e limitações

Transparência sobre o ponto em que o projeto está:

- É um **protótipo funcional em estrutura**, montado a partir de uma arquitetura proposta em conversa com IA e revisado para importar, compilar e expor a CLI corretamente.
- O fluxo completo (Arquiteto, Codificadores e Revisor) **não foi exercitado de ponta a ponta** nesta etapa, porque depende de serviços externos: um provedor de LLM acessível (local ou nuvem), Docker em execução e, para MCP, os servidores Node correspondentes.
- Os servidores MCP do exemplo vêm **desligados por padrão** e a expansão de variáveis usa string vazia quando a variável não existe, o que faz o servidor correspondente falhar ao conectar se for habilitado sem o ambiente preparado.
- A qualidade do plano e das edições depende dos modelos configurados em cada perfil; os nomes de modelos no YAML padrão são os sugeridos na proposta original e podem precisar de ajuste conforme o catálogo atual de cada provedor.
- Ainda **não há suíte de testes automatizados** do próprio apex-code, nem tratamento para retentativas com backoff nas chamadas ao provedor.
- O `__init__.py` é um stub mínimo com a versão do pacote: a conversa original citava o arquivo na estrutura, mas não trazia o código dele.
