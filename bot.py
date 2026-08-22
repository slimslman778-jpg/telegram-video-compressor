import asyncio
import os
import shutil
import subprocess
import uuid
from pathlib import Path

from dotenv import load_dotenv
from telethon import TelegramClient, events, Button

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
API_ID = int(os.getenv("API_ID", "0"))
API_HASH = os.getenv("API_HASH", "").strip()
MAX_CONCURRENT_JOBS = int(os.getenv("MAX_CONCURRENT_JOBS", "1"))
MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "1000"))

BASE = Path(__file__).resolve().parent
DOWNLOADS = BASE / "downloads"
OUTPUTS = BASE / "outputs"
DOWNLOADS.mkdir(exist_ok=True)
OUTPUTS.mkdir(exist_ok=True)

if not BOT_TOKEN or not API_ID or not API_HASH:
    raise SystemExit("ضع BOT_TOKEN و API_ID و API_HASH في ملف .env")

sem = asyncio.Semaphore(MAX_CONCURRENT_JOBS)
jobs = {}

client = TelegramClient(
    str(BASE / "video_compressor_bot"),
    API_ID,
    API_HASH,
)

def human_size(n):
    n = float(n)
    for unit in ["B", "KB", "MB", "GB"]:
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"

def ffmpeg_exists():
    return shutil.which("ffmpeg") is not None

def get_duration(path):
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True
    )
    try:
        return float(p.stdout.strip())
    except Exception:
        return 0.0

def compress(src, dst, mode, height=None):
    # CRF lower = higher quality/larger size.
    crf = {"strong": 31, "medium": 27, "high": 23}[mode]
    preset = "veryfast" if mode != "high" else "faster"

    cmd = [
        "ffmpeg", "-y", "-i", str(src),
        "-map", "0:v:0", "-map", "0:a?",
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k",
        "-movflags", "+faststart",
    ]
    if height:
        cmd += ["-vf", f"scale=-2:{height}"]
    cmd += [str(dst)]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-2500:])

async def progress_message(event, text):
    try:
        return await event.edit(text)
    except Exception:
        return None

@client.on(events.NewMessage(pattern=r"^/start$"))
async def start(event):
    await event.respond(
        "🎬 **بوت ضغط الفيديو الحقيقي**\n\n"
        "أرسل لي فيديو وسأقوم بضغطه فعليًا باستخدام FFmpeg.\n\n"
        "يدعم أحجامًا كبيرة حسب موارد السيرفر.",
        buttons=[[Button.inline("ℹ️ طريقة الاستخدام", b"help")]]
    )

@client.on(events.CallbackQuery(data=b"help"))
async def help_cb(event):
    await event.answer()
    await event.edit(
        "1️⃣ أرسل الفيديو.\n"
        "2️⃣ اختر مستوى الضغط أو الدقة.\n"
        "3️⃣ انتظر المعالجة.\n"
        "4️⃣ يصلك الفيديو المضغوط مع الحجم ونسبة التوفير."
    )

@client.on(events.NewMessage(func=lambda e: e.media is not None and not e.message.message.startswith("/")))
async def media_handler(event):
    # We only process likely video/document media.
    if not event.file:
        return

    size = event.file.size or 0
    if size > MAX_FILE_SIZE_MB * 1024 * 1024:
        await event.respond(f"❌ الحد الحالي للملف هو {MAX_FILE_SIZE_MB} MB.")
        return

    if not ffmpeg_exists():
        await event.respond("❌ FFmpeg غير مثبت على السيرفر.")
        return

    job_id = uuid.uuid4().hex[:10]
    jobs[job_id] = {"chat": event.chat_id, "src": None}

    await event.respond(
        f"📥 تم استلام الملف: **{human_size(size)}**\n\nاختر العملية:",
        buttons=[
            [Button.inline("🚀 ضغط قوي", f"strong:{job_id}".encode())],
            [Button.inline("⚖️ ضغط متوسط", f"medium:{job_id}".encode())],
            [Button.inline("✨ جودة عالية", f"high:{job_id}".encode())],
            [Button.inline("📱 360p", f"medium360:{job_id}".encode())],
            [Button.inline("📱 480p", f"medium480:{job_id}".encode())],
            [Button.inline("📺 720p", f"medium720:{job_id}".encode())],
        ]
    )

@client.on(events.CallbackQuery(pattern=rb"^(strong|medium|high|medium360|medium480|medium720):"))
async def process_cb(event):
    await event.answer("بدأت المعالجة...")
    action, job_id = event.data.decode().split(":", 1)
    job = jobs.get(job_id)
    if not job:
        await event.edit("❌ انتهت صلاحية هذه العملية.")
        return

    async with sem:
        src = None
        dst = None
        try:
            await event.edit("📥 جاري تنزيل الفيديو إلى السيرفر...")
            # Get the original message that owns this callback's buttons.
            # The callback message is the bot's reply, so locate the media from
            # the recent messages in the same chat using the user's latest media.
            chat = await client.get_entity(event.chat_id)
            media_msg = None
            async for m in client.iter_messages(chat, limit=30):
                if m.sender_id == event.sender_id and m.file and (m.file.size or 0) > 0:
                    media_msg = m
                    break
            if media_msg is None:
                raise RuntimeError("لم أجد رسالة الفيديو الأصلية.")

            job_dir = DOWNLOADS / job_id
            job_dir.mkdir(exist_ok=True)
            src = job_dir / "input"
            await client.download_media(media_msg, file=str(src))
            job["src"] = str(src)

            if not src.exists():
                raise RuntimeError("فشل تنزيل الفيديو.")

            await event.edit(
                f"⚙️ جاري الضغط الحقيقي...\n"
                f"الحجم الأصلي: **{human_size(src.stat().st_size)}**"
            )

            mode = "strong"
            height = None
            if action.startswith("medium"):
                mode = "medium"
            elif action == "high":
                mode = "high"

            if action.endswith("360"):
                height = 360
            elif action.endswith("480"):
                height = 480
            elif action.endswith("720"):
                height = 720

            dst = OUTPUTS / f"{job_id}.mp4"
            await asyncio.to_thread(compress, src, dst, mode, height)

            original = src.stat().st_size
            new_size = dst.stat().st_size
            saved = max(0, 100 - (new_size / original * 100)) if original else 0

            await event.edit("📤 انتهى الضغط، جاري رفع الفيديو إلى تيليجرام...")
            caption = (
                "✅ **تم ضغط الفيديو بنجاح**\n\n"
                f"📦 الأصلي: {human_size(original)}\n"
                f"📦 الجديد: {human_size(new_size)}\n"
                f"📉 التوفير: {saved:.1f}%\n"
                f"🎛️ الوضع: {action}"
            )
            await client.send_file(
                event.chat_id,
                str(dst),
                caption=caption,
                supports_streaming=True
            )
            await event.delete()

        except Exception as exc:
            await event.edit(f"❌ حدث خطأ أثناء المعالجة:\n`{str(exc)[:1800]}`")
        finally:
            try:
                if src and src.exists():
                    src.unlink()
                if dst and dst.exists():
                    dst.unlink()
                if job_id in jobs:
                    del jobs[job_id]
            except Exception:
                pass

async def main():
    print("Starting Telegram video compressor...")
    await client.start(bot_token=BOT_TOKEN)
    me = await client.get_me()
    print(f"Bot running: @{me.username}")
    await client.run_until_disconnected()

if __name__ == "__main__":
    asyncio.run(main())
