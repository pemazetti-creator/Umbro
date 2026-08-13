# Umbro

O Umbro é o **backend** de um sistema de armazenamento e catalogação de arquivos de texto. Ele utiliza um bot do Discord como interface de armazenamento e uma LLM local (via [Ollama](https://ollama.com)) para gerar automaticamente os metadados dos arquivos.

> A interface de usuário do projeto é o [**Atlas**](#) *(https://github.com/pemazetti-creator/Atlas/tree/main)*, mantida em repositório separado. O Umbro cuida apenas do recebimento, classificação, criptografia, armazenamento e catalogação dos arquivos — quem consome esses dados (via `titulos.json` ou outra integração) é o Atlas.

O sistema recebe arquivos `.txt`, criptografa seu conteúdo e armazena o arquivo criptografado em um canal do Discord de acordo com seu nível de classificação. Cada arquivo recebe um identificador próprio, utilizado para relacioná-lo aos seus respectivos metadados.

## Funcionamento

O fluxo do Umbro é:

```
Arquivo .txt → Bot do Discord → Extração/Classificação (LLM) → Criptografia → Armazenamento no canal correspondente → Metadados (JSON)
```

1. O usuário envia um arquivo `.txt` como anexo em uma DM com o bot ou em qualquer canal onde ele tenha permissão de leitura.
2. O bot lê o conteúdo do arquivo e gera um identificador único (`id_arquivo`).
3. O sistema tenta extrair um título já existente no próprio texto (heading Markdown `#` ou uma linha `Título: ...`/`Title: ...` nas primeiras linhas).
   - Se encontrar um título, apenas a **classificação** é pedida à LLM.
   - Se não encontrar, a LLM gera **classificação e título** ao mesmo tempo.
4. A LLM (rodando localmente via Ollama) analisa uma amostra do texto (primeiras 600 e últimas 300 palavras, para textos longos) e retorna uma resposta estruturada (JSON Schema) com a classificação — e o título, quando aplicável.
5. O conteúdo do arquivo é criptografado com Fernet (chave derivada via PBKDF2‑HMAC-SHA256 a partir de uma senha definida em `.env`).
6. O arquivo criptografado é enviado ao canal do Discord correspondente à classificação atribuída.
7. A LLM gera de 8 a 15 termos-chave (tags) relacionados ao conteúdo.
8. O registro de metadados é adicionado a `titulos.json`.

> Observação: o comando `!umbro` **não é obrigatório** para o processamento — ele apenas envia uma DM instruindo o usuário a mandar o `.txt`. Qualquer mensagem com um anexo `.txt`, em DM ou em canal acessível ao bot, já é processada automaticamente.

## Metadados

Cada arquivo processado com sucesso gera um registro no formato:

```json
{
    "id": "3fcefa6f",
    "titulo": "Exemplo de título gerado automaticamente",
    "id_message": 1534930010824118303,
    "classificacao": "INFORMATIVO",
    "termo": [
        "exemplo",
        "história",
        "política",
        "pesquisa"
    ]
}
```

| Campo           | Descrição                                                                 |
|------------------|----------------------------------------------------------------------------|
| `id`             | Identificador do arquivo (8 caracteres hexadecimais aleatórios).           |
| `titulo`         | Título extraído do texto ou gerado pela LLM.                               |
| `id_message`     | ID da mensagem do Discord onde o arquivo criptografado (`.enc`) está armazenado. |
| `classificacao`  | Nível de risco de divulgação atribuído pela LLM (ver tabela abaixo).       |
| `termo`          | Lista de palavras-chave geradas pela LLM para facilitar a busca.           |

Todos os registros ficam em `titulos.json`, na raiz do projeto.

## Classificação e roteamento de canais

A LLM classifica cada documento em um dos cinco níveis abaixo, e o arquivo criptografado é enviado ao canal do Discord correspondente (definido via variável de ambiente):

| Classificação | Variável de ambiente | Descrição                                   |
|----------------|-----------------------|-----------------------------------------------|
| `INFORMATIVO`  | `INFORMATIVO`         | Conteúdo de baixo risco / uso geral.          |
| `DENSO`        | `DENSO`               | Conteúdo extenso ou tecnicamente denso.       |
| `SENSIVEL`     | `SENSIVEL`             | Conteúdo com informações sensíveis.           |
| `RESTRITO`     | `RESTRITO`             | Acesso deve ser restrito. **Fallback padrão** em caso de dúvida da LLM. |
| `SELADO`       | `SELADO`               | Nível máximo de restrição.                    |

Se o canal correspondente à classificação não for encontrado, o arquivo não é enviado nem catalogado (fica registrado apenas em log de erro no console).

## Tecnologias

* **Python 3**
* [discord.py](https://discordpy.readthedocs.io/) — interface com a API do Discord
* [Ollama](https://ollama.com) — execução local da LLM (modelo padrão: `qwen2.5:7b-instruct`)
* `cryptography` — criptografia simétrica (Fernet + PBKDF2HMAC)
* `python-dotenv` — carregamento de variáveis de ambiente
* JSON — armazenamento dos metadados e schemas estruturados para saída da LLM

## Estrutura

```
Umbro/
├── Cogs/
│   ├── Coleta.py        # Processamento, classificação, criptografia e catalogação
│   └── Logs.py          # Log de mensagens por usuário
├── Logs_/
│   └── numeracao.txt    # Contador sequencial usado nos logs de usuário
├── .env.example
├── .gitignore
├── Core.py              # Ponto de entrada do bot
├── README.md
├── salt.bin              # Salt usado na derivação da chave (gerado automaticamente)
└── titulos.json          # Metadados dos arquivos catalogados (gerado automaticamente)
```

## Configuração

### 1. Pré-requisitos

- Python 3.10+
- Um bot do Discord criado no [Discord Developer Portal](https://discord.com/developers/applications), com o **Message Content Intent** habilitado
- [Ollama](https://ollama.com) instalado e rodando localmente, com o modelo baixado:
  ```bash
  ollama pull qwen2.5:7b-instruct
  ```

### 2. Dependências

```bash
pip install -r requirements.txt
```

### 3. Variáveis de ambiente

Copie `.env.example` para `.env` e preencha os valores:

```env
# Token do bot Discord
DISCORD_TOKEN = ""

# Modelo da LLM (deve estar disponível no Ollama local)
LLM_MODEL = 'qwen2.5:7b-instruct'

# Senha usada para derivar a chave de criptografia (Fernet/PBKDF2)
SENHA_UMBRO = "troque-por-uma-senha-forte"

# IDs dos canais do Discord, um por nível de classificação
INFORMATIVO = 1234567890123456789
DENSO = 1234567890123456789
SENSIVEL = 1234567890123456789
RESTRITO = 1234567890123456789
SELADO = 1234567890123456789
```

### 4. Executando

```bash
python Core.py
```

Ao iniciar, o bot carrega automaticamente todos os cogs presentes em `Cogs/`.

## Uso

- Envie `!umbro` em DM para receber instruções.
- Envie diretamente um arquivo `.txt` como anexo, em DM ou em qualquer canal onde o bot tenha permissão — o processamento é automático, não é necessário nenhum comando adicional.

## Logs

O cog `Logs` registra, por usuário, as mensagens enviadas (conteúdo de texto ou nome do arquivo anexado) em um arquivo `log_de_<usuário>.log`. Cada novo usuário recebe um identificador sequencial (`USER-LOG_0000001`, `USER-LOG_0000002`, ...), controlado por `Logs_/numeracao.txt`.

## Segurança

- O conteúdo dos arquivos `.txt` é criptografado com **Fernet**, usando uma chave derivada via **PBKDF2-HMAC-SHA256** a partir da senha definida em `SENHA_UMBRO` combinada com um *salt* aleatório.
- O *salt* é gerado na primeira execução e persistido em `salt.bin` — esse arquivo é necessário para descriptografar os dados existentes e deve ser tratado com o mesmo cuidado que uma credencial (backup seguro, fora do controle de versão).
- Tokens, chaves e senhas não devem ser incluídos no repositório — todos ficam em `.env`, que é ignorado pelo Git via `.gitignore`.
- **Atenção:** atualmente `salt.bin` e `titulos.json` não constam no `.gitignore`. Como `titulos.json` guarda metadados (não o conteúdo original) e `salt.bin` é necessário para a descriptografia, avalie se algum dos dois deve ser versionado, ignorado ou tratado como dado sensível conforme o seu caso de uso.

## Status

O Umbro está em desenvolvimento. A implementação atual cobre o recebimento, classificação, criptografia, armazenamento e catalogação automatizada dos arquivos, além de logging por usuário.

### Possíveis melhorias futuras
- Comando para busca/recuperação e descriptografia de um arquivo já catalogado a partir do seu `id`.
- Garantir a limpeza do arquivo temporário `.enc` mesmo quando a classificação não corresponde a nenhum canal configurado.
