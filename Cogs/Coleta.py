import asyncio
import re
import discord
from discord.ext import commands
import secrets
import base64
import os
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
from cryptography.fernet import Fernet
import ollama
import json
from dotenv import load_dotenv
load_dotenv()
#mapeamento de classificação(canal de server do discord)


CANAIS = {
    "INFORMATIVO": int(os.getenv("INFORMATIVO")),
    "DENSO": int(os.getenv("DENSO")),
    "SENSIVEL": int(os.getenv("SENSIVEL")),
    "RESTRITO": int(os.getenv("RESTRITO")),
    "SELADO": int(os.getenv("SELADO"))
}


def enviar(canal: str):
    if canal is None:
        return None
    return CANAIS.get(canal.strip().upper())


def preparar_amostra_para_llm(texto, palavras_inicio=600, palavras_fim=300):
    palavras = texto.split()
    if len(palavras) <= palavras_inicio + palavras_fim:
        return texto

    inicio = " ".join(palavras[:palavras_inicio])
    fim = " ".join(palavras[-palavras_fim:])
    return f"{inicio}\n\n[...trecho omitido...]\n\n{fim}"



RE_HEADING_MD = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")
RE_TITULO_EXPLICITO = re.compile(r"^\s*(t[ií]tulo|title)\s*[:\-]\s*(.+)$", re.IGNORECASE)

#Acha um título nas primeiras 3 linhas do conteúdo do texto, se não tiver é criado pela llm

def extrair_titulo_existente(texto):
    linhas = texto.splitlines()

    # pula linhas em branco no início
    idc = 0
    while idc < len(linhas) and not linhas[idc].strip():
        idc += 1
    if idc >= len(linhas):
        return None

    primeira = linhas[idc].strip()

    # 1) heading markdown
    m = RE_HEADING_MD.match(primeira)
    if m:
        titulo = m.group(1).strip()
        if titulo:
            return titulo

    # 2) "Título: ..." explícito (pode estar nas primeiras linhas do arquivo)
    for candidata in linhas[idc:idc + 3]:
        m = RE_TITULO_EXPLICITO.match(candidata.strip())
        if m:
            titulo = m.group(2).strip().strip('"“”\' ')
            if titulo:
                return titulo

    return None


def dividir_por_paragrafos(texto, max_chars=2000):
    paragrafos = texto.split("\n")
    chunks = []
    atual = ""

    for p in paragrafos:
        if len(atual) + len(p) < max_chars:
            atual += p + "\n"
        else:
            chunks.append(atual)
            atual = p + "\n"

    if atual:
        chunks.append(atual)

    return chunks


def dividir_texto(texto, tamanho=500, sobreposicao=0):
    chunks = []
    inicio = 0
    while inicio < len(texto):
        fim = inicio + tamanho
        chunks.append(texto[inicio:fim])
        inicio += tamanho - sobreposicao
    return chunks


async def perguntar(pergunta, options=None, formato=None):
    opcoes = {'temperature': 0.2}
    if options:
        opcoes.update(options)

    def chamar_ollama():
        kwargs = {
            'model': os.getenv("LLM_MODEL"),
            'messages': [{'role': 'user', 'content': pergunta}],
            'options': opcoes,
        }
        if formato is not None:
            kwargs['format'] = formato
        return ollama.chat(**kwargs)
    response = await asyncio.to_thread(chamar_ollama)
    return response['message']['content']


#Aqui é usado o sistema JSON schema para forçar o qwen a escolher exclusivamente alguma palavra de "PALAVRAS_CLASSIFICACAO"

PALAVRAS_CLASSIFICACAO = ["INFORMATIVO", "DENSO", "SENSIVEL", "RESTRITO", "SELADO"]
CLASSIFICACAO_FALLBACK = "RESTRITO"  #em caso de dúvida, trata como mais sensível, não menos
TITULO_FALLBACK = "Documento sem título"

SCHEMA_CLASSIFICACAO_TITULO = {
    "type": "object",
    "properties": {
        "classificacao": {
            "type": "string",
            "enum": PALAVRAS_CLASSIFICACAO,
        },
        "titulo": {
            "type": "string",
        },
    },
    "required": ["classificacao", "titulo"],
}

SCHEMA_TERMOS = {
"type": "object",
    "properties": {
        "tags": {
            "type": "array",
            "items": {
                "type": "string"
            },
            "maxItems": 15
        }
    },
    "required": ["tags"]
}

#schema só de classificação, usado quando o título já foi extraído do
#próprio texto (extrair_titulo_existente) e não precisa ser pedido à LLM.
SCHEMA_CLASSIFICACAO = {
    "type": "object",
    "properties": {
        "classificacao": {
            "type": "string",
            "enum": PALAVRAS_CLASSIFICACAO,
        },
    },
    "required": ["classificacao"],
}


async def classificar_apenas(resumo_geral, tentativas=2):
    prompt = (
        "Você é um classificador de risco de divulgação.\n\n"
        "Classifique o risco de divulgação do texto abaixo em uma destas "
        "categorias: INFORMATIVO, DENSO, SENSIVEL, RESTRITO, SELADO.\n\n"
        f"Texto:\n<<<{resumo_geral}>>>"
    )

    for tentativa in range(tentativas):
        try:
            resposta = await perguntar(
                prompt,
                options={'temperature': 0.1, 'num_ctx': 4096},
                formato=SCHEMA_CLASSIFICACAO,
            )
            dados = json.loads(resposta)
            classificacao = str(dados.get("classificacao", "")).strip().upper()

            if classificacao not in PALAVRAS_CLASSIFICACAO:
                raise ValueError(f"classificacao fora do enum: {classificacao!r}")
            return classificacao

        except (json.JSONDecodeError, ValueError, KeyError) as e:
            print(f"[Coleta] Tentativa {tentativa + 1}: saída inválida ({e}) -> {resposta!r}")

    print(f"[Coleta] Todas as tentativas falharam, usando fallback ({CLASSIFICACAO_FALLBACK})")
    return CLASSIFICACAO_FALLBACK


async def classificar_e_titular(resumo_geral, tentativas=2):
    prompt = (
        "Você é um classificador de risco de divulgação e editor de jornal.\n\n"
        "1) Classifique o risco de divulgação do texto abaixo em uma destas "
        "categorias: INFORMATIVO, DENSO, SENSIVEL, RESTRITO, SELADO.\n"
        "2) Escreva uma manchete clara e natural em português (máx. 12 palavras) "
        "que reflita o tema principal do texto.\n\n"
        f"Texto:\n<<<{resumo_geral}>>>"
    )

    for tentativa in range(tentativas):
        try:
            resposta = await perguntar(
                prompt,
                options={'temperature': 0.1, 'num_ctx': 4096},
                formato=SCHEMA_CLASSIFICACAO_TITULO,
            )
            dados = json.loads(resposta)
            classificacao = str(dados.get("classificacao", "")).strip().upper()
            titulo = str(dados.get("titulo", "")).strip().strip('"“”\' ')

            if classificacao not in PALAVRAS_CLASSIFICACAO:
                raise ValueError(f"classificacao fora do enum: {classificacao!r}")
            if not titulo:
                raise ValueError("titulo vazio")

            #normaliza para no máximo 12 palavras mesmo se o modelo passar um pouco
            titulo = " ".join(titulo.split()[:12])
            return classificacao, titulo

        except (json.JSONDecodeError, ValueError, KeyError) as e:
            print(f"[Coleta] Tentativa {tentativa + 1}: saída inválida ({e}) -> {resposta!r}")

    print(f"[Coleta] Todas as tentativas falharam, usando fallback "
          f"({CLASSIFICACAO_FALLBACK} / {TITULO_FALLBACK!r})")
    return CLASSIFICACAO_FALLBACK, TITULO_FALLBACK

async def criar_termos(resumo_geral, tentativas=2):
    prompt = (
        "Você é um arquivista especializado em catalogação de documentos.\n\n"
        "Analise o texto abaixo e gere entre 8 e 15 palavras-chave úteis para pesquisa.\n"
        "As palavras-chave devem ser específicas, relevantes e facilitar a localização do documento.\n"
        "Evite termos genéricos e não invente informações.\n\n"
        f"Texto:\n<<<{resumo_geral}>>>"
    )

    for tentativa in range(tentativas):
        try:
            resposta = await perguntar(
                prompt,
                options={"temperature": 0.1, "num_ctx": 4096},
                formato=SCHEMA_TERMOS,
            )

            dados = json.loads(resposta)

            tags = dados.get("tags", [])

            if not isinstance(tags, list):
                raise ValueError("tags não é uma lista")

            return tags

        except (json.JSONDecodeError, ValueError, KeyError) as e:
            print(f"Tentativa {tentativa+1}: {e}")

    return []


def gerar_chave(senha, salt):
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=100000
    )
    return base64.urlsafe_b64encode(kdf.derive(senha))


#criptografia
SENHA_ENV = os.getenv("SENHA_UMBRO")
if not SENHA_ENV:
    raise RuntimeError(
        "Variável de ambiente SENHA_UMBRO não definida. "
        "Configure-a antes de iniciar o bot."
    )
senha = SENHA_ENV.encode()

SALT_PATH = "salt.bin"
if os.path.exists(SALT_PATH):
    with open(SALT_PATH, "rb") as f:
        salt = f.read()
else:
    salt = os.urandom(16)
    with open(SALT_PATH, "wb") as f:
        f.write(salt)

chave = gerar_chave(senha, salt)
fernet = Fernet(chave)


class Coleta(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        super().__init__()

    @commands.Cog.listener()
    async def on_message(self, msg):
        #evita o bot reagir às próprias mensagens (ex: quando ele envia
        #o próprio arquivo .enc no canal de destino)
        if msg.author == self.bot.user:
            return

        if not msg.attachments:
            return

        for attachment in msg.attachments:
            nome_texto = attachment.filename
            if not nome_texto.endswith(".txt"):
                continue

            try:
                cx = await attachment.read()
                id_arquivo = secrets.token_hex(4)
                dados_criptografados = fernet.encrypt(cx)

                # associação de título ---------------------------------
                if os.path.exists("titulos.json"):
                    with open("titulos.json", "r", encoding="utf-8") as cz:
                        titulos = json.load(cz)
                else:
                    titulos = []

                texto = cx.decode("utf-8")
                qnt_palavras = len(texto.split())
                resumo_geral = preparar_amostra_para_llm(texto)

                #tenta usar um título que já esteja no próprio conteúdo do
                #arquivo antes de pedir pra LLM inventar um
                titulo_existente = extrair_titulo_existente(texto)
                if titulo_existente:
                    titulo = titulo_existente
                    classificar = await classificar_apenas(resumo_geral)
                else:
                    classificar, titulo = await classificar_e_titular(resumo_geral)
                # ---------------------------------------------------------

                canal_id = enviar(classificar)
                if canal_id is None:
                    print(f"[Coleta] Classificação não reconhecida: {classificar!r}. "
                          f"Arquivo {id_arquivo} não foi enviado a nenhum canal.")
                    continue

                channel = self.bot.get_channel(canal_id)
                if channel is None:
                    print(f"[Coleta] Canal {canal_id} não encontrado para classificação {classificar!r}.")
                    continue

                with open(f"{id_arquivo}.enc", "wb") as criptografia:
                    criptografia.write(salt + dados_criptografados)

                nova_msg = await channel.send(file=discord.File(f"{id_arquivo}.enc"))
                message_id = nova_msg.id

                tags = await criar_termos(resumo_geral)

                novo_registro = {
                    "id": id_arquivo,
                    "titulo": titulo,
                    "id_message": message_id,
                    "classificacao": classificar,
                    "termo": tags
                }
                titulos.append(novo_registro)
                with open("titulos.json", "w", encoding="utf-8") as cz:
                    json.dump(titulos, cz, indent=4, ensure_ascii=False)

            except Exception as e:
                print(f"[Coleta] Erro ao processar anexo {nome_texto}: {e}")

            os.remove(f"{id_arquivo}.enc")


async def setup(bot):
    await bot.add_cog(Coleta(bot))