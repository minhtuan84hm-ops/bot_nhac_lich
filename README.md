# 🤖 Bot Nhắc Lịch Họp Telegram

Bot Telegram tự động nhắc nhở lịch họp với nhiều tính năng tiện lợi.

---

## ⚡ Cài đặt nhanh (5 phút)

### Bước 1 — Tạo bot Telegram

1. Mở Telegram, tìm **@BotFather**
2. Gửi lệnh: `/newbot`
3. Đặt tên và username cho bot
4. Copy **Token** (dạng `123456:ABC-DEF...`)

---

### Bước 2 — Cài đặt môi trường

```bash
# Clone hoặc copy thư mục bot về máy
cd bot_nhac_lich

# Tạo virtual environment
python3 -m venv venv
source venv/bin/activate        # Linux/Mac
# hoặc: venv\Scripts\activate   # Windows

# Cài thư viện
pip install -r requirements.txt
```

---

### Bước 3 — Chạy bot

```bash
export BOT_TOKEN="123456:ABC-DEF-TOKEN-CUA-BAN"
python bot.py
```

Bot sẽ hiện: `🤖 Bot đang chạy...`

---

## 📱 Cách dùng

### Thêm lịch họp
```
/them Tên cuộc họp | Thời gian | Ghi chú (tùy chọn)
```

**Ví dụ:**
```
/them Họp team Q4 | 25/12/2025 14:00 | Zoom: https://zoom.us/...
/them Daily standup | ngày mai 09:30
/them Review code | 15:00
/them Họp khách hàng | 28/12 10:00 | Tầng 3, phòng họp A
```

### Xem lịch
| Lệnh | Mô tả |
|------|-------|
| `/lich` | Lịch họp hôm nay |
| `/lichtuan` | Lịch 7 ngày tới |
| `/tatca` | Tất cả lịch sắp tới |
| `/xoa` | Xóa lịch họp |

### Định dạng thời gian hỗ trợ
| Input | Ý nghĩa |
|-------|---------|
| `25/12/2025 14:00` | Ngày cụ thể |
| `25/12 14:00` | Ngày/tháng năm nay |
| `ngày mai 09:30` | Ngày mai |
| `15:00` | Hôm nay lúc 15:00 |

---

## ⏰ Nhắc nhở tự động

Bot sẽ tự động gửi nhắc:
- ⏰ **30 phút** trước khi họp
- ⏰ **10 phút** trước khi họp  
- 🔔 **Đúng giờ** họp

Và gửi **tóm tắt lịch hàng ngày** lúc **7:00 sáng** ☀️

---

## 🖥️ Chạy 24/7 trên server

### Với systemd (Linux VPS)

Tạo file `/etc/systemd/system/meeting-bot.service`:

```ini
[Unit]
Description=Telegram Meeting Reminder Bot
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/meeting_bot
Environment=BOT_TOKEN=your_token_here
ExecStart=/home/ubuntu/meeting_bot/venv/bin/python bot.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable meeting-bot
sudo systemctl start meeting-bot
sudo systemctl status meeting-bot
```

### Với screen (đơn giản hơn)

```bash
screen -S meeting-bot
export BOT_TOKEN="your_token"
python bot.py
# Ctrl+A, D để detach
```

---

## 📁 Dữ liệu

Lịch họp lưu trong file `meetings.json` tự động tạo khi chạy.
Backup định kỳ nếu dùng trên server.
