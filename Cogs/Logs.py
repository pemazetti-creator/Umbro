import asyncio
import os
from cgitb import handler
import discord
from discord.ext import commands
from discord import app_commands
import logging

class Logs(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.lock = asyncio.Lock()
        super().__init__()

    @commands.Cog.listener()
    async def on_message(self, msg):
        #-------------------cabeçalho
        if msg.author.bot:
            return
        log_file = f"log_de_{msg.author}.log"

        logger = logging.getLogger(str(msg.author.id))
        logger.setLevel(logging.INFO)

        if not logger.handlers:
            handler = logging.FileHandler(log_file, encoding="utf-8")
            formatter = logging.Formatter("[%(asctime)s] %(app)s - %(message)s", datefmt="%d/%m/%y %H:%M:%S")
            handler.setFormatter(formatter)
            logger.addHandler(handler)

        async with self.lock:
            if not os.path.exists(log_file) or os.path.getsize(log_file) == 0:
                with open("Logs_/numeracao.txt", "r+", encoding="utf-8") as num:
                    dado = int(num.read().strip())
                    num.seek(0)
                    dado = dado + 1
                    num.write(f"{dado}")
                with open(f"log_de_{msg.author}.log", "w") as f:
                    f.write("[USER LOGGER V1.0.0 - 28/02/2026]\n")
                    f.write(f"[USER-LOG_{dado:07d}]\n")
                    f.write(f"[ID] {msg.author.id}\n")
                    f.write(f"[DISPLAY_NAME] {msg.author.display_name}\n")
                    f.write(f"[NICKNAME] {msg.author}\n")
                    f.write('-' * 60 + "\n")
        #----------------------------
        if msg.attachments:
            for attachment in msg.attachments:
                nome_texto = attachment.filename
        logger.info(msg.content or nome_texto, extra={"app":f"{msg.author}"})





async def setup(bot):
    await bot.add_cog(Logs(bot))