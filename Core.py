from  dhooks import Webhook, File
import discord
from discord.ext import commands
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
DC_TOKEN = os.getenv("DISCORD_TOKEN")
intents = discord.Intents.all()
intents.message_content = True
bot = commands.Bot("!", intents = intents)

async def carregar_cogs():
    for arquivo in os.listdir('Cogs'):
        if arquivo.endswith('.py'):
            await bot.load_extension(f"Cogs.{arquivo[:-3]}")

@bot.event
async def on_ready():
    await carregar_cogs()
    print("Core.py está funcionando")

@bot.event
async def on_message(message):
    if message.author.bot:
        return

    await bot.process_commands(message)

@bot.command()
async def umbro(ctx):
    await ctx.author.send("envie seus arquivos **.txt** aqui")


bot.run(DC_TOKEN)