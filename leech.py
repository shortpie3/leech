import asyncio
import json
import os
import re
import sys
import tempfile

import aiohttp
import discord
import edge_tts
from discord.ext import commands

SOUND_EFFECTS_DIR = "sounds"
KEY_SOUND_FILE = os.path.join(SOUND_EFFECTS_DIR, "key.mp3")

if not os.path.exists(SOUND_EFFECTS_DIR):
    os.makedirs(SOUND_EFFECTS_DIR)
    print(f"created sounds directory: {SOUND_EFFECTS_DIR}")

if os.path.exists("token.txt"):
    with open("token.txt", "r") as f:
        TOKEN = f.read().strip()
else:
    print("token.txt not found! please create the file and paste your token inside.")
    sys.exit(1)
COMMAND_PREFIX = "%"

intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True

bot = commands.Bot(command_prefix=COMMAND_PREFIX, intents=intents)

TTS_CHANNELS_FILE = "tts_channels.json"
USER_VOICES_FILE = "user_voices.json"
USER_SUBS_FILE = "user_subs.json"
SOUNDBOARD_FILE = "soundboard.json"
AUTOTTS_FILE = "autotts.json"


def load_tts_channels():
    if os.path.exists(TTS_CHANNELS_FILE):
        with open(TTS_CHANNELS_FILE, "r") as f:
            return json.load(f)
    return {}


def save_tts_channels(channels):
    with open(TTS_CHANNELS_FILE, "w") as f:
        json.dump(channels, f)


def load_user_voices():
    if os.path.exists(USER_VOICES_FILE):
        with open(USER_VOICES_FILE, "r") as f:
            data = json.load(f)

        fixed_data = {}
        for key, value in data.items():
            fixed_data[str(key)] = value

        print(f"✅ loaded {len(fixed_data)} user voices (converted keys to strings)")
        return fixed_data
    return {}


def save_user_voices(voices):
    try:
        with open(USER_VOICES_FILE, "w") as f:
            json.dump(voices, f, indent=2)

        print(f"✅ saved {len(voices)} user voices")
        return True
    except Exception as e:
        print(f"❌ failed to save user voices: {e}")

        try:
            with open(USER_VOICES_FILE + ".backup", "w") as f:
                json.dump(voices, f)
            print("✅ created backup file")
        except:
            pass
        return False


def load_user_subs():
    if os.path.exists(USER_SUBS_FILE):
        with open(USER_SUBS_FILE, "r") as f:
            return json.load(f)
    return {}


def save_user_subs(subs):
    with open(USER_SUBS_FILE, "w") as f:
        json.dump(subs, f)


def load_soundboard():
    if os.path.exists(SOUNDBOARD_FILE):
        with open(SOUNDBOARD_FILE, "r") as f:
            return json.load(f)
    return {}


def save_soundboard(soundboard):
    with open(SOUNDBOARD_FILE, "w") as f:
        json.dump(soundboard, f)


def load_autotts():
    if os.path.exists(AUTOTTS_FILE):
        with open(AUTOTTS_FILE, "r") as f:
            return json.load(f)
    return {}


def save_autotts(autotts):
    with open(AUTOTTS_FILE, "w") as f:
        json.dump(autotts, f, indent=2)


autotts_users = load_autotts()
user_subs = load_user_subs()
tts_channels = load_tts_channels()
user_voices = load_user_voices()
soundboard = load_soundboard()

DEFAULT_VOICE = {
    "rate": "+10%",
    "pitch": "-5Hz",
    "volume": "+0%",
    "voice": "en-US-AvaNeural",
}

URL_REGEX = re.compile(r"https?://\S+")


async def play_sound_effect(voice_client, sound_file):
    """play a sound effect in voice channel"""
    if not voice_client or not os.path.exists(sound_file):
        return False

    try:
        source = discord.FFmpegPCMAudio(sound_file)
        voice_client.play(source)
        return True
    except Exception as e:
        print(f"sound effect error: {e}")
        return False


def clean_text(text, user_id=None):
    tenor_pattern = re.compile(r"https?://(?:media\.)?tenor\.com/\S+", re.IGNORECASE)
    gif_pattern = re.compile(r"https?://\S+\.gif(?:\?[^\s]*)?", re.IGNORECASE)

    emoji_pattern = re.compile(r"<a?(:[^:<>]+:)\d+>")

    mention_pattern = re.compile(r"<@!?(\d+)>")

    text = tenor_pattern.sub("a gif", text)
    text = gif_pattern.sub("a gif", text)
    text = URL_REGEX.sub("a link", text)

    def replace_emoji(match):
        emoji_name = match.group(1)

        clean_name = emoji_name.strip(":")

        clean_name = clean_name.replace("_", " ").replace("-", " ")

        import re as re_module

        clean_name = re_module.sub(r"([a-z])([A-Z])", r"\1 \2", clean_name)
        return f"emoji {clean_name}"

    def replace_mention(match):
        user_id = match.group(1)

        return f"@USER_{user_id}@"

    text = emoji_pattern.sub(replace_emoji, text)
    text = mention_pattern.sub(replace_mention, text)

    if text.startswith("-"):
        return None

    text = text.strip()

    text = re.sub(r"\bgif\b", "gihf", text, flags=re.IGNORECASE)

    if user_id and str(user_id) in user_subs:
        user_sub_dict = user_subs[str(user_id)]
        sorted_subs = sorted(
            user_sub_dict.items(), key=lambda x: len(x[0]), reverse=True
        )

        for original, replacement in sorted_subs:
            pattern = re.compile(r"\b" + re.escape(original) + r"\b", re.IGNORECASE)
            text = pattern.sub(replacement, text)

    return text


def get_soundboard_phrases_for_text(text):
    """check if text contains any soundboard phrases"""
    matches = []
    text_lower = text.lower()

    for phrase, sound_file in soundboard.items():
        pattern = re.compile(r"\b" + re.escape(phrase.lower()) + r"\b", re.IGNORECASE)
        if pattern.search(text_lower):
            matches.append((phrase, sound_file))

    return matches


class EdgeTTSManager:
    def __init__(self):
        self.voices = []

    async def load_voices(self):
        """load available voices"""
        try:
            self.voices = await edge_tts.list_voices()
            print(f"loaded {len(self.voices)} Edge TTS voices")
        except Exception as e:
            print(f"failed to load voices: {e}")
            self.voices = [
                {
                    "ShortName": "en-US-JennyNeural",
                    "Gender": "Female",
                    "Locale": "en-US",
                },
                {"ShortName": "en-US-GuyNeural", "Gender": "Male", "Locale": "en-US"},
                {
                    "ShortName": "en-GB-SoniaNeural",
                    "Gender": "Female",
                    "Locale": "en-GB",
                },
                {
                    "ShortName": "en-AU-AnnetteNeural",
                    "Gender": "Female",
                    "Locale": "en-AU",
                },
            ]

    def get_voice_list(self):
        """get simplified voice list"""
        voice_list = []
        for i, voice in enumerate(self.voices):
            voice_list.append(
                {
                    "id": i,
                    "name": f"{voice.get('Locale', 'Unknown')} - {voice.get('Gender', 'Unknown')}",
                    "voice_name": voice.get("ShortName", f"Voice-{i}"),
                    "locale": voice.get("Locale", "en-US"),
                }
            )
        return voice_list

    async def generate_speech(self, text, voice_config, output_file):
        """generate speech"""
        try:
            voice_name = voice_config.get("voice", DEFAULT_VOICE["voice"])
            rate = voice_config.get("rate", DEFAULT_VOICE["rate"])
            pitch = voice_config.get("pitch", DEFAULT_VOICE["pitch"])
            volume = voice_config.get("volume", DEFAULT_VOICE["volume"])

            communicate = edge_tts.Communicate(
                text=text, voice=voice_name, rate=rate, pitch=pitch, volume=volume
            )

            await communicate.save(output_file)
            return True

        except Exception as e:
            print(f"TTS generation error: {e}")

            try:
                communicate = edge_tts.Communicate(text=text, voice="en-US-AvaNeural")
                await communicate.save(output_file)
                return True
            except:
                return False


class TTSQueue:
    def __init__(self):
        self.queues = {}
        self.processing = set()

    def add_to_queue(self, guild_id, text, user_id, message):
        if guild_id not in self.queues:
            self.queues[guild_id] = []
        self.queues[guild_id].append((text, user_id, message))
        return len(self.queues[guild_id])

    def get_next(self, guild_id):
        if guild_id in self.queues and self.queues[guild_id]:
            return self.queues[guild_id].pop(0)
        return None

    def is_processing(self, guild_id):
        return guild_id in self.processing

    def set_processing(self, guild_id, processing):
        if processing:
            self.processing.add(guild_id)
        else:
            self.processing.discard(guild_id)

    def get_queue_length(self, guild_id):
        if guild_id in self.queues:
            return len(self.queues[guild_id])
        return 0

    def clear_queue(self, guild_id):
        if guild_id in self.queues:
            count = len(self.queues[guild_id])
            self.queues[guild_id].clear()
            return count
        return 0


tts_manager = EdgeTTSManager()
tts_queue = TTSQueue()


async def get_user_voice_config(user_id):
    if str(user_id) in user_voices:
        voice_data = user_voices[str(user_id)]
        return {
            "rate": voice_data.get("rate", DEFAULT_VOICE["rate"]),
            "pitch": voice_data.get("pitch", DEFAULT_VOICE["pitch"]),
            "volume": voice_data.get("volume", DEFAULT_VOICE["volume"]),
            "voice": voice_data.get("voice", DEFAULT_VOICE["voice"]),
        }
    return DEFAULT_VOICE.copy()


async def process_queue(guild_id, voice_client):
    """Generate all TTS first, then play in order (with prefetching)"""
    if tts_queue.is_processing(guild_id):
        return

    tts_queue.set_processing(guild_id, True)

    try:

        items = []
        while tts_queue.get_queue_length(guild_id) > 0:
            items.append(tts_queue.get_next(guild_id))

        pregenerated_files = {}

        for i in range(len(items)):
            current_item = items[i]
            text, user_id, message = current_item

            async def generate_audio_for_item(index, item_data):
                if index in pregenerated_files:
                    return pregenerated_files[index]

                txt, uid, msg = item_data

                sb_matches = get_soundboard_phrases_for_text(txt)
                if sb_matches:
                    return ("soundboard", sb_matches)

                v_config = await get_user_voice_config(uid)
                clean_txt = clean_text(txt, uid)

                if not clean_txt:
                    return None

                mention_pattern = re.compile(r"@USER_(\d+)@")

                def resolve_mention(match):
                    mid = int(match.group(1))
                    try:
                        u = voice_client.guild.get_member(mid)
                        if u:
                            return f"at {u.display_name}"
                        if msg and msg.guild:
                            u = msg.guild.get_member(mid)
                            if u:
                                return f"at {u.display_name}"
                        return "someone"
                    except:
                        return "someone"

                clean_txt = mention_pattern.sub(resolve_mention, clean_txt)

                with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                    t_file = f.name

                success = await tts_manager.generate_speech(clean_txt, v_config, t_file)
                if success:
                    pregenerated_files[index] = ("file", t_file)
                    return ("file", t_file)
                else:
                    return None

            current_audio = await generate_audio_for_item(i, current_item)

            if not current_audio:
                continue

            play_complete = asyncio.Event()

            def after_playing(error):
                play_complete.set()

            try:
                type_audio, data = current_audio

                if type_audio == "soundboard":

                    for _, s_file in data:
                        if os.path.exists(s_file):
                            sb_source = discord.FFmpegPCMAudio(s_file)
                            sb_complete = asyncio.Event()
                            voice_client.play(
                                sb_source, after=lambda e: sb_complete.set()
                            )
                            await sb_complete.wait()

                    play_complete.set()

                elif type_audio == "file":
                    audio_path = data
                    source = discord.FFmpegPCMAudio(audio_path)
                    voice_client.play(source, after=after_playing)

                    if i + 1 < len(items):
                        asyncio.create_task(
                            generate_audio_for_item(i + 1, items[i + 1])
                        )

                    await play_complete.wait()

                    try:
                        os.remove(audio_path)
                        del pregenerated_files[i]
                    except:
                        pass

            except Exception as e:
                print(f"Playback error: {e}")

    except Exception as e:
        print(f"queue processing error: {e}")
    finally:
        tts_queue.set_processing(guild_id, False)

        if tts_queue.get_queue_length(guild_id) > 0:
            await process_queue(guild_id, voice_client)


async def speak_text(voice_client, text, user_id, message=None):
    """add text to queue and start processing if needed"""
    guild_id = str(voice_client.guild.id)

    queue_position = tts_queue.add_to_queue(guild_id, text, user_id, message)

    if not tts_queue.is_processing(guild_id):

        asyncio.create_task(process_queue(guild_id, voice_client))

    return queue_position


@bot.event
async def on_ready():
    print(f"{bot.user} is online!")
    print(f"Connected to {len(bot.guilds)} server(s)")
    print(f"TTS channels loaded: {len(tts_channels)}")
    await tts_manager.load_voices()
    await bot.change_presence(activity=discord.Game(name="%about | speaking my mind"))


@bot.command(name="autotts")
async def auto_tts_toggle(ctx):
    """toggle auto-join TTS - bot will join vc with you automatically"""
    user_id = str(ctx.author.id)

    if user_id in autotts_users:

        del autotts_users[user_id]
        save_autotts(autotts_users)
        await ctx.send("**auto-TTS disabled.** i won't join vc with you automatically.")
    else:

        autotts_users[user_id] = {
            "guild_id": str(ctx.guild.id),
            "user_name": ctx.author.name,
            "enabled": True,
        }
        save_autotts(autotts_users)
        await ctx.send(
            "**auto-TTS enabled!** i'll auto-join your vc when you speak in TTS channels."
        )


@bot.command(name="skip")
async def skip_current(ctx):
    """Skip current TTS message"""
    if not ctx.voice_client:
        await ctx.send("not in vc brah")
        return

    if ctx.voice_client.is_playing():
        ctx.voice_client.stop()
        await ctx.send("skipped current message")
    else:
        await ctx.send("nothing's playing rn")


@bot.command(name="clear")
async def clear_queue(ctx):
    """clear the TTS queue"""
    if not ctx.voice_client:
        await ctx.send("i'm not in vc??")
        return

    guild_id = str(ctx.guild.id)
    cleared = tts_queue.clear_queue(guild_id)

    if cleared > 0:
        await ctx.send(f"cleared {cleared} item(s) from queue")
    else:
        await ctx.send("queue was already empty")


@bot.command(name="stop")
async def stop_tts(ctx):
    """stop TTS and clear queue"""
    if not ctx.voice_client:
        await ctx.send("not in vc")
        return

    if ctx.voice_client.is_playing() or ctx.voice_client.is_paused():
        ctx.voice_client.stop()

    guild_id = str(ctx.guild.id)
    cleared = tts_queue.clear_queue(guild_id)

    await ctx.send(f"stopped playback and cleared {cleared} item(s) from queue")


@bot.command(name="sayboard")
async def add_soundboard(ctx, phrase: str, sound_file: str):
    """add a soundboard trigger (LOCAL ONLY, pulls from sounds/)"""

    if (phrase.startswith("'") and phrase.endswith("'")) or (
        phrase.startswith('"') and phrase.endswith('"')
    ):
        phrase = phrase[1:-1]

    full_path = os.path.join(SOUND_EFFECTS_DIR, sound_file)
    if not os.path.exists(full_path):
        await ctx.send(f"❌ sound file `{sound_file}` not found in {SOUND_EFFECTS_DIR}/")
        await ctx.send(
            f"💡 available sounds: {', '.join(os.listdir(SOUND_EFFECTS_DIR)) if os.path.exists(SOUND_EFFECTS_DIR) else 'No sounds folder'}"
        )
        return

    soundboard[phrase.lower()] = full_path
    save_soundboard(soundboard)

    await ctx.send(
        f"✅ added soundboard: when someone says `{phrase}`, i'll play `{sound_file}`"
    )
    await ctx.send(f"test it by saying: `{phrase}` in a TTS channel")


@bot.command(name="unsayboard")
async def remove_soundboard(ctx, phrase: str):
    """remove a soundboard trigger"""

    if (phrase.startswith("'") and phrase.endswith("'")) or (
        phrase.startswith('"') and phrase.endswith('"')
    ):
        phrase = phrase[1:-1]

    phrase_lower = phrase.lower()

    if phrase_lower in soundboard:
        del soundboard[phrase_lower]
        save_soundboard(soundboard)
        await ctx.send(f"✅ removed soundboard for: `{phrase}`")
    else:
        await ctx.send(f"❌ no soundboard found for: `{phrase}`")
        await ctx.send(
            f"current soundboard phrases: {', '.join(soundboard.keys()) if soundboard else 'None'}"
        )


@bot.command(name="listboard")
async def list_soundboard(ctx):
    """list all soundboard triggers"""
    if not soundboard:
        await ctx.send("soundboard is empty")
        return

    soundboard_list = []
    for i, (phrase, sound_file) in enumerate(soundboard.items(), 1):
        sound_name = os.path.basename(sound_file)
        soundboard_list.append(f"{i}. `{phrase}` → `{sound_name}`")

    await ctx.send("**soundboard Triggers:**")

    chunk_size = 10
    for i in range(0, len(soundboard_list), chunk_size):
        chunk = soundboard_list[i : i + chunk_size]
        await ctx.send("\n".join(chunk))

    await ctx.send(f"\n total: {len(soundboard)} trigger(s)")


@bot.command(name="join")
async def join(ctx):
    if not ctx.author.voice:
        await ctx.send("you're not in a voice channel, silly!")
        return

    voice_channel = ctx.author.voice.channel

    if ctx.voice_client:
        await ctx.voice_client.move_to(voice_channel)
    else:
        await voice_channel.connect()

    await ctx.send(f"joined {voice_channel.name}!")


@bot.command(name="leave")
async def leave(ctx):
    if ctx.voice_client:
        await ctx.voice_client.disconnect()
        await ctx.send("alright i'm out")
    else:
        await ctx.send("i'm not even in a vc dude")


@bot.command(name="say")
async def say(ctx, *, text: str):
    """sends TTS as MP3 file"""
    if len(text) > 500:
        await ctx.send("max 500 characters dude don't make this a yapfest")
        return

    cleaned_text = clean_text(text, ctx.author.id)
    if not cleaned_text:
        await ctx.send("bo 😂")
        return

    try:
        await ctx.send("generating TTS file...")

        voice_config = await get_user_voice_config(ctx.author.id)

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
            temp_file = f.name

        success = await tts_manager.generate_speech(
            cleaned_text, voice_config, temp_file
        )

        if not success:
            await ctx.send("failed to generate speech. check bot logs.")
            try:
                os.remove(temp_file)
            except:
                pass
            return

        try:
            file = discord.File(temp_file, filename="tts.mp3")
            await ctx.send(
                f"**TTS Audio:** {cleaned_text[:100] + '...' if len(cleaned_text) > 100 else cleaned_text}",
                file=file,
            )
        finally:
            try:
                os.remove(temp_file)
            except:
                pass

    except Exception as e:
        await ctx.send(f"error: {e}")


@bot.command(name="set")
async def set_channel(ctx, channel_id: str = None):
    guild_id = str(ctx.guild.id)

    if channel_id:
        try:
            channel_id_int = int(channel_id)
            channel = bot.get_channel(channel_id_int)
            if not channel:
                await ctx.send("invalid channel ID you dingus")
                return
        except:
            await ctx.send("invalid channel ID format bud")
            return
    else:
        channel_id_int = ctx.channel.id
        channel = ctx.channel

    if guild_id not in tts_channels:
        tts_channels[guild_id] = []

    if channel_id_int not in tts_channels[guild_id]:
        tts_channels[guild_id].append(channel_id_int)
        save_tts_channels(tts_channels)
        await ctx.send(
            f"added {channel.mention} as a TTS channel, whenever i'm in vc i'll say the stuff from there"
        )
    else:
        tts_channels[guild_id].remove(channel_id_int)
        if not tts_channels[guild_id]:
            del tts_channels[guild_id]
        save_tts_channels(tts_channels)
        await ctx.send(f"removed {channel.mention} from the TTS channels")


@bot.command(name="channels")
async def list_channels(ctx):
    guild_id = str(ctx.guild.id)

    if guild_id in tts_channels and tts_channels[guild_id]:
        channel_mentions = []
        for channel_id in tts_channels[guild_id]:
            channel = bot.get_channel(channel_id)
            if channel:
                channel_mentions.append(channel.mention)

        if channel_mentions:
            await ctx.send(f"**TTS channels:** {', '.join(channel_mentions)}")
        else:
            await ctx.send("try adding one first loser there's nothing here.")
    else:
        await ctx.send("try adding one first loser there's nothing here.")


@bot.command(name="reset")
async def fix_my_voice(ctx):
    """force reset and fix your voice settings"""
    user_id = str(ctx.author.id)

    if user_id in user_voices:
        del user_voices[user_id]

    user_voices[user_id] = DEFAULT_VOICE.copy()

    if save_user_voices(user_voices):
        await ctx.send(f"**reset your voice to default!**")
        await ctx.send(f"now use: `%voice <number>` to choose a new voice")
        await ctx.send(f"check available voices with: `%voices`")
    else:
        await ctx.send("failed to save. check bot logs.")


@bot.command(name="myvoice")
async def my_voice(ctx):
    user_id = str(ctx.author.id)

    if user_id in user_voices:
        voice_data = user_voices[user_id]
        voices = tts_manager.get_voice_list()
        current_voice = voice_data.get("voice", DEFAULT_VOICE["voice"])

        voice_name = current_voice
        for voice in voices:
            if voice["voice_name"] == current_voice:
                voice_name = voice["name"]
                break

        info = f"""
**your voice settings:**
- **voice:** {voice_name}
- **speed:** {voice_data.get('rate', DEFAULT_VOICE['rate'])}
- **pitch:** {voice_data.get('pitch', DEFAULT_VOICE['pitch'])}
- **volume:** {voice_data.get('volume', DEFAULT_VOICE['volume'])}
"""
        await ctx.send(info)
    else:
        await ctx.send(
            "using default voice settings. use `%voice`, `%speed`, `%pitch`, or `%volume` to customize."
        )


@bot.command(name="debugvoice")
async def debug_voice(ctx):
    """debug your voice settings"""
    user_id = str(ctx.author.id)

    await ctx.send(f"**debug info for {ctx.author}:**")
    await ctx.send(f"your user ID: `{user_id}`")
    await ctx.send(f"stored in user_voices: `{user_id in user_voices}`")

    if user_id in user_voices:
        await ctx.send(f"your current settings: {user_voices[user_id]}")
    else:
        await ctx.send("you're using default voice settings")

    await ctx.send(f"default voice: {DEFAULT_VOICE}")


@bot.command(name="voices")
async def list_voices(ctx):
    try:
        voices_info = tts_manager.get_voice_list()

        if not voices_info:
            await ctx.send("no TTS voices available?? check bot logs for details.")
            return

        voices_text = (
            "╔══════════════════════════════════════════════════════════════╗\n"
        )
        voices_text += (
            "║                    AVAILABLE TTS VOICES                     ║\n"
        )
        voices_text += (
            "╚══════════════════════════════════════════════════════════════╝\n\n"
        )

        voices_by_lang = {}
        for voice in voices_info:
            lang = voice["locale"]
            if lang not in voices_by_lang:
                voices_by_lang[lang] = []
            voices_by_lang[lang].append(voice)

        for lang in sorted(voices_by_lang.keys()):
            voices_text += (
                f"┌────────────────────────────────────────────────────────────┐\n"
            )
            voices_text += f"│ language: {lang.upper():<52} │\n"
            voices_text += (
                f"└────────────────────────────────────────────────────────────┘\n"
            )

            for voice in sorted(voices_by_lang[lang], key=lambda x: x["name"]):
                voices_text += f"  ID: {voice['id']:3} │ {voice['name']}\n"
                voices_text += f"      voice: {voice['voice_name']}\n"

        voices_text += f"\n{'═' * 64}\n"
        voices_text += f"total: {len(voices_info)} voices\n"
        voices_text += "use `%voice <number>` to set your voice\n"
        voices_text += f"{'═' * 64}\n"

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, encoding="utf-8"
        ) as f:
            f.write(voices_text)
            temp_file = f.name

        try:
            file = discord.File(temp_file, filename="voices.txt")
            await ctx.send("**available voices:**", file=file)
        finally:
            try:
                os.remove(temp_file)
            except:
                pass

    except Exception as e:
        await ctx.send(f"error: {e}")


import json
import os

import yt_dlp


def get_ytdlp_options():
    """Get yt-dlp options with fallback strategies"""
    base_opts = {
        "format": "bestaudio[abr>=160]/bestaudio[abr>=128]/bestaudio",
        "quiet": True,
        "no_warnings": True,
        "default_search": "auto",
        "source_address": "0.0.0.0",
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "320",
            }
        ],
        "retries": 10,
        "fragment_retries": 10,
        "skip_unavailable_fragments": True,
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "extractor_args": {
            "youtube": {
                "player_client": ["android", "web"],
                "player_skip": ["configs"],
            }
        },
    }


@bot.command(name="play")
async def play_audio(ctx, url: str):
    """play audio from YouTube/SoundCloud at max quality (WAV/48kHz)"""
    if not ctx.voice_client:
        await ctx.send("i need to be in a vc first, dingus")
        return

    if not ctx.author.voice or ctx.author.voice.channel != ctx.voice_client.channel:
        await ctx.send("you need to be in the same voice channel as me STUPID")
        return

    if not url.startswith(("http://", "https://")):
        await ctx.send("give me an *actually valid* URL please.")
        return

    await ctx.send(f"alright, gotcha")

    ydl_opts = {
        "format": "bestaudio/best",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "source_address": "0.0.0.0",
        "retries": 10,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "wav",
            }
        ],
    }

    if os.path.exists("cookies.txt"):
        ydl_opts["cookiefile"] = "cookies.txt"

    try:
        await ctx.send("downloading audio...")

        with tempfile.TemporaryDirectory() as temp_dir:
            ydl_opts["outtmpl"] = os.path.join(temp_dir, "%(title)s.%(ext)s")

            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(url, download=False)

                    if "entries" in info:
                        info = info["entries"][0]

                    title = info.get("title", "Unknown title")
                    duration = info.get("duration", 0)

                    if duration:
                        minutes = int(duration) // 60
                        seconds = int(duration) % 60
                        duration_str = f"{minutes}:{seconds:02d}"
                    else:
                        duration_str = "unknown"

                    await ctx.send(
                        f"processing **{title}** ({duration_str}), wait a few..."
                    )

                    ydl.download([url])

                    audio_file = None
                    for file in os.listdir(temp_dir):
                        if file.endswith((".wav", ".mp3", ".m4a", ".webm", ".opus")):
                            audio_file = os.path.join(temp_dir, file)
                            break

                    if not audio_file or not os.path.exists(audio_file):
                        await ctx.send("downloaded file not found")
                        return

                    ffmpeg_options = {"options": "-vn -ar 48000 -ac 2"}

                    source = discord.FFmpegPCMAudio(audio_file, **ffmpeg_options)

                    play_complete = asyncio.Event()

                    def after_playing(error):
                        if error:
                            print(f"playback error: {error}")
                        play_complete.set()

                    ctx.voice_client.play(source, after=after_playing)

                    if ctx.voice_client.is_playing():
                        await ctx.send("now playing!")

                    await play_complete.wait()

            except yt_dlp.utils.DownloadError as e:
                print(f"Standard download failed: {e}")
                await ctx.send("standard method failed, trying direct stream...")
                await play_direct_audio(ctx, url, temp_dir)

    except Exception as e:
        error_msg = str(e)
        await ctx.send(f"error: {error_msg[:200]}")
        print(f"Play command error: {type(e).__name__}: {e}")


@bot.command(name="voice")
async def set_voice(ctx, voice_id: int):
    user_id = str(ctx.author.id)

    voices_info = tts_manager.get_voice_list()

    if 0 <= voice_id < len(voices_info):
        if user_id not in user_voices:
            user_voices[user_id] = DEFAULT_VOICE.copy()

        user_voices[user_id]["voice"] = voices_info[voice_id]["voice_name"]

        if save_user_voices(user_voices):
            voice_name = voices_info[voice_id]["name"]
            await ctx.send(f"**voice set to:** {voice_name}")
            await ctx.send(f"test with: `%say this is my new voice lol`")
        else:
            await ctx.send("failed to save voice setting. check bot logs.")
    else:
        await ctx.send(
            f"invalid voice ID. use `%voices` to see available voices (0-{len(voices_info)-1})."
        )


@bot.command(name="speed")
async def set_speed(ctx, speed: str):
    """set the speaking speed (e.g., +20%, -10%)"""
    user_id = str(ctx.author.id)

    if (
        speed.endswith("%")
        and speed[1:].replace("%", "").replace("+", "").replace("-", "").isdigit()
    ):
        if user_id not in user_voices:
            user_voices[user_id] = DEFAULT_VOICE.copy()

        user_voices[user_id]["rate"] = speed
        save_user_voices(user_voices)
        await ctx.send(f"speaking speed set to **{speed}**")
    else:
        await ctx.send(
            "the speed at which i need this (my mom is kinda homeless) must be formatted like '+20%' or '-10%'"
        )


@bot.command(name="pitch")
async def set_pitch(ctx, pitch: str):
    """set voice pitch (e.g., +20Hz, -10Hz)"""
    user_id = str(ctx.author.id)

    if (
        pitch.endswith("Hz")
        and pitch.replace("Hz", "").replace("+", "").replace("-", "").isdigit()
    ):
        if user_id not in user_voices:
            user_voices[user_id] = DEFAULT_VOICE.copy()

        user_voices[user_id]["pitch"] = pitch
        save_user_voices(user_voices)
        await ctx.send(f"voice pitch set to: **{pitch}**")
    else:
        await ctx.send("pitch needs to be formatted like '+20Hz' or '-10Hz'")


@bot.command(name="volume")
async def set_volume(ctx, volume: str):
    """set volume (e.g., +20%, -10%)"""
    user_id = str(ctx.author.id)

    if (
        volume.endswith("%")
        and volume[1:].replace("%", "").replace("+", "").replace("-", "").isdigit()
    ):
        if user_id not in user_voices:
            user_voices[user_id] = DEFAULT_VOICE.copy()

        user_voices[user_id]["volume"] = volume
        save_user_voices(user_voices)
        await ctx.send(f"volume set to **{volume}**")
    else:
        await ctx.send("volume must be formatted like '+20%' or '-10%'")


@bot.command(name="resetvoice")
async def reset_voice(ctx):
    user_id = str(ctx.author.id)

    if user_id in user_voices:
        del user_voices[user_id]
        save_user_voices(user_voices)
        await ctx.send("voice reset to default!")
    else:
        await ctx.send("you're already using the default voice DUMBASS")


@bot.command(name="ping")
async def ping(ctx):
    latency = round(bot.latency * 1000)
    await ctx.send(f"bro how are we playing table tennis- {latency}ms")


@bot.command(name="sub")
async def add_substitution(ctx, original: str, *, replacement: str):
    """add or update a text substitution for yourself!"""
    user_id = str(ctx.author.id)

    if user_id not in user_subs:
        user_subs[user_id] = {}

    original = original.strip("'\"")
    replacement = replacement.strip("'\"")

    user_subs[user_id][original] = replacement
    save_user_subs(user_subs)

    await ctx.send(
        f"got it, when you type `{original}`, i'll pronounce it as `{replacement}` instead"
    )


@bot.command(name="subs")
async def list_substitutions(ctx):
    """list all your text substitutions"""
    user_id = str(ctx.author.id)

    if user_id in user_subs and user_subs[user_id]:
        subs = user_subs[user_id]

        if len(subs) == 0:
            await ctx.send(
                "you don't have any substitutions, try setting one first bucko"
            )
            return

        subs_list = []
        for i, (original, replacement) in enumerate(subs.items(), 1):
            subs_list.append(f"{i}. `{original}` → `{replacement}`")

        chunk_size = 10
        for i in range(0, len(subs_list), chunk_size):
            chunk = subs_list[i : i + chunk_size]
            await ctx.send("\n".join(chunk))

        await ctx.send(f"\n📋 you have {len(subs)} substitution(s)")
    else:
        await ctx.send(
            "you don't have any substitutions set. use `%sub <original> <replacement>` to add one"
        )


@bot.command(name="unsub")
async def remove_substitution(ctx, original: str):
    """remove a text substitution"""
    user_id = str(ctx.author.id)

    if user_id in user_subs and original in user_subs[user_id]:
        del user_subs[user_id][original]

        if not user_subs[user_id]:
            del user_subs[user_id]

        save_user_subs(user_subs)
        await ctx.send(f"removed substitution for `{original}`")
    else:
        await ctx.send(f"you don't have a substitution for `{original}`")


@bot.command(name="clearsubs")
async def clear_substitutions(ctx):
    """Remove all your text substitutions"""
    user_id = str(ctx.author.id)

    if user_id in user_subs and user_subs[user_id]:
        subs_count = len(user_subs[user_id])
        del user_subs[user_id]
        save_user_subs(user_subs)
        await ctx.send(f"cleared all {subs_count} of your substitution(s)")
    else:
        await ctx.send("you don't got any substitutions to even clear")


@bot.command(name="about")
async def about_command(ctx):
    help_text = """
*yo. i'm leech. i leech off your messages and say stuff for some reason*
*i got a few commands look at 'em*

**main commands:**
`%join` - invite me to your vc
`%leave` - kick me out of your vc (because you want me lynched)
`%skip` - skips the currently playing message
`%clear` - clears the queue while letting the current message play
`%stop` - stops everything and clears the queue
`%say <text>` - generate and send TTS as MP3 file
`%play <file/yt/soundcloud link>` - plays an audio file over vc
`%sub <phrase> <pronunciation>` - per user, allows you to say one thing and have it be pronounced differently
`%subs` - check all your substitutions
`%unsub <phrase>` - removes a substitution for one of your phrases
`%autotts` - toggles me joining your vc automatically when you type in a tts channel

**text channel management:**
`%set <channel_id>` - toggle a certain channel as a TTS channel
`%set` - toggle the current channel as a TTS channel
`%channels` - lists all TTS channels

**voice settings:**
`%voices` - lists all available TTS voices
`%voice <number>` - set your personal voice by number
`%speed <+/-%>` - set speaking speed (e.g., +20%)
`%pitch <+/-Hz>` - set voice pitch (e.g., +20Hz)
`%volume <+/-%>` - set volume (e.g., +20%)
`%myvoice` - show your current voice settings
`%reset` - resets to the default voice

**utility:**
`%ping` - checks the bot latency
`%about` - shows this help message

**unrelated random stuff:**
- i use MS Edge TTS so don't blame me if i say certain things wrong
- these voices are alright. i guess
- i'm multilingual because yeah
- messages starting with a hyphen "-" are ignored
- each user can have their own voice settings and substitutions
- i'm hungry. feed me.
"""
    await ctx.send(help_text)


@bot.event
async def on_message(message):
    if message.author == bot.user:
        return

    if message.content.startswith(COMMAND_PREFIX):
        await bot.process_commands(message)
        return

    guild_id = str(message.guild.id)

    if guild_id in tts_channels and message.channel.id in tts_channels[guild_id]:

        voice_client = None
        for vc in bot.voice_clients:
            if vc.guild == message.guild:
                voice_client = vc
                break

        if not voice_client:

            user_id = str(message.author.id)
            if user_id in autotts_users and message.author.voice:
                try:
                    voice_channel = message.author.voice.channel
                    voice_client = await voice_channel.connect()
                    print(
                        f"auto-joined {voice_channel.name} for {message.author.name}'s auto-tts"
                    )
                except Exception as e:
                    print(f"auto-tts join failed: {e}")
                    return
            else:
                return

        if (
            message.author.voice
            and message.author.voice.channel == voice_client.channel
        ):
            cleaned_text = clean_text(message.content, message.author.id)

            if not cleaned_text:
                return

            try:
                queue_pos = await speak_text(
                    voice_client, cleaned_text, message.author.id, message
                )

            except Exception as e:
                print(f"auto-TTS error: {e}")

    await bot.process_commands(message)


@bot.event
async def on_voice_state_update(member, before, after):
    """auto-leave voice channel when bot is alone"""

    if member.id == bot.user.id:
        return

    for voice_client in bot.voice_clients:
        if voice_client.guild == member.guild:

            members = voice_client.channel.members
            human_count = sum(1 for m in members if not m.bot)

            if human_count == 0 and voice_client.is_connected():
                await voice_client.disconnect()


@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
        await ctx.send("command not found. try looking at `%about`?")
    elif isinstance(error, commands.MissingRequiredArgument):
        if ctx.command.name == "say":
            await ctx.send("please provide text to speak. example: `%say Hello world`")
        elif ctx.command.name == "voice":
            await ctx.send(
                "please give me a *correct* voice number. something like `%voice 1`"
            )
        elif ctx.command.name == "speed":
            await ctx.send(
                "please give me a *correct* speed value. maybe try `%speed +20%`"
            )
        elif ctx.command.name == "pitch":
            await ctx.send(
                "please give me a *correct* pitch value. `%pitch +20Hz` works"
            )
        elif ctx.command.name == "volume":
            await ctx.send(
                "please give me a *correct* volume value. `%volume +20%` is really simple to type"
            )
        else:
            await ctx.send(f"missing argument: {error}")
    elif isinstance(error, commands.BadArgument):
        await ctx.send("invalid argument? check the command usage with `%about`")
    else:
        await ctx.send(f"error: {error}")


if __name__ == "__main__":
    print("=" * 50)
    print("starting leech...")
    print("=" * 50)
    print(f"✅ TTS channels loaded: {len(tts_channels)}")
    print(f"✅ user voice profiles: {len(user_voices)}")
    print("=" * 50)

    try:
        bot.run(TOKEN)
    except discord.LoginFailure:
        print("❌ invalid Discord bot token!")
    except Exception as e:
        print(f"❌ error starting bot: {e}")
