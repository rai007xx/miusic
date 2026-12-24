# Glass Music Bot — সেটআপ

## ১. Discord Developer Portal
1. discord.com/developers/applications → আপনার অ্যাপ → **Bot** → **Reset Token** (পুরোনোটা ফাঁস হয়ে গেছে)।
2. **Public Bot** চালু রাখুন, যাতে অন্যরা অ্যাড করতে পারে।

## ২. কম্পিউটারে চালানো (Windows)
1. Python 3.12 ইনস্টল করুন ("Add to PATH" টিক দিন)।
2. FFmpeg ইনস্টল: `winget install ffmpeg`, তারপর টার্মিনাল নতুন করে খুলুন।
3. `.env.example` কপি করে নাম দিন `.env`, ভেতরে নতুন টোকেন বসান।
4. এই ফোল্ডারে:

        pip install -r requirements.txt
        python bot.py

5. টার্মিনালে যে **Invite** লিংক আসবে সেটা দিয়ে সার্ভারে অ্যাড করুন। এই লিংকই অন্যদের দিতে পারবেন।

## ৩. ২৪/৭ চালানো (Linux সার্ভার / VPS)
    docker build -t musicbot .
    docker run -d --restart unless-stopped --env-file .env musicbot

## ব্যবহার
`/play গানের নাম` · `/queue` · `/stop`
বাটন: আগের, পজ/রিজিউম, স্কিপ, স্টপ, ভলিউম কম/বেশি, লুপ, শাফল

## সমস্যা হলে
- গান চলে না: `pip install -U "yt-dlp[default]"` দিয়ে আপডেট করুন।
- "Sign in to confirm you're not a bot": YouTube ওই সার্ভারের IP আটকাচ্ছে, বাসার ইন্টারনেটে চালিয়ে দেখুন।
