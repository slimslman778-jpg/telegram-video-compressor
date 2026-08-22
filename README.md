# Telegram Video Compressor Bot

بوت حقيقي لضغط وتحويل فيديوهات تيليجرام باستخدام FFmpeg وTelethon.
يدعم ملفات أكبر من حدود Bot API التقليدية لأن تنزيل الوسائط يتم عبر MTProto/Telethon.

## المتطلبات
- Python 3.11+
- FFmpeg مثبت وموجود في PATH
- Telegram API ID و API Hash من my.telegram.org
- Bot Token من @BotFather

## التشغيل
1. انسخ `.env.example` إلى `.env`.
2. ضع BOT_TOKEN و API_ID و API_HASH.
3. ثبّت المتطلبات:
   `pip install -r requirements.txt`
4. شغّل:
   `python bot.py`

عند أول تشغيل قد يطلب Telethon تسجيل جلسة البوت. استخدم Bot Token عندما يطلبه البرنامج.

## ملاحظات
- المستخدم يرسل الفيديو للبوت.
- البوت يعرض ضغط قوي/متوسط/جودة عالية ودقات 360p/480p/720p.
- FFmpeg يقوم بالضغط الحقيقي.
- الملفات المؤقتة تحذف بعد الإرسال.
- لا تضع Bot Token داخل الكود أو ترفعه إلى GitHub.
