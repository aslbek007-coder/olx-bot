# OLX → Telegram bot (GitHub Actions)

Toshkentdagi kvartira e'lonlarini OLX.uz'dan har soatda olib, @olx_uy_elonlari kanaliga joylaydi.
Narxi "Kelishilgan" bo'lgan e'lonlar chiqmaydi. Obuna ham, AI ham kerak emas, GitHub'da bepul ishlaydi.

## O'rnatish (bir marta, ~10 daqiqa)

1. **Repo oching.** github.com → **New repository** → nomi masalan `olx-bot` → **Private** → *Create*.
2. **Fayllarni yuklang.** *uploading an existing file* havolasini bosing va arxivdan chiqqan **hamma narsani** (`.github` papkasi bilan birga) sudrab tashlang → *Commit changes*.
   - Agar `.github` papkasi yuklanmasa: **Add file → Create new file**, nomiga `.github/workflows/bot.yml` deb yozing va `bot.yml` ichidagini nusxalab qo'ying.
3. **Bot tokenini qo'shing.** Repo → **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `BOT_TOKEN`
   - Secret: @BotFather bergan token (`123456:ABC...`)
4. **Ruxsat bering.** **Settings → Actions → General → Workflow permissions** → **Read and write permissions** → *Save*.
5. **Botni kanalga admin qiling.** Kanal sozlamalari → Administrators → botingizni qo'shing ("Post messages" ruxsati bilan).
   - Kanal nomi boshqa bo'lsa: Settings → Secrets and variables → Actions → **Variables** → `CHANNEL_ID` = `@kanal_nomi`.

## Sinash

1. Repo → **Actions** → chapda **OLX bot** → **Run workflow** → ✅ *Sinov rejimi* → **Run**.
   Logda postlar matni chiqadi, kanalga hech narsa yuborilmaydi.
2. Hammasi joyida bo'lsa, xuddi shunday **Sinov rejimisiz** ishga tushiring. Birinchi safar faqat 5 ta eng yangi e'lon chiqadi.
3. Shundan keyin bot har soatda o'zi ishlaydi.

## Sozlamalar (`bot.py` boshida)

- `SEARCH_URLS`: qidiruv havolalari (sotuv + ijara). OLX'da filtr qo'yib, havolasini shu yerga qo'yishingiz mumkin.
- `PAGES_PER_URL`: har bir qidiruvdan nechta sahifa olinadi.
- `MAX_POSTS_PER_RUN`: bir soatda ko'pi bilan nechta post chiqadi.
- `SKIP_TORG = True`: "torg bor" e'lonlarni ham o'tkazib yuboradi.

## Muammo bo'lsa

- **Actions → oxirgi ishga tushirish → loglarni** oching va menga yuboring.
- `OLX'dan birorta ham e'lon olinmadi`: OLX GitHub serverlarini bloklagan yoki sayt tuzilishi o'zgargan bo'lishi mumkin.
- `chat not found` / `not enough rights`: bot kanalga admin qilinmagan yoki `CHANNEL_ID` noto'g'ri.
