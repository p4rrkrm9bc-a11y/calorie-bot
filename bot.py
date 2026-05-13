import json
import base64
import re
from datetime import datetime
import logging
import os

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters
)

from openai import OpenAI

# =========================
# НАСТРОЙКИ (токены из переменных окружения)
# =========================

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")


if not TELEGRAM_TOKEN or not OPENAI_API_KEY:
    print("ОШИБКА: Не заданы переменные окружения TELEGRAM_TOKEN и OPENAI_API_KEY")
    exit(1)

client = OpenAI(api_key=OPENAI_API_KEY)

# =========================
# ЛОГИРОВАНИЕ
# =========================
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

# =========================
# ФАЙЛЫ ДЛЯ ХРАНЕНИЯ
# =========================
USERS_FILE = "users.json"
FOOD_LOG_FILE = "food_logs.json"

def load_json(filename):
    try:
        with open(filename, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

def save_json(filename, data):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

users = load_json(USERS_FILE)
food_logs = load_json(FOOD_LOG_FILE)

# =========================
# РАСЧЁТ КАЛОРИЙ
# =========================
def calculate_calories(weight, height, age, goal):
    bmr = 10 * weight + 6.25 * height - 5 * age + 5
    
    if goal == "похудение":
        return int(bmr - 400)
    elif goal == "набор":
        return int(bmr + 300)
    return int(bmr)

# =========================
# КОМАНДА /START
# =========================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🍽️ Привет! Я бот для подсчёта калорий!\n\n"
        "📝 Команды:\n"
        "/profile — создать профиль (вес, рост, возраст, цель)\n"
        "/stats — показать статистику за сегодня\n"
        "/help — помощь\n\n"
        "📸 Просто отправь фото еды, и я посчитаю калории!"
    )

# =========================
# КОМАНДА /PROFILE
# =========================
async def profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📝 Отправь данные в формате:\n\n"
        "Вес Рост Возраст Цель\n\n"
        "Цель может быть: похудение, набор, поддержание\n\n"
        "Пример:\n"
        "75 175 30 похудение\n\n"
        "*(вес в кг, рост в см, возраст в годах)*"
    )

# =========================
# КОМАНДА /HELP
# =========================
async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📖 Помощь:\n\n"
        "1. Создай профиль через /profile\n"
        "2. Отправляй фото еды\n"
        "3. Смотри статистику через /stats\n\n"
        "⚠️ Бот в бета-версии, калории могут быть неточными!\n\n"
        "📊 Формат профиля: вес(кг) рост(см) возраст цель"
    )

# =========================
# ОБРАБОТКА ТЕКСТА
# =========================
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    text = update.message.text.strip()
    
    parts = text.split()
    
    if len(parts) == 4:
        try:
            weight = float(parts[0])
            height = float(parts[1])
            age = int(parts[2])
            goal = parts[3].lower()
            
            if goal not in ["похудение", "набор", "поддержание"]:
                await update.message.reply_text(
                    "❌ Цель должна быть: похудение, набор или поддержание"
                )
                return
            
            calories = calculate_calories(weight, height, age, goal)
            
            users[user_id] = {
                "weight": weight,
                "height": height,
                "age": age,
                "goal": goal,
                "calories": calories,
                "date": str(datetime.now())
            }
            
            save_json(USERS_FILE, users)
            
            await update.message.reply_text(
                f"✅ Профиль сохранён!\n\n"
                f"📊 Твоя норма: {calories} ккал/день\n"
                f"🎯 Цель: {goal}\n\n"
                f"Теперь отправляй фото еды! 🍕"
            )
        except ValueError:
            await update.message.reply_text("❌ Ошибка! Используй числа: вес рост возраст")
    else:
        await update.message.reply_text(
            "❌ Неправильный формат!\n"
            "Используй: 75 175 30 похудение"
        )

# =========================
# КОМАНДА /STATS
# =========================
async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    
    today = datetime.now().date()
    logs = food_logs.get(user_id, [])
    
    today_logs = [item for item in logs if datetime.fromisoformat(item["time"]).date() == today]
    total_calories = sum(item["calories"] for item in today_logs)
    
    user_profile = users.get(user_id, {})
    daily_norm = user_profile.get("calories", 0)
    
    if daily_norm > 0:
        remaining = daily_norm - total_calories
        if remaining >= 0:
            status = "✅ В норме"
        else:
            status = "⚠️ Превышение"
        await update.message.reply_text(
            f"📊 Сегодняшняя статистика:\n\n"
            f"🍽️ Съедено: {total_calories} ккал\n"
            f"🎯 Норма: {daily_norm} ккал\n"
            f"⚡ Осталось: {remaining} ккал\n"
            f"{status}\n\n"
            f"📸 Отправь ещё фото для подсчёта!"
        )
    else:
        await update.message.reply_text(
            f"🍽️ Сегодня съедено: {total_calories} ккал\n\n"
            f"⚠️ Создай профиль через /profile!"
        )

# =========================
# ОБРАБОТКА ФОТО
# =========================
async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    
    if user_id not in users:
        await update.message.reply_text(
            "⚠️ Сначала создай профиль через /profile !"
        )
        return
    
    status_msg = await update.message.reply_text("🤖 Анализирую фото...")
    
    try:
        photo = update.message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        image_bytes = await file.download_as_bytearray()
        base64_image = base64.b64encode(image_bytes).decode("utf-8")
        
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "Определи блюдо на фото и примерное количество калорий. "
                                    "Ответь в формате: Название блюда - примерно XXX ккал"
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{base64_image}"
                            }
                        }
                    ]
                }
            ],
            max_tokens=200
        )
        
        result = response.choices[0].message.content
        
        numbers = re.findall(r'\d+', result)
        calories = int(numbers[0]) if numbers else 0
        
        if user_id not in food_logs:
            food_logs[user_id] = []
        
        food_logs[user_id].append({
            "time": datetime.now().isoformat(),
            "calories": calories,
            "description": result
        })
        
        save_json(FOOD_LOG_FILE, food_logs)
        
        daily_total = sum(item["calories"] for item in food_logs[user_id] 
                         if datetime.fromisoformat(item["time"]).date() == datetime.now().date())
        
        await status_msg.edit_text(
            f"🍽️ Результат анализа:\n\n"
            f"{result}\n\n"
            f"📊 За сегодня: {daily_total} ккал"
        )
        
    except Exception as e:
        await status_msg.edit_text(
            f"❌ Ошибка: {str(e)}\n\n"
            f"Проверь API ключ OpenAI"
        )
        print(f"Ошибка: {e}")

# =========================
# ЗАПУСК
# =========================
def main():
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("profile", profile))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    
    print("🤖 Бот запущен!")
    app.run_polling()

if __name__ == "__main__":
    main()