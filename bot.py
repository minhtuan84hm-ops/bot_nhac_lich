#!/usr/bin/env python3
"""
Telegram Meeting Reminder Bot
Nhắc lịch họp tự động với đầy đủ tính năng
"""

import os
import sys
import json
import asyncio
import logging

# Reconfigure stdout/stderr to use utf-8 to prevent encoding crashes on Windows cmd/powershell
sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')
from datetime import datetime, timedelta, timezone, time
from pathlib import Path
import re

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
    JobQueue,
)

# Load environment variables from .env file if it exists
if os.path.exists(".env"):
    with open(".env", "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, val = line.split("=", 1)
                os.environ[key.strip()] = val.strip()

# ─── Config ───────────────────────────────────────────────────────────────────
BOT_TOKEN = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
DATA_FILE = Path("meetings.json")
ICT = timezone(timedelta(hours=7))

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ─── Data helpers ─────────────────────────────────────────────────────────────

def load_meetings() -> dict:
    if DATA_FILE.exists():
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error loading meetings JSON: {e}")
            return {}
    return {}


def save_meetings(data: dict):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def get_user_meetings(user_id: str) -> list:
    data = load_meetings()
    return data.get(user_id, [])


def save_user_meetings(user_id: str, meetings: list):
    data = load_meetings()
    data[user_id] = meetings
    save_meetings(data)


def gen_id() -> str:
    import uuid
    return uuid.uuid4().hex[:8]


# ─── Parse datetime từ text tự nhiên ─────────────────────────────────────────

MONTHS_VI = {
    "tháng 1": 1, "tháng 2": 2, "tháng 3": 3, "tháng 4": 4,
    "tháng 5": 5, "tháng 6": 6, "tháng 7": 7, "tháng 8": 8,
    "tháng 9": 9, "tháng 10": 10, "tháng 11": 11, "tháng 12": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

def parse_datetime(text: str) -> datetime | None:
    """
    Hỗ trợ các định dạng thời gian tiếng Việt linh hoạt:
      - DD/MM/YYYY HH:MM
      - DD-MM-YYYY HH:MM
      - DD/MM HH:MM
      - ngày mai HH:MM / mai HH:MM
      - thứ X HH:MM / chủ nhật HH:MM
      - HH:MM (mặc định hôm nay hoặc ngày mai nếu giờ đã qua)
    """
    text = text.strip().lower()
    # Loại bỏ các từ phụ trợ tiếng Việt
    text = re.sub(r"\b(lúc|vào|ngày)\b", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    
    # Chuẩn hóa định dạng giờ: "14h30", "14h", "14g30", "14 giờ 30" -> "14:30"
    text = re.sub(r"(\d{1,2})\s*(?:h|g|giờ)\s*(\d{2})?", lambda m: f"{m.group(1)}:{m.group(2) or '00'}", text)
    
    now = datetime.now(ICT)
    
    # Định nghĩa các ngày trong tuần
    weekdays_map = {
        "hai": 0, "2": 0,
        "ba": 1, "3": 1,
        "tư": 2, "4": 2,
        "năm": 3, "5": 3,
        "sáu": 4, "6": 4,
        "bảy": 5, "7": 5,
        "chủ nhật": 6, "cn": 6
    }
    
    # Tìm phần giờ phút HH:MM
    time_match = re.search(r"(\d{1,2}):(\d{2})", text)
    if not time_match:
        return None
    h, mi = map(int, time_match.groups())
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
        
    # Lấy phần ngày bằng cách loại bỏ giờ phút ra khỏi chuỗi
    date_part = text.replace(time_match.group(0), "").strip()
    date_part = re.sub(r"\s+", " ", date_part).strip()
    
    # Hôm nay
    if not date_part or date_part in ["hôm nay", "nay"]:
        dt = now.replace(hour=h, minute=mi, second=0, microsecond=0)
        if dt < now:
            dt += timedelta(days=1)
        return dt
        
    # Ngày mai
    if date_part in ["mai", "ngày mai"]:
        dt = now + timedelta(days=1)
        return dt.replace(hour=h, minute=mi, second=0, microsecond=0)
        
    # Ngày kia / mốt
    if date_part in ["kia", "ngày kia", "mốt"]:
        dt = now + timedelta(days=2)
        return dt.replace(hour=h, minute=mi, second=0, microsecond=0)
        
    # Thứ trong tuần (ví dụ: thứ 2, thứ ba, cn)
    for name, wd in weekdays_map.items():
        if f"thứ {name}" in date_part or (name == "chủ nhật" and "chủ nhật" in date_part) or (name == "cn" and "cn" in date_part):
            current_wd = now.weekday()
            days_ahead = wd - current_wd
            # Nếu thứ đó trùng hôm nay nhưng giờ đã qua, hoặc thứ đã qua trong tuần -> chuyển sang tuần sau
            if days_ahead < 0 or (days_ahead == 0 and now.replace(hour=h, minute=mi, second=0, microsecond=0) < now):
                days_ahead += 7
            dt = now + timedelta(days=days_ahead)
            return dt.replace(hour=h, minute=mi, second=0, microsecond=0)
            
    # Định dạng DD/MM/YYYY hoặc DD-MM-YYYY
    m = re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", date_part)
    if m:
        d, mo, y = map(int, m.groups())
        try:
            return datetime(y, mo, d, h, mi, tzinfo=ICT)
        except ValueError:
            pass
            
    # Định dạng DD/MM hoặc DD-MM
    m = re.search(r"(\d{1,2})[/-](\d{1,2})", date_part)
    if m:
        d, mo = map(int, m.groups())
        try:
            dt = datetime(now.year, mo, d, h, mi, tzinfo=ICT)
            if dt < now:
                dt = dt.replace(year=now.year + 1)
            return dt
        except ValueError:
            pass
            
    return None


# ─── Reminder job ─────────────────────────────────────────────────────────────

async def send_reminder(context: ContextTypes.DEFAULT_TYPE):
    """Gửi nhắc nhở cho một cuộc họp cụ thể"""
    job = context.job
    chat_id, meeting_id, minutes_before = job.data

    meetings = get_user_meetings(str(chat_id))
    meeting = next((m for m in meetings if m["id"] == meeting_id), None)

    if not meeting:
        return

    meet_time = datetime.fromisoformat(meeting["datetime"]).astimezone(ICT)

    if minutes_before == 0:
        msg = (
            f"🔔 <b>ĐẾN GIỜ HỌP RỒI!</b>\n\n"
            f"📋 <b>{meeting['title']}</b>\n"
            f"🕐 {meet_time.strftime('%H:%M - %d/%m/%Y')}\n"
        )
    else:
        msg = (
            f"⏰ <b>Nhắc nhở: còn {minutes_before} phút nữa!</b>\n\n"
            f"📋 <b>{meeting['title']}</b>\n"
            f"🕐 {meet_time.strftime('%H:%M - %d/%m/%Y')}\n"
        )

    if meeting.get("note"):
        msg += f"📝 {meeting['note']}\n"

    await context.bot.send_message(
        chat_id=chat_id,
        text=msg,
        parse_mode="HTML",
    )


def schedule_meeting_reminders(app: Application, chat_id: int, meeting: dict):
    """Đặt các job nhắc nhở 30 phút trước, 10 phút trước và đúng giờ"""
    meet_time = datetime.fromisoformat(meeting["datetime"])
    if meet_time.tzinfo is None:
        meet_time = meet_time.replace(tzinfo=ICT)
    now = datetime.now(ICT)
    mid = meeting["id"]
    jq: JobQueue = app.job_queue

    for minutes_before in [30, 10, 0]:
        remind_at = meet_time - timedelta(minutes=minutes_before)
        if remind_at > now:
            jq.run_once(
                send_reminder,
                when=remind_at,
                data=(chat_id, mid, minutes_before),
                name=f"remind_{mid}_{minutes_before}",
                chat_id=chat_id,
            )
            logger.info(f"Scheduled reminder for meeting {mid} at {remind_at} in chat {chat_id}")


def cancel_meeting_reminders(app: Application, meeting_id: str):
    """Hủy tất cả job nhắc nhở của một cuộc họp"""
    jq: JobQueue = app.job_queue
    for minutes_before in [30, 10, 0]:
        name = f"remind_{meeting_id}_{minutes_before}"
        jobs = jq.get_jobs_by_name(name)
        for job in jobs:
            job.schedule_removal()


# ─── Daily digest job ─────────────────────────────────────────────────────────

async def daily_digest(context: ContextTypes.DEFAULT_TYPE):
    """Gửi tóm tắt lịch hàng ngày vào 7:00 sáng"""
    data = load_meetings()
    today = datetime.now(ICT).date()

    for user_id_str, meetings in data.items():
        today_meetings = [
            m for m in meetings
            if datetime.fromisoformat(m["datetime"]).astimezone(ICT).date() == today
        ]

        if not today_meetings:
            continue

        today_meetings.sort(key=lambda m: m["datetime"])
        lines = [f"☀️ <b>Lịch họp hôm nay ({today.strftime('%d/%m/%Y')})</b>\n"]

        for i, m in enumerate(today_meetings, 1):
            t = datetime.fromisoformat(m["datetime"]).astimezone(ICT)
            lines.append(f"{i}. 🕐 <b>{t.strftime('%H:%M')}</b> — {m['title']}")
            if m.get("note"):
                lines.append(f"   📝 {m['note']}")

        lines.append("\nChúc bạn một ngày làm việc hiệu quả! 💪")

        try:
            await context.bot.send_message(
                chat_id=int(user_id_str),
                text="\n".join(lines),
                parse_mode="HTML",
            )
        except Exception as e:
            logger.warning(f"Could not send digest to {user_id_str}: {e}")


# ─── Commands ─────────────────────────────────────────────────────────────────

def get_main_menu_keyboard():
    keyboard = [
        [
            InlineKeyboardButton("📅 Lịch hôm nay", callback_data="menu_today"),
            InlineKeyboardButton("🗓️ Lịch 7 ngày", callback_data="menu_week"),
        ],
        [
            InlineKeyboardButton("📋 Tất cả lịch", callback_data="menu_all"),
            InlineKeyboardButton("🗑️ Xóa lịch", callback_data="menu_delete"),
        ],
        [
            InlineKeyboardButton("💡 Hướng dẫn thêm lịch", callback_data="menu_help_add"),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    text = (
        f"👋 Xin chào <b>{user.first_name}</b>!\n\n"
        "Tôi là bot nhắc lịch họp tự động thông minh của bạn. "
        "Tôi sẽ tự động nhắc bạn trước cuộc họp <b>30 phút</b>, <b>10 phút</b> và <b>đúng giờ họp</b>.\n\n"
        "Bạn có thể sử dụng các nút dưới đây để thao tác nhanh hoặc gõ tin nhắn tự do để thêm lịch họp!"
    )
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=get_main_menu_keyboard())


async def cmd_them(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Thêm lịch họp mới: /them Tên | Thời gian | Ghi chú"""
    user_id = str(update.effective_user.id)
    args_text = " ".join(context.args).strip() if context.args else ""

    if not args_text:
        await update.message.reply_text(
            "📝 <b>Cách dùng lệnh /them:</b>\n"
            "<code>/them Tên cuộc họp | Thời gian | Ghi chú (tùy chọn)</code>\n\n"
            "<b>Ví dụ thời gian:</b>\n"
            "• <code>25/12/2025 14:00</code>\n"
            "• <code>ngày mai lúc 14h30</code>\n"
            "• <code>thứ 2 9:00</code>\n"
            "• <code>14:00</code> (mặc định hôm nay/ngày mai)\n\n"
            "<b>Ví dụ đầy đủ:</b>\n"
            "<code>/them Họp review | ngày mai lúc 14h30 | Link Zoom: ...</code>\n\n"
            "💡 <i>Mẹo: Bạn có thể gửi thẳng tin nhắn dạng <b>Tên | Thời gian | Ghi chú</b> mà không cần gõ lệnh <code>/them</code>!</i>",
            parse_mode="HTML",
        )
        return

    parts = [p.strip() for p in args_text.split("|")]
    if len(parts) < 2:
        await update.message.reply_text(
            "❌ Thiếu thông tin. Dùng: <code>/them Tên | Thời gian | Ghi chú</code>",
            parse_mode="HTML",
        )
        return

    title = parts[0]
    time_str = parts[1]
    note = parts[2] if len(parts) >= 3 else ""

    meet_time = parse_datetime(time_str)
    if not meet_time:
        await update.message.reply_text(
            f"❌ Không hiểu thời gian: <code>{time_str}</code>\n\n"
            "Hãy thử: <code>25/12/2025 14:00</code> hoặc <code>ngày mai lúc 14h30</code>",
            parse_mode="HTML",
        )
        return

    if meet_time < datetime.now(ICT):
        await update.message.reply_text(
            "❌ Thời gian này đã qua rồi! Vui lòng nhập thời gian trong tương lai.",
            parse_mode="HTML",
        )
        return

    meeting = {
        "id": gen_id(),
        "title": title,
        "datetime": meet_time.isoformat(),
        "note": note,
        "created_at": datetime.now(ICT).isoformat(),
    }

    meetings = get_user_meetings(user_id)
    meetings.append(meeting)
    save_user_meetings(user_id, meetings)

    # Schedule reminders
    schedule_meeting_reminders(context.application, update.effective_user.id, meeting)

    msg = (
        f"✅ <b>Đã thêm lịch họp!</b>\n\n"
        f"📋 <b>{title}</b>\n"
        f"🕐 {meet_time.strftime('%H:%M - %d/%m/%Y')}\n"
    )
    if note:
        msg += f"📝 {note}\n"
    msg += "\n⏰ Tôi sẽ nhắc bạn <b>30 phút</b>, <b>10 phút</b> trước và đúng giờ họp!"

    keyboard = [[InlineKeyboardButton("📅 Lịch hôm nay", callback_data="menu_today"), InlineKeyboardButton("❌ Đóng", callback_data="close")]]
    await update.message.reply_text(msg, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))


def format_meeting_list(meetings: list, title: str) -> str:
    if not meetings:
        return f"📭 <b>{title}</b>\n\nKhông có lịch họp nào."

    lines = [f"📅 <b>{title}</b>\n"]
    for i, m in enumerate(meetings, 1):
        t = datetime.fromisoformat(m["datetime"]).astimezone(ICT)
        now = datetime.now(ICT)
        delta = t - now

        if delta.total_seconds() < 0:
            time_label = "⚫ Đã qua"
        elif delta.total_seconds() < 3600:
            time_label = f"🔴 Còn {int(delta.total_seconds()//60)} phút"
        elif delta.total_seconds() < 86400:
            time_label = f"🟡 Còn {int(delta.total_seconds()//3600)} giờ"
        else:
            days = delta.days
            time_label = f"🟢 Còn {days} ngày"

        lines.append(
            f"<b>{i}. {m['title']}</b>\n"
            f"   🕐 {t.strftime('%H:%M - %d/%m/%Y')} | {time_label}\n"
            + (f"   📝 {m['note']}\n" if m.get("note") else "")
        )

    return "\n".join(lines)


async def cmd_lich(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Xem lịch họp hôm nay hoặc ngày cụ thể: /lich [ngày]"""
    user_id = str(update.effective_user.id)
    meetings = get_user_meetings(user_id)
    now = datetime.now(ICT)
    
    args_text = " ".join(context.args).strip() if context.args else ""
    
    if args_text:
        target_date = None
        date_str = args_text.lower()
        if date_str in ["mai", "ngày mai"]:
            target_date = (now + timedelta(days=1)).date()
            title_label = f"Lịch ngày mai ({(now + timedelta(days=1)).strftime('%d/%m/%Y')})"
        elif date_str in ["kia", "ngày kia", "mốt"]:
            target_date = (now + timedelta(days=2)).date()
            title_label = f"Lịch ngày kia ({(now + timedelta(days=2)).strftime('%d/%m/%Y')})"
        elif date_str in ["hôm nay", "nay"]:
            target_date = now.date()
            title_label = f"Lịch hôm nay ({now.strftime('%d/%m/%Y')})"
        else:
            # Check DD/MM/YYYY
            m = re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", date_str)
            if m:
                d, mo, y = map(int, m.groups())
                try:
                    target_date = datetime(y, mo, d).date()
                    title_label = f"Lịch ngày {d:02d}/{mo:02d}/{y}"
                except ValueError:
                    pass
            else:
                # Check DD/MM
                m = re.search(r"(\d{1,2})[/-](\d{1,2})", date_str)
                if m:
                    d, mo = map(int, m.groups())
                    try:
                        target_date = datetime(now.year, mo, d).date()
                        title_label = f"Lịch ngày {d:02d}/{mo:02d}"
                    except ValueError:
                        pass
        
        if not target_date:
            await update.message.reply_text(
                f"❌ Không hiểu ngày: <code>{args_text}</code>\n\n"
                "Hãy thử: <code>/lich</code>, <code>/lich mai</code>, hoặc <code>/lich 25/12</code>",
                parse_mode="HTML"
            )
            return
    else:
        target_date = now.date()
        title_label = f"Lịch hôm nay ({now.strftime('%d/%m/%Y')})"

    day_meetings = sorted(
        [m for m in meetings if datetime.fromisoformat(m["datetime"]).astimezone(ICT).date() == target_date],
        key=lambda m: m["datetime"],
    )

    text = format_meeting_list(day_meetings, title_label)
    await update.message.reply_text(text, parse_mode="HTML")


async def cmd_lich_tuan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Xem lịch họp tuần này"""
    user_id = str(update.effective_user.id)
    meetings = get_user_meetings(user_id)
    now = datetime.now(ICT)
    week_end = now + timedelta(days=7)

    week_meetings = sorted(
        [m for m in meetings
         if now <= datetime.fromisoformat(m["datetime"]).astimezone(ICT) <= week_end],
        key=lambda m: m["datetime"],
    )

    text = format_meeting_list(week_meetings, "Lịch 7 ngày tới")
    await update.message.reply_text(text, parse_mode="HTML")


async def cmd_tatca(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Xem tất cả lịch sắp tới"""
    user_id = str(update.effective_user.id)
    meetings = get_user_meetings(user_id)
    now = datetime.now(ICT)

    upcoming = sorted(
        [m for m in meetings if datetime.fromisoformat(m["datetime"]).astimezone(ICT) >= now],
        key=lambda m: m["datetime"],
    )

    text = format_meeting_list(upcoming, "Tất cả lịch sắp tới")
    await update.message.reply_text(text, parse_mode="HTML")


async def cmd_xoa(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Hiển thị danh sách lịch với nút xóa"""
    user_id = str(update.effective_user.id)
    meetings = get_user_meetings(user_id)
    now = datetime.now(ICT)

    upcoming = sorted(
        [m for m in meetings if datetime.fromisoformat(m["datetime"]).astimezone(ICT) >= now],
        key=lambda m: m["datetime"],
    )

    if not upcoming:
        await update.message.reply_text("📭 Không có lịch họp nào sắp tới.")
        return

    keyboard = []
    for m in upcoming:
        t = datetime.fromisoformat(m["datetime"]).astimezone(ICT)
        label = f"🗑️ {m['title']} — {t.strftime('%H:%M %d/%m')}"
        keyboard.append([InlineKeyboardButton(label, callback_data=f"del_{m['id']}")])

    keyboard.append([InlineKeyboardButton("❌ Đóng", callback_data="close")])

    await update.message.reply_text(
        "🗑️ <b>Chọn lịch họp muốn xóa:</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "close":
        await query.message.delete()
        return

    user_id = str(query.from_user.id)
    meetings = get_user_meetings(user_id)
    now = datetime.now(ICT)

    if query.data == "menu_back":
        text = (
            f"👋 Xin chào <b>{query.from_user.first_name}</b>!\n\n"
            "Tôi là bot nhắc lịch họp tự động thông minh của bạn. "
            "Tôi sẽ tự động nhắc bạn trước cuộc họp <b>30 phút</b>, <b>10 phút</b> và <b>đúng giờ họp</b>.\n\n"
            "Bạn có thể sử dụng các nút dưới đây để thao tác nhanh hoặc gõ tin nhắn tự do để thêm lịch họp!"
        )
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=get_main_menu_keyboard())
        return

    if query.data == "menu_help_add":
        help_text = (
            "📝 <b>Cách thêm lịch nhanh không cần lệnh:</b>\n\n"
            "Bạn chỉ cần gửi tin nhắn bình thường theo cấu trúc:\n"
            "<code>Tên cuộc họp | Thời gian | Ghi chú (tùy chọn)</code>\n\n"
            "<b>Ví dụ thời gian hỗ trợ:</b>\n"
            "• <code>25/12/2025 14:00</code>\n"
            "• <code>ngày mai lúc 14h30</code>\n"
            "• <code>thứ 2 9:00</code>\n"
            "• <code>14:00</code> (mặc định hôm nay/ngày mai)\n\n"
            "<b>Ví dụ gửi tin nhắn:</b>\n"
            "<code>Họp review code | ngày mai lúc 14h30 | Link Zoom: ...</code>\n\n"
            "💡 <i>Bot sẽ tự động nhận diện và hiện nút xác nhận để bạn thêm nhanh!</i>"
        )
        keyboard = [
            [
                InlineKeyboardButton("⬅️ Quay lại", callback_data="menu_back"),
                InlineKeyboardButton("❌ Đóng", callback_data="close")
            ]
        ]
        await query.edit_message_text(help_text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
        return

    if query.data == "menu_today":
        today = now.date()
        day_meetings = sorted(
            [m for m in meetings if datetime.fromisoformat(m["datetime"]).astimezone(ICT).date() == today],
            key=lambda m: m["datetime"],
        )
        text = format_meeting_list(day_meetings, f"Lịch hôm nay ({now.strftime('%d/%m/%Y')})")
        keyboard = [[InlineKeyboardButton("⬅️ Quay lại", callback_data="menu_back"), InlineKeyboardButton("❌ Đóng", callback_data="close")]]
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
        return

    if query.data == "menu_week":
        week_end = now + timedelta(days=7)
        week_meetings = sorted(
            [m for m in meetings if now <= datetime.fromisoformat(m["datetime"]).astimezone(ICT) <= week_end],
            key=lambda m: m["datetime"],
        )
        text = format_meeting_list(week_meetings, "Lịch 7 ngày tới")
        keyboard = [[InlineKeyboardButton("⬅️ Quay lại", callback_data="menu_back"), InlineKeyboardButton("❌ Đóng", callback_data="close")]]
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
        return

    if query.data == "menu_all":
        upcoming = sorted(
            [m for m in meetings if datetime.fromisoformat(m["datetime"]).astimezone(ICT) >= now],
            key=lambda m: m["datetime"],
        )
        text = format_meeting_list(upcoming, "Tất cả lịch sắp tới")
        keyboard = [[InlineKeyboardButton("⬅️ Quay lại", callback_data="menu_back"), InlineKeyboardButton("❌ Đóng", callback_data="close")]]
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
        return

    if query.data == "menu_delete":
        upcoming = sorted(
            [m for m in meetings if datetime.fromisoformat(m["datetime"]).astimezone(ICT) >= now],
            key=lambda m: m["datetime"],
        )
        if not upcoming:
            text = "📭 Không có lịch họp nào sắp tới."
            keyboard = [[InlineKeyboardButton("⬅️ Quay lại", callback_data="menu_back")]]
            await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
            return

        keyboard = []
        for m in upcoming:
            t = datetime.fromisoformat(m["datetime"]).astimezone(ICT)
            label = f"🗑️ {m['title']} — {t.strftime('%H:%M %d/%m')}"
            keyboard.append([InlineKeyboardButton(label, callback_data=f"del_{m['id']}")])
        keyboard.append([InlineKeyboardButton("⬅️ Quay lại", callback_data="menu_back"), InlineKeyboardButton("❌ Đóng", callback_data="close")])

        await query.edit_message_text(
            "🗑️ <b>Chọn lịch họp muốn xóa:</b>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return

    if query.data.startswith("del_"):
        meeting_id = query.data[4:]
        meeting = next((m for m in meetings if m["id"] == meeting_id), None)
        if not meeting:
            await query.edit_message_text("❌ Không tìm thấy lịch này.")
            return

        meetings = [m for m in meetings if m["id"] != meeting_id]
        save_user_meetings(user_id, meetings)
        cancel_meeting_reminders(context.application, meeting_id)

        keyboard = [[InlineKeyboardButton("⬅️ Quay lại danh sách", callback_data="menu_delete"), InlineKeyboardButton("❌ Đóng", callback_data="close")]]
        await query.edit_message_text(
            f"✅ Đã xóa: <b>{meeting['title']}</b>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    if query.data.startswith("confirm_add_"):
        temp_id = query.data[12:]
        pending = context.user_data.get("pending_meetings", {}).get(temp_id)
        if not pending:
            await query.edit_message_text("❌ Yêu cầu đã hết hạn hoặc không hợp lệ. Vui lòng thử lại.")
            return

        meet_time = datetime.fromisoformat(pending["datetime"])
        meeting = {
            "id": gen_id(),
            "title": pending["title"],
            "datetime": pending["datetime"],
            "note": pending["note"],
            "created_at": datetime.now(ICT).isoformat(),
        }

        meetings = get_user_meetings(user_id)
        meetings.append(meeting)
        save_user_meetings(user_id, meetings)

        # Schedule reminders
        schedule_meeting_reminders(context.application, int(user_id), meeting)

        # Clear from pending
        del context.user_data["pending_meetings"][temp_id]

        msg = (
            f"✅ <b>Đã thêm lịch họp!</b>\n\n"
            f"📋 <b>{meeting['title']}</b>\n"
            f"🕐 {meet_time.strftime('%H:%M - %d/%m/%Y')}\n"
        )
        if meeting.get("note"):
            msg += f"📝 {meeting['note']}\n"
        msg += "\n⏰ Tôi sẽ nhắc bạn <b>30 phút</b>, <b>10 phút</b> trước và đúng giờ họp!"

        keyboard = [[InlineKeyboardButton("📅 Lịch hôm nay", callback_data="menu_today"), InlineKeyboardButton("❌ Đóng", callback_data="close")]]
        await query.edit_message_text(msg, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
        return

    if query.data == "cancel_add":
        await query.edit_message_text("❌ Đã hủy yêu cầu thêm lịch.")
        return


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await cmd_start(update, context)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Xử lý tin nhắn tự do và tự động phân tích lịch họp"""
    text = update.message.text.strip()
    if "|" in text:
        parts = [p.strip() for p in text.split("|")]
        if len(parts) >= 2:
            title = parts[0]
            time_str = parts[1]
            note = parts[2] if len(parts) >= 3 else ""

            meet_time = parse_datetime(time_str)
            if not meet_time:
                await update.message.reply_text(
                    f"❌ Không hiểu thời gian: <code>{time_str}</code>\n\n"
                    "Hãy thử: <code>ngày mai lúc 14h30</code> hoặc <code>25/12/2025 10:00</code>",
                    parse_mode="HTML",
                )
                return

            if meet_time < datetime.now(ICT):
                await update.message.reply_text(
                    "❌ Thời gian này đã qua rồi! Vui lòng nhập thời gian trong tương lai.",
                    parse_mode="HTML",
                )
                return

            if "pending_meetings" not in context.user_data:
                context.user_data["pending_meetings"] = {}

            temp_id = gen_id()
            context.user_data["pending_meetings"][temp_id] = {
                "title": title,
                "datetime": meet_time.isoformat(),
                "note": note
            }

            preview_msg = (
                f"🔍 <b>Phát hiện yêu cầu thêm lịch họp:</b>\n\n"
                f"📋 <b>Tên:</b> {title}\n"
                f"🕐 <b>Thời gian:</b> {meet_time.strftime('%H:%M - %d/%m/%Y')}\n"
            )
            if note:
                preview_msg += f"📝 <b>Ghi chú:</b> {note}\n"
            preview_msg += "\nBạn có đồng ý thêm lịch họp này không?"

            keyboard = [
                [
                    InlineKeyboardButton("✅ Đồng ý thêm", callback_data=f"confirm_add_{temp_id}"),
                    InlineKeyboardButton("❌ Hủy bỏ", callback_data="cancel_add")
                ]
            ]
            await update.message.reply_text(preview_msg, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))
            return

    # Nếu tin nhắn thường không khớp cú pháp thêm lịch, hiển thị hướng dẫn & menu chính
    instructions = (
        "🤖 Tôi không nhận diện được lịch họp từ tin nhắn trên.\n\n"
        "💡 <b>Để thêm lịch họp nhanh:</b>\n"
        "Hãy gửi tin nhắn theo cú pháp:\n"
        "<code>Tên cuộc họp | Thời gian | Ghi chú (tùy chọn)</code>\n"
        "<i>Ví dụ: Họp team | ngày mai lúc 14:00 | Zoom</i>\n\n"
        "Hoặc sử dụng các tính năng dưới đây để quản lý lịch:"
    )
    await update.message.reply_text(instructions, parse_mode="HTML", reply_markup=get_main_menu_keyboard())


# ─── Cleanup job: xóa meeting đã qua mỗi ngày ────────────────────────────────

async def cleanup_old_meetings(context: ContextTypes.DEFAULT_TYPE):
    data = load_meetings()
    now = datetime.now(ICT)
    changed = False

    for user_id, meetings in data.items():
        original_count = len(meetings)
        # Giữ lại các cuộc họp trong 24h qua (để xem lại)
        data[user_id] = [
            m for m in meetings
            if datetime.fromisoformat(m["datetime"]).astimezone(ICT) >= now - timedelta(hours=24)
        ]
        if len(data[user_id]) != original_count:
            changed = True

    if changed:
        save_meetings(data)
        logger.info("Cleaned up old meetings")


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    if BOT_TOKEN == "YOUR_BOT_TOKEN_HERE" or not BOT_TOKEN:
        print("❌ Bạn chưa set BOT_TOKEN trong file .env hoặc biến môi trường!")
        print("   Vui lòng điền BOT_TOKEN vào file .env rồi chạy lại bot.")
        return

    app = Application.builder().token(BOT_TOKEN).build()

    # Commands
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("them", cmd_them))
    app.add_handler(CommandHandler("lich", cmd_lich))
    app.add_handler(CommandHandler(["lichTuan", "lichtuan", "tuan"], cmd_lich_tuan))
    app.add_handler(CommandHandler(["tatca", "all"], cmd_tatca))
    app.add_handler(CommandHandler("xoa", cmd_xoa))
    app.add_handler(CallbackQueryHandler(callback_handler))
    
    # Handle normal messages for auto-parsing
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    # Scheduled jobs
    jq = app.job_queue

    # Daily digest lúc 7:00 sáng ICT
    jq.run_daily(daily_digest, time=time(7, 0, 0, tzinfo=ICT))

    # Cleanup hàng ngày lúc 1:00 sáng ICT
    jq.run_daily(cleanup_old_meetings, time=time(1, 0, 0, tzinfo=ICT))

    # Restore reminders khi khởi động lại
    async def restore_jobs(app: Application):
        data = load_meetings()
        now = datetime.now(ICT)
        count = 0
        for user_id_str, meetings in data.items():
            for meeting in meetings:
                if datetime.fromisoformat(meeting["datetime"]).astimezone(ICT) > now:
                    schedule_meeting_reminders(app, int(user_id_str), meeting)
                    count += 1
        logger.info(f"Restored {count} upcoming meeting reminders")

    app.post_init = restore_jobs

    print("🤖 Bot đang chạy... (Ctrl+C để dừng)")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
