import asyncio, logging, os, random, re, shutil, tempfile, unicodedata
from urllib.parse import urlparse

import aiohttp, discord, yt_dlp
from discord import app_commands
from dotenv import load_dotenv

from card import render

load_dotenv()
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("musicbot")

YDL = {"format": "bestaudio/best", "noplaylist": True, "quiet": True,
       "default_search": "ytsearch1", "socket_timeout": 15}
YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
MAX_QUEUE = 100

def extract(query: str) -> dict:
    with yt_dlp.YoutubeDL(YDL) as ydl:
        info = ydl.extract_info(query, download=False)
    if "entries" in info:
        if not info["entries"]:
            raise ValueError("no result")
        info = info["entries"][0]
    return info

def download(url: str):
    """Let yt-dlp fetch the audio itself: FFmpeg gets 403 when it opens YouTube links directly."""
    folder = tempfile.mkdtemp(prefix="musicbot_")
    opts = {**YDL, "outtmpl": os.path.join(folder, "audio.%(ext)s"), "retries": 5}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
        return info["requested_downloads"][0]["filepath"], folder
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise

def clock(sec):
    if not sec:
        return "LIVE"
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"

class Player:
    def __init__(self, guild: discord.Guild):
        self.guild = guild
        self.queue, self.history = [], []
        self.current = self.channel = self.message = self.idle = None
        self.volume, self.loop, self.no_repeat = 0.5, False, False
        self.lock = asyncio.Lock()

    @property
    def vc(self):
        return self.guild.voice_client

    async def next(self):
        async with self.lock:
            if not self.vc or self.vc.is_playing() or self.vc.is_paused():
                return
            if self.current:
                if self.loop and not self.no_repeat:
                    self.queue.insert(0, self.current)
                else:
                    self.history = (self.history + [self.current])[-20:]
            self.current, self.no_repeat = None, False
            while self.queue:
                track = self.queue.pop(0)
                folder = None
                try:
                    path, folder = await asyncio.to_thread(download, track["url"])
                    source = discord.PCMVolumeTransformer(
                        discord.FFmpegPCMAudio(path, options="-vn"), self.volume)
                    self.vc.play(source, after=lambda e, src=source, f=folder: self._after(e, src, f))
                except Exception:
                    log.exception("play failed")
                    if folder:
                        shutil.rmtree(folder, ignore_errors=True)
                    await self.say(f"⚠️ চালানো গেল না: {track['title']}")
                    continue
                self.current = track
                if self.idle:
                    self.idle.cancel()
                await self.show()
                return
            await self.clear_panel()
            if self.idle:
                self.idle.cancel()
            self.idle = asyncio.create_task(self.leave_later())

    def _after(self, error, source, folder):
        source.cleanup()  # release the file before deleting it (needed on Windows)
        shutil.rmtree(folder, ignore_errors=True)
        if error:
            log.error("player error: %s", error)
        asyncio.run_coroutine_threadsafe(self.next(), client.loop)

    async def leave_later(self):
        await asyncio.sleep(180)
        if self.vc and not self.vc.is_playing() and not self.vc.is_paused():
            await self.stop()

    async def stop(self):
        self.queue.clear()
        self.current = None
        players.pop(self.guild.id, None)
        await self.clear_panel()
        if self.vc:
            await self.vc.disconnect(force=True)

    async def say(self, text):
        try:
            await self.channel.send(text, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass

    async def card_file(self):
        t = self.current
        img = await asyncio.to_thread(
            render, t["title"], t["author"], clock(t["duration"]), t["by"],
            round(self.volume * 100), t["thumb"], bool(self.vc and self.vc.is_paused()))
        return discord.File(img, "player.png")

    async def show(self):
        await self.clear_panel()
        try:
            self.message = await self.channel.send(file=await self.card_file(), view=Controls(self))
        except discord.HTTPException:
            log.warning("cannot send player card; check channel permissions")

    async def clear_panel(self):
        if self.message:
            try:
                await self.message.delete()
            except discord.HTTPException:
                pass
            self.message = None

class Controls(discord.ui.View):
    def __init__(self, player: Player):
        super().__init__(timeout=None)
        self.p = player

    async def interaction_check(self, i: discord.Interaction):
        vc = self.p.vc
        if vc and i.user.voice and i.user.voice.channel == vc.channel and self.p.current:
            return True
        await i.response.send_message("🔇 বটের সাথে একই ভয়েস চ্যানেলে থাকতে হবে।", ephemeral=True)
        return False

    async def refresh(self, i):
        await i.response.defer()
        if self.p.current:
            await i.edit_original_response(attachments=[await self.p.card_file()], view=self)

    @discord.ui.button(emoji="⏮️", row=0)
    async def back(self, i, _):
        p = self.p
        if not p.history:
            return await i.response.send_message("আগের কোনো গান নেই।", ephemeral=True)
        await i.response.defer()
        p.queue[:0] = [p.history.pop(), p.current]
        p.current = None
        p.vc.stop()

    @discord.ui.button(emoji="⏯️", style=discord.ButtonStyle.primary, row=0)
    async def pause(self, i, _):
        self.p.vc.resume() if self.p.vc.is_paused() else self.p.vc.pause()
        await self.refresh(i)

    @discord.ui.button(emoji="⏭️", row=0)
    async def skip(self, i, _):
        await i.response.defer()
        self.p.no_repeat = True
        self.p.vc.stop()

    @discord.ui.button(emoji="⏹️", style=discord.ButtonStyle.danger, row=0)
    async def halt(self, i, _):
        await i.response.defer()
        await self.p.stop()

    @discord.ui.button(emoji="🔉", row=1)
    async def down(self, i, _):
        await self.set_volume(i, -0.1)

    @discord.ui.button(emoji="🔊", row=1)
    async def up(self, i, _):
        await self.set_volume(i, 0.1)

    async def set_volume(self, i, step):
        self.p.volume = min(1.0, max(0.0, round(self.p.volume + step, 1)))
        if self.p.vc.source:
            self.p.vc.source.volume = self.p.volume
        await self.refresh(i)

    @discord.ui.button(emoji="🔁", row=1)
    async def repeat(self, i, button):
        self.p.loop = not self.p.loop
        button.style = discord.ButtonStyle.success if self.p.loop else discord.ButtonStyle.secondary
        await i.response.edit_message(view=self)

    @discord.ui.button(emoji="🔀", row=1)
    async def shuffle(self, i, _):
        random.shuffle(self.p.queue)
        await i.response.send_message("🔀 কিউ এলোমেলো করা হলো।", ephemeral=True)

intents = discord.Intents.default()  # no privileged intents needed
client = discord.Client(intents=intents, allowed_mentions=discord.AllowedMentions.none())
tree = app_commands.CommandTree(client)
players: dict[int, Player] = {}

@tree.command(description="গানের নাম বা YouTube লিংক দিয়ে গান চালান")
@app_commands.guild_only()
@app_commands.checks.cooldown(1, 4)
async def play(i: discord.Interaction, song: str):
    if not i.user.voice:
        return await i.response.send_message("আগে একটা ভয়েস চ্যানেলে জয়েন করুন।", ephemeral=True)
    target, vc = i.user.voice.channel, i.guild.voice_client
    if vc and vc.channel != target:
        return await i.response.send_message(f"আমি এখন {vc.channel.mention} এ আছি।", ephemeral=True)
    if re.match(r"https?://", song) and urlparse(song).hostname not in YT_HOSTS:
        return await i.response.send_message("শুধু YouTube লিংক বা গানের নাম দিন।", ephemeral=True)
    await i.response.defer(thinking=True)
    try:
        query = song if song.startswith("http") else f"ytsearch1:{song}"
        info = await asyncio.to_thread(extract, query)
        thumb = None
        if info.get("thumbnail"):
            async with aiohttp.ClientSession() as s, s.get(info["thumbnail"]) as r:
                thumb = await r.read() if r.ok else None
        if not info.get("duration") or info["duration"] > 1200:
            return await i.followup.send("লাইভ বা ২০ মিনিটের বেশি লম্বা ভিডিও চলবে না।")
        if not i.guild.voice_client:
            await target.connect(self_deaf=True)
    except Exception:
        log.exception("search/connect failed")
        return await i.followup.send("❌ গান খুঁজতে বা ভয়েসে যুক্ত হতে সমস্যা হয়েছে।")
    p = players.setdefault(i.guild.id, Player(i.guild))
    p.channel = i.channel
    if len(p.queue) >= MAX_QUEUE:
        return await i.followup.send("কিউ ভর্তি।")
    p.queue.append({"title": info.get("title", "Unknown"), "author": info.get("uploader") or "",
                    "duration": info.get("duration"), "url": info.get("webpage_url") or query,
                    "by": unicodedata.normalize("NFKC", i.user.display_name), "thumb": thumb})
    await i.followup.send(f"✅ কিউতে যোগ হলো: **{discord.utils.escape_markdown(info.get('title', 'Unknown'))}**")
    await p.next()

@tree.command(description="সাউন্ড পরীক্ষা: ১০ সেকেন্ড বিপ বাজায়")
@app_commands.guild_only()
async def test(i: discord.Interaction):
    if not i.user.voice:
        return await i.response.send_message("আগে ভয়েস চ্যানেলে জয়েন করুন।", ephemeral=True)
    await i.response.defer()
    vc = i.guild.voice_client or await i.user.voice.channel.connect(self_deaf=True)
    if vc.is_playing() or vc.is_paused():
        return await i.followup.send("আগে /stop দিন।")
    vc.play(discord.FFmpegPCMAudio("sine=frequency=440:duration=10", before_options="-f lavfi"),
            after=lambda e: log.info("test finished, error=%s", e))
    await asyncio.sleep(3)
    perms = vc.channel.permissions_for(i.guild.me)
    me = i.guild.me.voice
    await i.followup.send(
        f"playing={vc.is_playing()} speak={perms.speak} server_mute={me.mute if me else None} "
        f"suppress={me.suppress if me else None} dave={getattr(vc, 'voice_privacy_code', None) is not None}")

@tree.command(description="কিউতে থাকা গান দেখুন")
@app_commands.guild_only()
async def queue(i: discord.Interaction):
    p = players.get(i.guild.id)
    lines = [f"{n}. {t['title'][:80]}" for n, t in enumerate(p.queue[:10], 1)] if p else []
    await i.response.send_message("\n".join(lines) or "কিউ খালি।", ephemeral=True)

@tree.command(description="গান বন্ধ করে বট বের করুন")
@app_commands.guild_only()
async def stop(i: discord.Interaction):
    vc = i.guild.voice_client
    if not vc or not i.user.voice or i.user.voice.channel != vc.channel:
        return await i.response.send_message("বটের ভয়েস চ্যানেলে থেকে ব্যবহার করুন।", ephemeral=True)
    await i.response.defer(ephemeral=True)
    await players.get(i.guild.id, Player(i.guild)).stop()
    await i.followup.send("⏹️ বন্ধ করা হলো।")

@tree.error
async def on_error(i: discord.Interaction, error):
    if isinstance(error, app_commands.CommandOnCooldown):
        await i.response.send_message("একটু অপেক্ষা করুন।", ephemeral=True)
    else:
        log.error("command error", exc_info=error)

@client.event
async def setup_hook():
    await tree.sync()

@client.event
async def on_ready():
    log.info("Online: %s", client.user)
    log.info("Invite: %s", discord.utils.oauth_url(
        client.user.id, scopes=("bot", "applications.commands"),
        permissions=discord.Permissions(view_channel=True, send_messages=True, embed_links=True,
                                        attach_files=True, connect=True, speak=True)))

token = os.getenv("DISCORD_TOKEN")
if not token:
    raise SystemExit(".env ফাইলে DISCORD_TOKEN বসান")
client.run(token, log_handler=None)
