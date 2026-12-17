import os
import csv
import shutil
import sqlite3
import time
import traceback
from datetime import datetime
import qrcode
from PIL import Image as PILImage, ImageDraw, ImageFont, ImageOps

from kivy.app import App
from kivy.core.text import LabelBase
from kivy.config import Config

Config.set("graphics", "width", "1180")
Config.set("graphics", "height", "740")
Config.set("graphics", "minimum_width", "960")
Config.set("graphics", "minimum_height", "640")

for fpath in ("tahoma.ttf", r"C:\Windows\Fonts\tahoma.ttf", r"C:\Windows\Fonts\segoeui.ttf"):
    if os.path.exists(fpath):
        Config.set("kivy", "default_font", ["Tahoma", fpath, fpath, fpath, fpath])
        LabelBase.register(name="Roboto", fn_regular=fpath, fn_bold=fpath)
        break

from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle, Line
from kivy.graphics.texture import Texture
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.camera import Camera
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

try:
    from pyzbar.pyzbar import decode as zbar_decode
    HAS_ZBAR = True
except Exception:
    HAS_ZBAR = False

C_BG_MAIN = (0.925, 0.914, 0.847, 1)
C_BG_CARD = (0.961, 0.957, 0.918, 1)
C_BG_ELEV = (0.847, 0.824, 0.741, 1)
C_XP_BLUE = (0.000, 0.329, 0.890, 1)
C_XP_DARK_BLUE = (0.000, 0.200, 0.600, 1)
C_XP_GREEN = (0.235, 0.604, 0.243, 1)
C_XP_ORANGE = (0.898, 0.404, 0.090, 1)
C_DANGER = (0.776, 0.157, 0.157, 1)
C_WHITE = (1, 1, 1, 1)
C_BLACK = (0, 0, 0, 1)
C_YELLOW = (1, 1, 0, 1)

VAT_RATE = 0.07
POINTS_PER_BAHT = 25
POINTS_PER_DISCOUNT_BAHT = 10


def crc16_ccitt(data: bytes) -> str:
    crc = 0xFFFF
    for b in data:
        crc ^= (b << 8)
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def _format_tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def generate_promptpay_payload(target: str, amount: float) -> str:
    clean = "".join(ch for ch in target if ch.isdigit())
    if len(clean) == 10 and clean.startswith("0"):
        acc_tag, acc_val = "01", "0066" + clean[1:]
    elif len(clean) == 13:
        acc_tag, acc_val = "02", clean
    elif len(clean) == 15:
        acc_tag, acc_val = "03", clean
    else:
        acc_tag, acc_val = "01", "0066800000000"

    merchant_info = _format_tlv("00", "A000000677010111") + _format_tlv(acc_tag, acc_val)
    amt_str = f"{amount:.2f}"
    payload = (
        _format_tlv("00", "01")
        + _format_tlv("01", "12")
        + _format_tlv("29", merchant_info)
        + _format_tlv("53", "764")
        + _format_tlv("54", amt_str)
        + _format_tlv("58", "TH")
        + "6304"
    )
    return payload + crc16_ccitt(payload.encode("ascii"))


def _load_pil_font(size: int):
    for fpath in ("tahoma.ttf", r"C:\Windows\Fonts\tahoma.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if os.path.exists(fpath):
            try:
                return ImageFont.truetype(fpath, size)
            except Exception:
                pass
    return ImageFont.load_default()


def create_thai_qr_card_texture(payload: str, store_name: str, pp_id: str, amount: float) -> Texture:
    W, H = 560, 740
    navy = (17, 53, 102, 255)
    teal = (0, 168, 150, 255)
    pp_blue = (0, 61, 115, 255)
    card_bg = (248, 249, 250, 255)
    border_col = (210, 215, 222, 255)

    card = PILImage.new("RGBA", (W, H), card_bg)
    draw = ImageDraw.Draw(card)
    draw.rectangle([0, 0, W - 1, H - 1], outline=border_col, width=4)

    header_h = 115
    draw.rectangle([0, 0, W, header_h], fill=navy)

    ix, iy, isz = 125, 24, 66
    draw.rounded_rectangle([ix, iy, ix + isz, iy + isz], radius=10, outline="white", width=5)
    draw.rectangle([ix + 14, iy + 14, ix + 30, iy + 30], fill="white")
    draw.rectangle([ix + 36, iy + 14, ix + 52, iy + 30], fill="white")
    draw.rectangle([ix + 14, iy + 36, ix + 30, iy + 52], fill="white")
    draw.polygon([(ix + 38, iy + 38), (ix + isz + 10, iy + isz + 6), (ix + 38, iy + isz + 6)], fill=teal)

    f_head1 = _load_pil_font(27)
    f_head2 = _load_pil_font(25)
    draw.text((212, 24), "THAI QR", fill="white", font=f_head1)
    draw.text((212, 58), "PAYMENT", fill="white", font=f_head2)

    box_w, box_h = 220, 56
    bx1 = (W - box_w) // 2
    by1 = header_h + 22
    draw.rectangle([bx1, by1, bx1 + box_w, by1 + box_h], fill="white", outline=pp_blue, width=2)
    f_thai_sub = _load_pil_font(14)
    f_pp_bold = _load_pil_font(24)
    draw.text((bx1 + 115, by1 + 4), "พร้อมเพย์", fill=pp_blue, font=f_thai_sub)
    draw.text((bx1 + 18, by1 + 21), "Prompt", fill=pp_blue, font=f_pp_bold)
    draw.rectangle([bx1 + 112, by1 + 22, bx1 + 198, by1 + 50], fill=pp_blue)
    draw.text((bx1 + 120, by1 + 21), "Pay", fill="white", font=f_pp_bold)

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    qr_size = 330
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGBA")
    qr_img = qr_img.resize((qr_size, qr_size), PILImage.NEAREST)

    qdraw = ImageDraw.Draw(qr_img)
    cx, cy = qr_size // 2, qr_size // 2
    badge = 46
    qdraw.rounded_rectangle([cx - badge // 2, cy - badge // 2, cx + badge // 2, cy + badge // 2], radius=8, fill="white", outline=navy, width=3)
    qdraw.rectangle([cx - 12, cy - 12, cx - 2, cy - 2], fill=navy)
    qdraw.rectangle([cx + 2, cy - 12, cx + 12, cy - 2], fill=navy)
    qdraw.rectangle([cx - 12, cy + 2, cx - 2, cy + 12], fill=navy)
    qdraw.polygon([(cx + 2, cy + 2), (cx + 22, cy + 20), (cx + 2, cy + 20)], fill=teal)

    qx = (W - qr_size) // 2
    qy = by1 + box_h + 18
    card.paste(qr_img, (qx, qy))

    f_store = _load_pil_font(28)
    f_acc = _load_pil_font(20)
    f_amt = _load_pil_font(26)

    disp_store = (store_name or "ร้านค้าพร้อมเพย์").strip()[:28]
    st_bbox = draw.textbbox((0, 0), disp_store, font=f_store)
    st_w = st_bbox[2] - st_bbox[0]
    draw.text(((W - st_w) // 2, qy + qr_size + 14), disp_store, fill=(20, 20, 20, 255), font=f_store)

    masked_pp = pp_id if len(pp_id) != 10 else f"{pp_id[:3]}-{pp_id[3:6]}-{pp_id[6:]}"
    acc_txt = f"พร้อมเพย์: {masked_pp}"
    ac_bbox = draw.textbbox((0, 0), acc_txt, font=f_acc)
    ac_w = ac_bbox[2] - ac_bbox[0]
    draw.text(((W - ac_w) // 2, qy + qr_size + 56), acc_txt, fill=(75, 85, 99, 255), font=f_acc)

    amt_txt = f"ยอดชำระ {amount:,.2f} บาท"
    am_bbox = draw.textbbox((0, 0), amt_txt, font=f_amt)
    am_w = am_bbox[2] - am_bbox[0]
    draw.text(((W - am_w) // 2, qy + qr_size + 90), amt_txt, fill=navy, font=f_amt)

    card = card.transpose(PILImage.FLIP_TOP_BOTTOM)
    tex = Texture.create(size=(W, H), colorfmt="rgba")
    tex.blit_buffer(card.tobytes(), colorfmt="rgba", bufferfmt="ubyte")
    return tex


def render_receipt_image(lines: list, out_path: str) -> str:
    font = _load_pil_font(20)
    line_h = 30
    W = 540
    H = max(320, 60 + len(lines) * line_h)
    img = PILImage.new("RGB", (W, H), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([8, 8, W - 9, H - 9], outline=(180, 180, 180), width=2)
    y = 26
    for ln in lines:
        draw.text((24, y), ln, fill=(15, 15, 15), font=font)
        y += line_h
    img.save(out_path, "PNG")
    return out_path


class WinPOSDatabase:
    def __init__(self, data_dir: str):
        os.makedirs(data_dir, exist_ok=True)
        self.db_path = os.path.join(data_dir, "smartpos_win.db")
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.create_tables()

    def _ensure_column(self, table: str, col_def: str):
        col_name = col_def.split()[0]
        cur = self.conn.cursor()
        cur.execute(f"PRAGMA table_info({table})")
        existing = [r[1] for r in cur.fetchall()]
        if col_name not in existing:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")
            self.conn.commit()

    def create_tables(self):
        cur = self.conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS products (
                sku TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                detail TEXT DEFAULT '',
                price REAL NOT NULL,
                cost REAL DEFAULT 0,
                stock INTEGER DEFAULT 0
            )
        """)
        self._ensure_column("products", "cost REAL DEFAULT 0")
        self._ensure_column("products", "stock INTEGER DEFAULT 0")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS members (
                phone TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                points INTEGER DEFAULT 0
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS sales_history (
                sale_id INTEGER PRIMARY KEY AUTOINCREMENT,
                receipt_no TEXT NOT NULL,
                created_at TEXT NOT NULL,
                member_phone TEXT DEFAULT '',
                total_items INTEGER NOT NULL,
                discount_amount REAL DEFAULT 0,
                grand_total REAL NOT NULL,
                payment_method TEXT DEFAULT 'CASH',
                cash_received REAL NOT NULL,
                change_amount REAL NOT NULL,
                status TEXT DEFAULT 'COMPLETED',
                used_points INTEGER DEFAULT 0,
                earned_points INTEGER DEFAULT 0
            )
        """)
        self._ensure_column("sales_history", "status TEXT DEFAULT 'COMPLETED'")
        self._ensure_column("sales_history", "used_points INTEGER DEFAULT 0")
        self._ensure_column("sales_history", "earned_points INTEGER DEFAULT 0")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS sale_items (
                item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                receipt_no TEXT NOT NULL,
                sku TEXT NOT NULL,
                name TEXT NOT NULL,
                price REAL NOT NULL,
                cost REAL DEFAULT 0,
                qty INTEGER NOT NULL,
                line_total REAL NOT NULL
            )
        """)
        self._ensure_column("sale_items", "cost REAL DEFAULT 0")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('promptpay_id', '0812345678')")
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('store_name', 'SMART POS XP WINDOWS')")
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('admin_pin', '1234')")
        self.conn.commit()

    def get_setting(self, key, default=""):
        cur = self.conn.cursor()
        cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = cur.fetchone()
        return row[0] if row else default

    def set_setting(self, key, value):
        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
        """, (str(key), str(value)))
        self.conn.commit()

    def add_or_update_product(self, sku, name, detail, price, cost=0.0, stock=0):
        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO products (sku, name, detail, price, cost, stock) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(sku) DO UPDATE SET
                name=excluded.name,
                detail=excluded.detail,
                price=excluded.price,
                cost=excluded.cost,
                stock=excluded.stock
        """, (str(sku), str(name), str(detail), float(price), float(cost), int(stock)))
        self.conn.commit()

    def get_product(self, sku):
        cur = self.conn.cursor()
        cur.execute("SELECT sku, name, detail, price, COALESCE(cost, 0), COALESCE(stock, 0) FROM products WHERE sku = ?", (str(sku),))
        return cur.fetchone()

    def delete_product(self, sku):
        cur = self.conn.cursor()
        cur.execute("DELETE FROM products WHERE sku = ?", (str(sku),))
        self.conn.commit()

    def get_all_products(self, keyword=""):
        cur = self.conn.cursor()
        if keyword.strip():
            kw = f"%{keyword.strip()}%"
            cur.execute("""
                SELECT sku, name, detail, price, COALESCE(cost, 0), COALESCE(stock, 0)
                FROM products WHERE sku LIKE ? OR name LIKE ? ORDER BY name ASC
            """, (kw, kw))
        else:
            cur.execute("SELECT sku, name, detail, price, COALESCE(cost, 0), COALESCE(stock, 0) FROM products ORDER BY name ASC")
        return cur.fetchall()

    def get_or_create_member(self, phone, default_name="ลูกค้าสมาชิก"):
        cur = self.conn.cursor()
        cur.execute("SELECT phone, name, points FROM members WHERE phone = ?", (phone,))
        row = cur.fetchone()
        if row:
            return row
        cur.execute("INSERT INTO members (phone, name, points) VALUES (?, ?, 0)", (phone, default_name))
        self.conn.commit()
        return (phone, default_name, 0)

    def add_or_update_member(self, phone, name, points):
        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO members (phone, name, points) VALUES (?, ?, ?)
            ON CONFLICT(phone) DO UPDATE SET name=excluded.name, points=excluded.points
        """, (str(phone), str(name), int(points)))
        self.conn.commit()

    def update_member_points_delta(self, phone, delta):
        cur = self.conn.cursor()
        cur.execute("UPDATE members SET points = MAX(0, points + ?) WHERE phone = ?", (int(delta), phone))
        self.conn.commit()
        cur.execute("SELECT points FROM members WHERE phone = ?", (phone,))
        row = cur.fetchone()
        return row[0] if row else 0

    def get_all_members(self):
        cur = self.conn.cursor()
        cur.execute("SELECT phone, name, points FROM members ORDER BY points DESC, phone ASC")
        return cur.fetchall()

    def save_sale(self, receipt_no, mem_phone, total_items, disc, grand_total, method, cash, change, items_dict=None, used_pts=0, earned_pts=0):
        cur = self.conn.cursor()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute("""
            INSERT INTO sales_history
            (receipt_no, created_at, member_phone, total_items, discount_amount,
             grand_total, payment_method, cash_received, change_amount, status, used_points, earned_points)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'COMPLETED', ?, ?)
        """, (receipt_no, now_str, mem_phone, int(total_items), float(disc),
              float(grand_total), method, float(cash), float(change), int(used_pts), int(earned_pts)))
        if items_dict:
            for sku, it in items_dict.items():
                qty = int(it["qty"])
                price = float(it["price"])
                cost = float(it.get("cost", 0.0))
                cur.execute("""
                    INSERT INTO sale_items (receipt_no, sku, name, price, cost, qty, line_total)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (receipt_no, str(sku), str(it["name"]), price, cost, qty, price * qty))
                cur.execute("UPDATE products SET stock = MAX(0, COALESCE(stock, 0) - ?) WHERE sku = ?", (qty, str(sku)))
        self.conn.commit()

    def void_sale(self, receipt_no):
        cur = self.conn.cursor()
        cur.execute("""
            SELECT status, member_phone, COALESCE(used_points, 0), COALESCE(earned_points, 0)
            FROM sales_history WHERE receipt_no = ?
        """, (str(receipt_no),))
        row = cur.fetchone()
        if not row:
            return False, "ไม่พบเลขที่ใบเสร็จนี้"
        status, mem_phone, used_pts, earned_pts = row
        if status == "VOIDED":
            return False, "บิลนี้ถูกยกเลิกไปแล้ว"

        cur.execute("SELECT sku, qty FROM sale_items WHERE receipt_no = ?", (str(receipt_no),))
        for sku, qty in cur.fetchall():
            cur.execute("UPDATE products SET stock = COALESCE(stock, 0) + ? WHERE sku = ?", (int(qty), str(sku)))

        if mem_phone:
            delta_pts = int(used_pts) - int(earned_pts)
            cur.execute("UPDATE members SET points = MAX(0, points + ?) WHERE phone = ?", (delta_pts, mem_phone))

        cur.execute("UPDATE sales_history SET status = 'VOIDED' WHERE receipt_no = ?", (str(receipt_no),))
        self.conn.commit()
        return True, f"ยกเลิกบิล {receipt_no} และคืนสต็อก/แต้มเรียบร้อย"

    def _period_where(self, period: str):
        now = datetime.now()
        if period == "today":
            return "WHERE created_at LIKE ?", [now.strftime("%Y-%m-%d") + "%"]
        elif period == "month":
            return "WHERE created_at LIKE ?", [now.strftime("%Y-%m") + "%"]
        return "", []

    def get_sales_by_period(self, period="all"):
        cur = self.conn.cursor()
        where_sql, params = self._period_where(period)
        cur.execute(f"""
            SELECT receipt_no, created_at, member_phone, total_items, discount_amount,
                   grand_total, payment_method, COALESCE(status, 'COMPLETED')
            FROM sales_history {where_sql} ORDER BY sale_id DESC
        """, params)
        return cur.fetchall()

    def get_period_profit_stats(self, period="all"):
        cur = self.conn.cursor()
        where_sql, params = self._period_where(period)
        base_filter = (where_sql + " AND COALESCE(s.status, 'COMPLETED') != 'VOIDED'") if where_sql else "WHERE COALESCE(s.status, 'COMPLETED') != 'VOIDED'"
        cur.execute(f"""
            SELECT COUNT(*), COALESCE(SUM(s.total_items), 0), COALESCE(SUM(s.grand_total), 0)
            FROM sales_history s {base_filter}
        """, params)
        b_cnt, t_qty, t_rev = cur.fetchone()

        cur.execute(f"""
            SELECT COALESCE(SUM(i.cost * i.qty), 0)
            FROM sale_items i
            JOIN sales_history s ON i.receipt_no = s.receipt_no
            {base_filter}
        """, params)
        t_cost = cur.fetchone()[0] or 0.0
        profit = float(t_rev) - float(t_cost)
        return int(b_cnt), int(t_qty), float(t_rev), float(t_cost), profit

    def get_sale_items(self, receipt_no):
        cur = self.conn.cursor()
        cur.execute("""
            SELECT sku, name, price, COALESCE(cost, 0), qty, line_total
            FROM sale_items WHERE receipt_no = ? ORDER BY item_id ASC
        """, (str(receipt_no),))
        return cur.fetchall()

    def get_product_sales_summary(self, period="all"):
        cur = self.conn.cursor()
        where_sql, params = self._period_where(period)
        base_filter = (where_sql + " AND COALESCE(s.status, 'COMPLETED') != 'VOIDED'") if where_sql else "WHERE COALESCE(s.status, 'COMPLETED') != 'VOIDED'"
        cur.execute(f"""
            SELECT i.sku, i.name, SUM(i.qty) AS total_qty, SUM(i.line_total) AS total_rev,
                   SUM((i.price - COALESCE(i.cost, 0)) * i.qty) AS total_profit
            FROM sale_items i
            JOIN sales_history s ON i.receipt_no = s.receipt_no
            {base_filter}
            GROUP BY i.sku, i.name
            ORDER BY total_qty DESC, total_rev DESC
        """, params)
        return cur.fetchall()

    def get_detailed_sales_rows(self, period="all"):
        cur = self.conn.cursor()
        where_sql, params = self._period_where(period)
        cur.execute(f"""
            SELECT s.receipt_no, s.created_at, COALESCE(s.status, 'COMPLETED'), s.member_phone, s.payment_method,
                   COALESCE(i.sku, '-'), COALESCE(i.name, '(บิลเก่าไม่มีรายละเอียดสินค้า)'),
                   COALESCE(i.price, 0), COALESCE(i.cost, 0), COALESCE(i.qty, s.total_items),
                   COALESCE(i.line_total, s.grand_total), s.discount_amount, s.grand_total
            FROM sales_history s
            LEFT JOIN sale_items i ON s.receipt_no = i.receipt_no
            {where_sql}
            ORDER BY s.sale_id DESC, i.item_id ASC
        """, params)
        return cur.fetchall()


def apply_bg(widget, rgba):
    with widget.canvas.before:
        Color(*rgba)
        rect = Rectangle(pos=widget.pos, size=widget.size)
    widget.bind(pos=lambda inst, val: setattr(rect, "pos", val),
                size=lambda inst, val: setattr(rect, "size", val))


def xp_button(text, bg=C_BG_ELEV, fg=C_BLACK, font_size=14, bold=True, **kwargs):
    return Button(
        text=text,
        background_normal="",
        background_color=bg,
        color=fg,
        font_size=dp(font_size),
        bold=bold,
        **kwargs
    )


def xp_input(hint="", multiline=False, font_size=15, **kwargs):
    return TextInput(
        hint_text=hint,
        multiline=multiline,
        font_size=dp(font_size),
        background_normal="",
        background_active="",
        background_color=C_WHITE,
        foreground_color=C_BLACK,
        padding=[dp(8), dp(8), dp(8), dp(8)],
        **kwargs
    )


class SmartPOSWinApp(App):
    def build(self):
        self.title = "Smart POS XP Desktop (Windows Edition)"
        Window.clearcolor = C_BG_MAIN
        self.db = WinPOSDatabase(os.path.dirname(os.path.abspath(__file__)))

        self.cart = {}
        self.held_bills = []
        self.active_member = None
        self.redeemed_points = 0
        self.last_scan_code = ""
        self.last_scan_time = 0.0
        self.receipt_counter = int(time.time()) % 100000
        self.cam_enabled = False
        self.scan_target_mode = "pos"
        self.scanner_popup = None
        self.report_view_mode = "bills"
        self.report_period = "today"

        root = BoxLayout(orientation="vertical")
        apply_bg(root, C_BG_MAIN)

        # Top Bar + Navigation
        header = BoxLayout(size_hint_y=None, height=dp(48), padding=[dp(12), dp(6)], spacing=dp(8))
        apply_bg(header, C_XP_BLUE)
        header.add_widget(Label(
            text="Smart POS XP 2001 (Windows Desktop)",
            font_size=dp(17), bold=True, color=C_WHITE, halign="left", valign="middle"
        ))

        self.nav_buttons = {}
        nav_items = [
            ("F1: คิดเงิน (POS)", "pos", C_XP_GREEN),
            ("F2: คลังสินค้า & สต็อก", "stock", C_XP_DARK_BLUE),
            ("F3: สมาชิก", "members", C_XP_DARK_BLUE),
            ("F4: รายงาน & กำไร", "report", C_XP_DARK_BLUE),
        ]
        for label, scr_name, col in nav_items:
            b = xp_button(label, bg=col, fg=C_WHITE, font_size=13, size_hint_x=None, width=dp(155))
            b.bind(on_release=lambda inst, s=scr_name: self.switch_screen(s))
            header.add_widget(b)
            self.nav_buttons[scr_name] = b

        self.hold_hdr_btn = xp_button("พักบิล (0)", bg=C_XP_ORANGE, fg=C_WHITE, font_size=13, size_hint_x=None, width=dp(105))
        self.hold_hdr_btn.bind(on_release=self.open_hold_bills_popup)
        header.add_widget(self.hold_hdr_btn)
        root.add_widget(header)

        self.camera_widget = None

        self.sm = ScreenManager()
        self.sm.add_widget(self._build_pos_screen())
        self.sm.add_widget(self._build_stock_screen())
        self.sm.add_widget(self._build_member_screen())
        self.sm.add_widget(self._build_report_screen())
        root.add_widget(self.sm)

        Window.bind(on_key_down=self._on_keyboard_shortcut)
        Clock.schedule_interval(self._scan_webcam_frame, 0.25)

        self.refresh_cart_ui()
        self.refresh_stock_list()
        self.refresh_member_list()
        self.refresh_sales_list()
        Clock.schedule_once(lambda dt: setattr(self.pos_sku_in, "focus", True), 0.2)
        return root

    def _on_keyboard_shortcut(self, window, key, scancode, codepoint, modifier):
        # F1=282, F2=283, F3=284, F4=285
        if key == 282:
            self.switch_screen("pos")
        elif key == 283:
            self.switch_screen("stock")
        elif key == 284:
            self.switch_screen("members")
        elif key == 285:
            self.switch_screen("report")

    def _get_downloads_dir(self):
        dl = os.path.join(os.path.expanduser("~"), "Downloads")
        return dl if os.path.isdir(dl) else os.path.dirname(os.path.abspath(__file__))

    def _verify_admin_pin(self, action_title: str, on_success):
        saved_pin = self.db.get_setting("admin_pin", "1234")
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        apply_bg(box, C_BG_MAIN)
        lbl = Label(text=f"กรอกรหัส PIN เจ้าของร้านเพื่อ:\n{action_title}", font_size=dp(14), color=C_BLACK, size_hint_y=None, height=dp(48))
        pin_in = xp_input(hint="รหัส PIN (ค่าเริ่มต้น 1234)", password=True, font_size=18, size_hint_y=None, height=dp(44))
        box.add_widget(lbl)
        box.add_widget(pin_in)

        pop = Popup(title="ยืนยันสิทธิ์เจ้าของร้าน (Admin PIN)", content=box, size_hint=(0.42, 0.38), auto_dismiss=False)

        def check_pin(*_):
            if pin_in.text.strip() == saved_pin:
                pop.dismiss()
                on_success()
            else:
                lbl.text = "รหัส PIN ไม่ถูกต้อง! กรุณาลองใหม่"
                lbl.color = C_DANGER
                pin_in.text = ""

        pin_in.bind(on_text_validate=check_pin)
        row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        ok_b = xp_button("ยืนยัน", bg=C_XP_GREEN, fg=C_WHITE)
        ok_b.bind(on_release=check_pin)
        cancel_b = xp_button("ยกเลิก", bg=C_DANGER, fg=C_WHITE)
        cancel_b.bind(on_release=pop.dismiss)
        row.add_widget(ok_b)
        row.add_widget(cancel_b)
        box.add_widget(row)
        pop.open()
        Clock.schedule_once(lambda dt: setattr(pin_in, "focus", True), 0.1)

    def switch_screen(self, screen_name):
        self.sm.current = screen_name
        for name, btn in self.nav_buttons.items():
            btn.background_color = C_XP_GREEN if name == screen_name else C_XP_DARK_BLUE
        if screen_name == "pos":
            Clock.schedule_once(lambda dt: setattr(self.pos_sku_in, "focus", True), 0.1)
        elif screen_name == "stock":
            self.refresh_stock_list()
        elif screen_name == "members":
            self.refresh_member_list()
        elif screen_name == "report":
            self.refresh_sales_list()

    # --------------------------------------------------------------------------
    # Webcam Scanner Popup (สำหรับสแกนผ่านกล้องเว็บแคมบน Windows)
    # --------------------------------------------------------------------------
    def open_webcam_scanner(self, target="pos"):
        if not HAS_ZBAR:
            self.hero_sub_lbl.text = "ไม่พบ pyzbar บน Windows (ใช้เครื่องยิงบาร์โค้ด USB หรือปุ่ม 'เลือกสินค้า' ได้ทันที)"
            return
        self.scan_target_mode = target
        if self.scanner_popup is not None:
            return
        if self.camera_widget is None:
            try:
                self.camera_widget = Camera(resolution=(640, 480), fps=30, play=False)
            except Exception as e:
                self.hero_sub_lbl.text = f"ไม่สามารถเปิดกล้องเว็บแคมได้: {e}"
                return

        if self.camera_widget.parent:
            self.camera_widget.parent.remove_widget(self.camera_widget)

        box = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
        apply_bg(box, C_BG_MAIN)
        self.camera_widget.size_hint = (1, 1)
        box.add_widget(self.camera_widget)

        close_b = xp_button("ปิดกล้องเว็บแคม", bg=C_DANGER, fg=C_WHITE, size_hint_y=None, height=dp(42))
        box.add_widget(close_b)

        pop = Popup(title="สแกนบาร์โค้ดผ่านกล้องเว็บแคม", content=box, size_hint=(0.6, 0.75), auto_dismiss=False)
        self.scanner_popup = pop

        def close_cam(*_):
            self.cam_enabled = False
            try:
                self.camera_widget.play = False
            except Exception:
                pass
            if self.camera_widget.parent:
                self.camera_widget.parent.remove_widget(self.camera_widget)
            self.scanner_popup = None
            pop.dismiss()

        close_b.bind(on_release=close_cam)
        pop.open()
        self.cam_enabled = True
        try:
            self.camera_widget.play = True
        except Exception:
            close_cam()

    def _scan_webcam_frame(self, dt):
        if not self.cam_enabled or not HAS_ZBAR:
            return
        tex = getattr(self.camera_widget, "texture", None)
        if tex is None:
            return
        try:
            w, h = tex.size
            pil_img = PILImage.frombytes("RGBA", (w, h), tex.pixels).convert("L")
            decoded = zbar_decode(pil_img)
            if decoded:
                code = decoded[0].data.decode("utf-8", errors="ignore").strip()
                now_t = time.time()
                if code and (code != self.last_scan_code or (now_t - self.last_scan_time) > 2.0):
                    self.last_scan_code = code
                    self.last_scan_time = now_t
                    if self.scanner_popup:
                        self.cam_enabled = False
                        self.camera_widget.play = False
                        self.scanner_popup.dismiss()
                        self.scanner_popup = None
                    if self.scan_target_mode == "stock":
                        self.st_sku_in.text = code
                    else:
                        self.process_barcode(code)
        except Exception:
            pass

    # --------------------------------------------------------------------------
    # 1. POS Screen (Desktop 2-Column Layout)
    # --------------------------------------------------------------------------
    def _build_pos_screen(self):
        scr = Screen(name="pos")
        root = BoxLayout(orientation="horizontal", padding=dp(10), spacing=dp(10))

        # คอลัมน์ซ้าย: จอแสดงสินค้าล่าสุด + ช่องสแกน + ค้นหาด่วน + สมาชิก
        left_col = BoxLayout(orientation="vertical", size_hint_x=0.44, spacing=dp(8))

        hero_box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(4), size_hint_y=None, height=dp(135))
        apply_bg(hero_box, C_WHITE)
        self.hero_title_lbl = Label(
            text="พร้อมสแกนสินค้า...", font_size=dp(20), bold=True, color=C_XP_DARK_BLUE,
            halign="left", valign="middle"
        )
        self.hero_title_lbl.bind(size=self.hero_title_lbl.setter("text_size"))
        self.hero_sub_lbl = Label(
            text="ยิงเครื่องสแกนบาร์โค้ด USB หรือกด 'เลือกสินค้า' เพื่อค้นหา", font_size=dp(13), color=(0.3, 0.3, 0.3, 1),
            halign="left", valign="middle"
        )
        self.hero_sub_lbl.bind(size=self.hero_sub_lbl.setter("text_size"))
        self.hero_price_lbl = Label(
            text="0.00 บาท", font_size=dp(26), bold=True, color=C_XP_GREEN,
            halign="right", valign="middle"
        )
        self.hero_price_lbl.bind(size=self.hero_price_lbl.setter("text_size"))
        hero_box.add_widget(self.hero_title_lbl)
        hero_box.add_widget(self.hero_sub_lbl)
        hero_box.add_widget(self.hero_price_lbl)
        left_col.add_widget(hero_box)

        scan_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        self.pos_sku_in = xp_input(hint="สแกนบาร์โค้ด / พิมพ์รหัสแล้วกด Enter", font_size=15)
        self.pos_sku_in.bind(on_text_validate=self.on_manual_scan)
        add_btn = xp_button("เพิ่ม", bg=C_XP_BLUE, fg=C_WHITE, font_size=14, size_hint_x=None, width=dp(70))
        add_btn.bind(on_release=self.on_manual_scan)
        pick_btn = xp_button("เลือกสินค้า", bg=C_XP_DARK_BLUE, fg=C_WHITE, font_size=14, size_hint_x=None, width=dp(105))
        pick_btn.bind(on_release=self.open_quick_product_picker)
        cam_btn = xp_button("กล้อง", bg=C_XP_ORANGE, fg=C_WHITE, font_size=14, size_hint_x=None, width=dp(68))
        cam_btn.bind(on_release=lambda *_: self.open_webcam_scanner("pos"))
        scan_row.add_widget(self.pos_sku_in)
        scan_row.add_widget(add_btn)
        scan_row.add_widget(pick_btn)
        scan_row.add_widget(cam_btn)
        left_col.add_widget(scan_row)

        mem_box = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6), size_hint_y=None, height=dp(105))
        apply_bg(mem_box, C_BG_CARD)
        mem_row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(6))
        self.pos_mem_in = xp_input(hint="เบอร์สมาชิก 10 หลัก", font_size=14)
        self.pos_mem_in.bind(on_text_validate=self.lookup_member)
        mem_btn = xp_button("ค้นหาสมาชิก", bg=C_XP_BLUE, fg=C_WHITE, font_size=13, size_hint_x=None, width=dp(105))
        mem_btn.bind(on_release=self.lookup_member)
        redeem_btn = xp_button("ใช้แต้มลด", bg=C_XP_GREEN, fg=C_WHITE, font_size=13, size_hint_x=None, width=dp(95))
        redeem_btn.bind(on_release=self.redeem_all_points)
        mem_row.add_widget(self.pos_mem_in)
        mem_row.add_widget(mem_btn)
        mem_row.add_widget(redeem_btn)
        mem_box.add_widget(mem_row)

        self.pos_mem_status = Label(
            text="สมาชิก: ไม่ระบุ (ซื้อ 25 ฿ = 1 แต้ม | 10 แต้ม = ลด 1 ฿)",
            font_size=dp(13), color=C_XP_DARK_BLUE, halign="left"
        )
        self.pos_mem_status.bind(size=self.pos_mem_status.setter("text_size"))
        mem_box.add_widget(self.pos_mem_status)
        left_col.add_widget(mem_box)

        # รายการสินค้าขายด่วนด้านล่างฝั่งซ้าย (คลิกจิ้มได้ทันที)
        quick_lbl = Label(text="คลิกเลือกสินค้าด่วน (Top Items):", font_size=dp(13), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(24))
        left_col.add_widget(quick_lbl)
        q_scroll = ScrollView()
        apply_bg(q_scroll, C_WHITE)
        self.pos_quick_grid = GridLayout(cols=2, size_hint_y=None, spacing=dp(4), padding=dp(4))
        self.pos_quick_grid.bind(minimum_height=self.pos_quick_grid.setter("height"))
        q_scroll.add_widget(self.pos_quick_grid)
        left_col.add_widget(q_scroll)

        root.add_widget(left_col)

        # คอลัมน์ขวา: รายการในตะกร้า + ยอดรวม + ปุ่มชำระเงิน
        right_col = BoxLayout(orientation="vertical", size_hint_x=0.56, spacing=dp(8))

        scroll = ScrollView()
        apply_bg(scroll, C_WHITE)
        self.cart_list = GridLayout(cols=1, size_hint_y=None, spacing=dp(4), padding=dp(8))
        self.cart_list.bind(minimum_height=self.cart_list.setter("height"))
        scroll.add_widget(self.cart_list)
        right_col.add_widget(scroll)

        total_bar = BoxLayout(size_hint_y=None, height=dp(56), padding=[dp(14), dp(4)])
        apply_bg(total_bar, C_XP_DARK_BLUE)
        self.pos_summary_lbl = Label(
            text="0 ชิ้น | ส่วนลด 0.00 ฿", font_size=dp(15), color=C_WHITE, halign="left"
        )
        self.pos_total_lbl = Label(
            text="0.00 บาท", font_size=dp(28), bold=True, color=C_YELLOW, halign="right"
        )
        total_bar.add_widget(self.pos_summary_lbl)
        total_bar.add_widget(self.pos_total_lbl)
        right_col.add_widget(total_bar)

        act_row = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(8))
        cash_btn = xp_button("ชำระเงินสด (Cash)", bg=C_XP_GREEN, fg=C_WHITE, font_size=16)
        cash_btn.bind(on_release=lambda *_: self.open_checkout_popup("CASH"))
        qr_btn = xp_button("ชำระ QR พร้อมเพย์", bg=C_XP_ORANGE, fg=C_WHITE, font_size=16)
        qr_btn.bind(on_release=lambda *_: self.open_checkout_popup("QR"))
        hold_btn = xp_button("พักบิล", bg=C_XP_BLUE, fg=C_WHITE, font_size=14, size_hint_x=None, width=dp(90))
        hold_btn.bind(on_release=self.hold_current_bill)
        clr_btn = xp_button("ล้างบิล", bg=C_DANGER, fg=C_WHITE, font_size=14, size_hint_x=None, width=dp(90))
        clr_btn.bind(on_release=lambda *_: self.clear_cart())
        act_row.add_widget(cash_btn)
        act_row.add_widget(qr_btn)
        act_row.add_widget(hold_btn)
        act_row.add_widget(clr_btn)
        right_col.add_widget(act_row)

        root.add_widget(right_col)
        scr.add_widget(root)
        return scr

    def refresh_quick_grid(self):
        if not hasattr(self, "pos_quick_grid"):
            return
        self.pos_quick_grid.clear_widgets()
        for sku, name, detail, price, cost, stock in self.db.get_all_products()[:20]:
            b = xp_button(
                f"{name}\n{price:,.2f} ฿ (เหลือ {stock})",
                bg=C_BG_CARD if stock > 0 else (0.98, 0.85, 0.85, 1),
                fg=C_BLACK, font_size=12, size_hint_y=None, height=dp(48)
            )
            b.bind(on_release=lambda inst, s=sku: self.process_barcode(s))
            self.pos_quick_grid.add_widget(b)

    def open_quick_product_picker(self, *_):
        box = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        apply_bg(box, C_BG_MAIN)

        search_in = xp_input(hint="พิมพ์ชื่อสินค้า หรือรหัสบาร์โค้ดเพื่อค้นหา...", font_size=15, size_hint_y=None, height=dp(44))
        box.add_widget(search_in)

        scroll = ScrollView()
        apply_bg(scroll, C_WHITE)
        grid = GridLayout(cols=1, size_hint_y=None, spacing=dp(4), padding=dp(6))
        grid.bind(minimum_height=grid.setter("height"))
        scroll.add_widget(grid)
        box.add_widget(scroll)

        pop = Popup(title="ค้นหาและเลือกสินค้าลงตะกร้า (Quick Picker)", content=box, size_hint=(0.65, 0.82))

        def populate_list(kw=""):
            grid.clear_widgets()
            prods = self.db.get_all_products(kw)
            if not prods:
                grid.add_widget(Label(text="ไม่พบรายการสินค้าในคลัง", color=C_BLACK, size_hint_y=None, height=dp(40)))
                return
            for sku, name, detail, price, cost, stock in prods:
                st_txt = f"คงเหลือ {stock} ชิ้น" if stock > 0 else "หมดสต็อก!"
                btn = xp_button(
                    f"[{sku}] {name} — {price:,.2f} ฿ ({st_txt})",
                    bg=C_BG_CARD if stock > 0 else (0.98, 0.85, 0.85, 1),
                    fg=C_BLACK, font_size=14, size_hint_y=None, height=dp(44)
                )
                btn.bind(on_release=lambda inst, s=sku: (self.process_barcode(s), pop.dismiss()))
                grid.add_widget(btn)

        search_in.bind(text=lambda inst, val: populate_list(val))
        populate_list()

        close_b = xp_button("ปิดหน้าต่าง", bg=C_DANGER, fg=C_WHITE, size_hint_y=None, height=dp(42))
        close_b.bind(on_release=pop.dismiss)
        box.add_widget(close_b)
        pop.open()
        Clock.schedule_once(lambda dt: setattr(search_in, "focus", True), 0.1)

    def hold_current_bill(self, *_):
        if not self.cart:
            self.hero_sub_lbl.text = "ไม่มีสินค้าในตะกร้าสำหรับพักบิล"
            return
        snap = {
            "time": datetime.now().strftime("%H:%M:%S"),
            "cart": {k: dict(v) for k, v in self.cart.items()},
            "member": self.active_member,
            "redeemed": self.redeemed_points,
            "total": self.get_totals()[3],
        }
        self.held_bills.append(snap)
        self.hold_hdr_btn.text = f"พักบิล ({len(self.held_bills)})"
        self.clear_cart()
        self.hero_title_lbl.text = "พักบิลเรียบร้อย!"
        self.hero_sub_lbl.text = f"กดปุ่ม 'พักบิล ({len(self.held_bills)})' มุมขวาบนเพื่อเรียกคืน"

    def open_hold_bills_popup(self, *_):
        box = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        apply_bg(box, C_BG_MAIN)

        scroll = ScrollView()
        apply_bg(scroll, C_WHITE)
        grid = GridLayout(cols=1, size_hint_y=None, spacing=dp(6), padding=dp(6))
        grid.bind(minimum_height=grid.setter("height"))
        scroll.add_widget(grid)
        box.add_widget(scroll)

        pop = Popup(title=f"รายการบิลที่พักไว้ ({len(self.held_bills)} บิล)", content=box, size_hint=(0.6, 0.7))

        if not self.held_bills:
            grid.add_widget(Label(text="ไม่มีบิลที่พักไว้", color=C_BLACK, size_hint_y=None, height=dp(40)))
        else:
            for idx, hb in enumerate(self.held_bills):
                cnt = sum(i["qty"] for i in hb["cart"].values())
                restore_b = xp_button(
                    f"บิล #{idx+1} (เวลา {hb['time']}) — {cnt} ชิ้น | ยอด {hb['total']:,.2f} ฿",
                    bg=C_XP_GREEN, fg=C_WHITE, font_size=14, size_hint_y=None, height=dp(46)
                )

                def do_restore(inst, i=idx):
                    if self.cart:
                        self.hold_current_bill()
                    picked = self.held_bills.pop(i)
                    self.cart = picked["cart"]
                    self.active_member = picked["member"]
                    self.redeemed_points = picked["redeemed"]
                    self.hold_hdr_btn.text = f"พักบิล ({len(self.held_bills)})"
                    if self.active_member:
                        self.pos_mem_in.text = self.active_member[0]
                        self.pos_mem_status.text = f"สมาชิก: {self.active_member[1]} ({self.active_member[0]}) | แต้ม: {self.active_member[2]}"
                    self.hero_title_lbl.text = f"เรียกคืนบิล #{i+1} แล้ว"
                    self.refresh_cart_ui()
                    pop.dismiss()

                restore_b.bind(on_release=do_restore)
                grid.add_widget(restore_b)

        close_b = xp_button("ปิด", bg=C_DANGER, fg=C_WHITE, size_hint_y=None, height=dp(42))
        close_b.bind(on_release=pop.dismiss)
        box.add_widget(close_b)
        pop.open()

    def on_manual_scan(self, *_):
        code = self.pos_sku_in.text.strip()
        self.pos_sku_in.text = ""
        if code:
            self.process_barcode(code)
        Clock.schedule_once(lambda dt: setattr(self.pos_sku_in, "focus", True), 0.05)

    def process_barcode(self, code):
        prod = self.db.get_product(code)
        if not prod:
            self.hero_title_lbl.text = f"ไม่พบรหัส: {code}"
            self.hero_sub_lbl.text = "กด F2 หรือไปแท็บ 'คลังสินค้า & สต็อก' เพื่อเพิ่มสินค้านี้"
            self.hero_price_lbl.text = "0.00 บาท"
            return
        sku, name, detail, price, cost, stock = prod
        if sku in self.cart:
            self.cart[sku]["qty"] += 1
        else:
            self.cart[sku] = {
                "name": name,
                "detail": detail,
                "price": float(price),
                "cost": float(cost),
                "qty": 1,
            }
        qty = self.cart[sku]["qty"]
        warn_stock = f" | เหลือ {stock - qty} ชิ้น" if stock > 0 else " | สต็อกในคลัง 0!"
        self.hero_title_lbl.text = f"{name} (x{qty})"
        self.hero_sub_lbl.text = f"SKU: {sku} | @{price:,.2f} ฿{warn_stock}"
        self.hero_price_lbl.text = f"{price * qty:,.2f} บาท"
        self.refresh_cart_ui()

    def lookup_member(self, *_):
        phone = "".join(ch for ch in self.pos_mem_in.text.strip() if ch.isdigit())
        if len(phone) == 9:
            phone = "0" + phone
        if len(phone) != 10:
            self.pos_mem_status.text = "กรุณากรอกเบอร์โทร 10 หลักให้ถูกต้อง"
            return
        mem = self.db.get_or_create_member(phone)
        self.active_member = mem
        self.redeemed_points = 0
        self.pos_mem_status.text = f"สมาชิก: {mem[1]} ({mem[0]}) | แต้มสะสม: {mem[2]}"
        self.refresh_cart_ui()

    def redeem_all_points(self, *_):
        if not self.active_member:
            self.pos_mem_status.text = "กรุณาค้นหาสมาชิกก่อนใช้แต้มแลกส่วนลด"
            return
        subtotal = sum(i["price"] * i["qty"] for i in self.cart.values())
        max_pts_bill = int(subtotal * POINTS_PER_DISCOUNT_BAHT)
        usable = (min(self.active_member[2], max_pts_bill) // POINTS_PER_DISCOUNT_BAHT) * POINTS_PER_DISCOUNT_BAHT
        self.redeemed_points = usable
        disc = usable / POINTS_PER_DISCOUNT_BAHT
        self.pos_mem_status.text = f"{self.active_member[1]} | ใช้ {usable} แต้ม ลด {disc:,.0f} บาท"
        self.refresh_cart_ui()

    def get_totals(self):
        subtotal = sum(i["price"] * i["qty"] for i in self.cart.values())
        qty = sum(i["qty"] for i in self.cart.values())
        disc = min(subtotal, self.redeemed_points / POINTS_PER_DISCOUNT_BAHT)
        grand = max(0.0, subtotal - disc)
        return subtotal, qty, disc, grand

    def change_qty(self, sku, delta):
        if sku in self.cart:
            self.cart[sku]["qty"] += delta
            if self.cart[sku]["qty"] <= 0:
                del self.cart[sku]
            self.refresh_cart_ui()

    def refresh_cart_ui(self):
        self.cart_list.clear_widgets()
        subtotal, qty, disc, grand = self.get_totals()
        for idx, (sku, it) in enumerate(self.cart.items(), start=1):
            row = BoxLayout(size_hint_y=None, height=dp(44), padding=[dp(8), dp(2)], spacing=dp(6))
            apply_bg(row, C_BG_CARD if idx % 2 == 1 else C_BG_ELEV)
            row.add_widget(Label(
                text=f"{idx}. [{sku}] {it['name']} (@{it['price']:,.2f})",
                font_size=dp(14), color=C_BLACK, halign="left"
            ))
            minus_b = xp_button("-", bg=C_BG_MAIN, size_hint_x=None, width=dp(36))
            minus_b.bind(on_release=lambda inst, s=sku: self.change_qty(s, -1))
            plus_b = xp_button("+", bg=C_BG_MAIN, size_hint_x=None, width=dp(36))
            plus_b.bind(on_release=lambda inst, s=sku: self.change_qty(s, 1))
            row.add_widget(minus_b)
            row.add_widget(Label(text=str(it["qty"]), font_size=dp(14), bold=True, color=C_BLACK, size_hint_x=None, width=dp(32)))
            row.add_widget(plus_b)
            row.add_widget(Label(
                text=f"{it['price'] * it['qty']:,.2f} ฿", font_size=dp(14), bold=True,
                color=C_XP_DARK_BLUE, size_hint_x=None, width=dp(95)
            ))
            self.cart_list.add_widget(row)

        self.pos_summary_lbl.text = f"{qty} ชิ้น | ส่วนลด {disc:,.2f} ฿"
        self.pos_total_lbl.text = f"{grand:,.2f} บาท"

    def clear_cart(self):
        self.cart.clear()
        self.active_member = None
        self.redeemed_points = 0
        self.pos_mem_in.text = ""
        self.pos_mem_status.text = "สมาชิก: ไม่ระบุ (ซื้อ 25 ฿ = 1 แต้ม | 10 แต้ม = ลด 1 ฿)"
        self.hero_title_lbl.text = "พร้อมสแกนสินค้า..."
        self.hero_sub_lbl.text = "ยิงเครื่องสแกนบาร์โค้ด USB หรือกด 'เลือกสินค้า' เพื่อค้นหา"
        self.hero_price_lbl.text = "0.00 บาท"
        self.refresh_cart_ui()
        Clock.schedule_once(lambda dt: setattr(self.pos_sku_in, "focus", True), 0.05)

    def open_checkout_popup(self, mode="CASH"):
        try:
            subtotal, qty, disc, grand = self.get_totals()
            if qty <= 0 and grand <= 0:
                self.hero_sub_lbl.text = "กรุณาเพิ่มสินค้าลงตะกร้าก่อนชำระเงิน"
                return

            content = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
            apply_bg(content, C_BG_MAIN)

            if mode == "QR":
                pp_id = self.db.get_setting("promptpay_id", "0812345678")
                store_name = self.db.get_setting("store_name", "SMART POS XP WINDOWS")
                payload = generate_promptpay_payload(pp_id, grand)
                qr_card_tex = create_thai_qr_card_texture(payload, store_name, pp_id, grand)
                qr_img = Image(texture=qr_card_tex, size_hint=(1, 1), allow_stretch=True, keep_ratio=True)
                content.add_widget(qr_img)
                cash_in = None
            else:
                content.add_widget(Label(
                    text=f"ยอดสุทธิที่ต้องชำระ: {grand:,.2f} บาท", font_size=dp(22), bold=True,
                    color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(40)
                ))
                content.add_widget(Label(
                    text="รับเงินสดมา (เลือกปุ่มด่วนหรือพิมพ์จำนวนเงิน):", font_size=dp(14), color=C_BLACK,
                    size_hint_y=None, height=dp(26)
                ))
                cash_in = xp_input(hint=f"{grand:.2f}", font_size=20, size_hint_y=None, height=dp(46))
                content.add_widget(cash_in)

                quick_row = GridLayout(cols=4, size_hint_y=None, height=dp(42), spacing=dp(6))
                for label_txt, val_amt in [("พอดี", grand), ("100 ฿", 100), ("500 ฿", 500), ("1,000 ฿", 1000)]:
                    qb = xp_button(label_txt, bg=C_XP_BLUE, fg=C_WHITE, font_size=14)
                    qb.bind(on_release=lambda inst, v=val_amt: setattr(cash_in, "text", f"{v:.2f}"))
                    quick_row.add_widget(qb)
                content.add_widget(quick_row)

                change_lbl = Label(
                    text="เงินทอน: 0.00 บาท", font_size=dp(22), bold=True,
                    color=C_XP_GREEN, size_hint_y=None, height=dp(42)
                )
                content.add_widget(change_lbl)

                def on_cash_type(inst, val):
                    try:
                        c = float(val.strip() or grand)
                        diff = c - grand
                        if diff >= 0:
                            change_lbl.text = f"เงินทอน: {diff:,.2f} บาท"
                            change_lbl.color = C_XP_GREEN
                        else:
                            change_lbl.text = f"ยังขาดอีก: {abs(diff):,.2f} บาท"
                            change_lbl.color = C_DANGER
                    except ValueError:
                        change_lbl.text = "กรอกตัวเลขเท่านั้น"

                cash_in.bind(text=on_cash_type)

            pop = Popup(
                title="THAI QR PAYMENT (PromptPay)" if mode == "QR" else "ชำระเงินสด (Cash Checkout)",
                content=content,
                size_hint=(0.48 if mode == "QR" else 0.52, 0.88 if mode == "QR" else 0.65),
                auto_dismiss=False
            )

            def confirm_pay(*_):
                if mode == "QR":
                    cash_val = grand
                    pay_label = "PROMPTPAY-QR"
                else:
                    raw = cash_in.text.strip()
                    try:
                        cash_val = float(raw) if raw else grand
                    except ValueError:
                        return
                    if cash_val < grand - 0.001:
                        return
                    pay_label = "CASH"

                change_val = max(0.0, cash_val - grand)
                self.receipt_counter += 1
                rc_no = f"RC-{datetime.now().strftime('%y%m%d')}-{self.receipt_counter:05d}"

                mem_phone = self.active_member[0] if self.active_member else ""
                mem_name = self.active_member[1] if self.active_member else ""
                used_pts = self.redeemed_points
                earned_pts = int(grand // POINTS_PER_BAHT) if mem_phone else 0
                new_pts = 0
                if mem_phone:
                    new_pts = self.db.update_member_points_delta(mem_phone, earned_pts - used_pts)

                items_snap = {k: dict(v) for k, v in self.cart.items()}
                self.db.save_sale(
                    rc_no, mem_phone, qty, disc, grand, pay_label, cash_val, change_val,
                    items_snap, used_pts, earned_pts
                )
                pop.dismiss()
                self.clear_cart()
                self.refresh_stock_list()
                self.show_receipt_popup(rc_no, items_snap, subtotal, disc, grand, pay_label, cash_val, change_val, mem_phone, mem_name, used_pts, earned_pts, new_pts)

            if cash_in is not None:
                cash_in.bind(on_text_validate=confirm_pay)
                Clock.schedule_once(lambda dt: setattr(cash_in, "focus", True), 0.1)

            btn_row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
            ok_b = xp_button("ยืนยันรับเงินแล้ว (Enter)", bg=C_XP_GREEN, fg=C_WHITE, font_size=15)
            ok_b.bind(on_release=confirm_pay)
            cancel_b = xp_button("ยกเลิก", bg=C_DANGER, fg=C_WHITE, font_size=14, size_hint_x=0.35)
            cancel_b.bind(on_release=pop.dismiss)
            btn_row.add_widget(ok_b)
            btn_row.add_widget(cancel_b)
            content.add_widget(btn_row)
            pop.open()
        except Exception as e:
            self.hero_title_lbl.text = "Checkout Error"
            self.hero_sub_lbl.text = str(e)
            traceback.print_exc()

    def show_receipt_popup(self, rc_no, items_snap, subtotal, disc, grand, method, cash, change, mem_phone, mem_name, used_pts, earned_pts, new_pts):
        store = self.db.get_setting("store_name", "SMART POS XP WINDOWS")
        lines = [
            f"=== {store} ===",
            f"ใบเสร็จ: {rc_no}",
            f"วันที่: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}",
            "-" * 36,
        ]
        for sku, it in items_snap.items():
            lines.append(f"{it['qty']}x {it['name']} = {it['price']*it['qty']:,.2f} ฿")
        pre_vat = grand / (1 + VAT_RATE)
        lines.extend([
            "-" * 36,
            f"รวม: {subtotal:,.2f} | ส่วนลด: -{disc:,.2f}",
            f"ก่อน VAT: {pre_vat:,.2f} | VAT 7%: {grand - pre_vat:,.2f}",
            f"ยอดสุทธิ: {grand:,.2f} บาท ({method})",
            f"รับเงิน: {cash:,.2f} | ทอน: {change:,.2f} บาท",
        ])
        if mem_phone:
            lines.append(f"สมาชิก: {mem_name} (-{used_pts} / +{earned_pts} / คงเหลือ {new_pts} แต้ม)")

        box = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        apply_bg(box, C_BG_MAIN)
        status_lbl = Label(text="บันทึกยอดขายและตัดสต็อกเรียบร้อย", font_size=dp(13), color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(24))
        txt = TextInput(text="\n".join(lines), readonly=True, font_size=dp(14), background_color=C_WHITE, foreground_color=C_BLACK)
        box.add_widget(status_lbl)
        box.add_widget(txt)

        def save_slip_png(*_):
            dl_dir = self._get_downloads_dir()
            out_png = os.path.join(dl_dir, f"{rc_no}.png")
            render_receipt_image(lines, out_png)
            status_lbl.text = f"บันทึกรูปสลิปแล้ว: {out_png}"

        act_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        save_img_b = xp_button("บันทึกรูปสลิป (.PNG)", bg=C_XP_GREEN, fg=C_WHITE, font_size=14)
        save_img_b.bind(on_release=save_slip_png)
        close_b = xp_button("ปิด (OK)", bg=C_XP_BLUE, fg=C_WHITE, font_size=14, size_hint_x=0.45)

        pop = Popup(title="ใบเสร็จรับเงิน", content=box, size_hint=(0.48, 0.78))
        close_b.bind(on_release=pop.dismiss)
        act_row.add_widget(save_img_b)
        act_row.add_widget(close_b)
        box.add_widget(act_row)
        pop.open()

    # --------------------------------------------------------------------------
    # 2. Stock Screen (คลังสินค้า + ราคาทุน + จำนวนสต็อกคงเหลือ)
    # --------------------------------------------------------------------------
    def _build_stock_screen(self):
        scr = Screen(name="stock")
        root = BoxLayout(orientation="horizontal", padding=dp(10), spacing=dp(10))

        left_col = BoxLayout(orientation="vertical", size_hint_x=0.42, spacing=dp(8))
        left_col.add_widget(Label(text="เพิ่ม / แก้ไขข้อมูลสินค้าและสต็อก:", font_size=dp(15), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(28)))

        sku_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        self.st_sku_in = xp_input(hint="รหัสบาร์โค้ด (สแกนหรือพิมพ์)", font_size=14)
        st_scan_b = xp_button("กล้อง", bg=C_XP_ORANGE, fg=C_WHITE, font_size=13, size_hint_x=None, width=dp(75))
        st_scan_b.bind(on_release=lambda *_: self.open_webcam_scanner("stock"))
        sku_row.add_widget(self.st_sku_in)
        sku_row.add_widget(st_scan_b)

        self.st_name_in = xp_input(hint="ชื่อสินค้า เช่น น้ำดื่ม 600 มล.", font_size=14, size_hint_y=None, height=dp(42))
        self.st_price_in = xp_input(hint="ราคาขาย (บาท) เช่น 15.00", font_size=14, size_hint_y=None, height=dp(42))
        self.st_cost_in = xp_input(hint="ราคาทุน (บาท) เช่น 9.50", font_size=14, size_hint_y=None, height=dp(42))
        self.st_stock_in = xp_input(hint="จำนวนสต็อกคงเหลือ เช่น 50", font_size=14, size_hint_y=None, height=dp(42))

        left_col.add_widget(sku_row)
        left_col.add_widget(self.st_name_in)
        left_col.add_widget(self.st_price_in)
        left_col.add_widget(self.st_cost_in)
        left_col.add_widget(self.st_stock_in)

        btn_row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        save_b = xp_button("บันทึกสินค้า", bg=C_XP_GREEN, fg=C_WHITE, font_size=14)
        save_b.bind(on_release=self.save_stock_item)
        del_b = xp_button("ลบตามรหัส", bg=C_DANGER, fg=C_WHITE, font_size=14, size_hint_x=0.42)
        del_b.bind(on_release=self.delete_stock_item)
        btn_row.add_widget(save_b)
        btn_row.add_widget(del_b)
        left_col.add_widget(btn_row)
        left_col.add_widget(Label())
        root.add_widget(left_col)

        right_col = BoxLayout(orientation="vertical", size_hint_x=0.58, spacing=dp(6))
        self.st_status_lbl = Label(
            text="รายการสินค้าในคลังทั้งหมด (ราคาขาย / ราคาทุน / สต็อกคงเหลือ):",
            font_size=dp(14), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(28)
        )
        right_col.add_widget(self.st_status_lbl)

        self.stock_display = TextInput(readonly=True, font_size=dp(14), background_color=C_WHITE, foreground_color=C_BLACK)
        right_col.add_widget(self.stock_display)
        root.add_widget(right_col)

        scr.add_widget(root)
        return scr

    def save_stock_item(self, *_):
        sku = self.st_sku_in.text.strip()
        name = self.st_name_in.text.strip()
        try:
            price = float(self.st_price_in.text.strip())
            cost = float(self.st_cost_in.text.strip() or "0")
            stock = int(self.st_stock_in.text.strip() or "0")
        except ValueError:
            self.st_status_lbl.text = "กรุณากรอกราคาขาย/ทุน และจำนวนสต็อกเป็นตัวเลข"
            return
        if not sku or not name:
            self.st_status_lbl.text = "กรุณากรอกรหัสและชื่อสินค้า"
            return
        self.db.add_or_update_product(sku, name, "", price, cost, stock)
        self.st_status_lbl.text = f"บันทึก '{name}' (ขาย {price:,.2f} / ทุน {cost:,.2f} / คงเหลือ {stock}) แล้ว"
        self.st_sku_in.text = ""
        self.st_name_in.text = ""
        self.st_price_in.text = ""
        self.st_cost_in.text = ""
        self.st_stock_in.text = ""
        self.refresh_stock_list()

    def delete_stock_item(self, *_):
        sku = self.st_sku_in.text.strip()
        if not sku:
            return
        self._verify_admin_pin(f"ลบสินค้า {sku}", lambda: self._do_delete_stock(sku))

    def _do_delete_stock(self, sku):
        self.db.delete_product(sku)
        self.st_status_lbl.text = f"ลบ '{sku}' เรียบร้อย"
        self.refresh_stock_list()

    def refresh_stock_list(self):
        prods = self.db.get_all_products()
        lines = []
        for sku, name, detail, price, cost, stock in prods:
            low_flag = " [ใกล้หมด!]" if stock < 5 else ""
            lines.append(f"{sku} | {name} | ขาย {price:,.2f} ฿ (ทุน {cost:,.2f}) | คงเหลือ: {stock}{low_flag}")
        self.stock_display.text = "\n".join(lines) if lines else "ยังไม่มีสินค้าในคลัง"
        self.refresh_quick_grid()

    # --------------------------------------------------------------------------
    # 3. Member Screen
    # --------------------------------------------------------------------------
    def _build_member_screen(self):
        scr = Screen(name="members")
        root = BoxLayout(orientation="horizontal", padding=dp(10), spacing=dp(10))

        left_col = BoxLayout(orientation="vertical", size_hint_x=0.40, spacing=dp(8))
        left_col.add_widget(Label(text="ลงทะเบียน / แก้ไขข้อมูลสมาชิก:", font_size=dp(15), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(28)))
        self.m_phone_in = xp_input(hint="เบอร์โทรศัพท์ 10 หลัก", size_hint_y=None, height=dp(42))
        self.m_name_in = xp_input(hint="ชื่อสมาชิก", size_hint_y=None, height=dp(42))
        self.m_pts_in = xp_input(hint="แต้มสะสม เช่น 0", size_hint_y=None, height=dp(42))
        left_col.add_widget(self.m_phone_in)
        left_col.add_widget(self.m_name_in)
        left_col.add_widget(self.m_pts_in)

        save_b = xp_button("บันทึกข้อมูลสมาชิก", bg=C_XP_GREEN, fg=C_WHITE, size_hint_y=None, height=dp(46))
        save_b.bind(on_release=self.save_member_item)
        left_col.add_widget(save_b)
        left_col.add_widget(Label())
        root.add_widget(left_col)

        right_col = BoxLayout(orientation="vertical", size_hint_x=0.60, spacing=dp(6))
        self.m_status_lbl = Label(text="รายชื่อสมาชิกทั้งหมด:", font_size=dp(14), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(28))
        right_col.add_widget(self.m_status_lbl)

        self.member_display = TextInput(readonly=True, font_size=dp(14), background_color=C_WHITE, foreground_color=C_BLACK)
        right_col.add_widget(self.member_display)
        root.add_widget(right_col)

        scr.add_widget(root)
        return scr

    def save_member_item(self, *_):
        phone = "".join(ch for ch in self.m_phone_in.text.strip() if ch.isdigit())
        if len(phone) == 9:
            phone = "0" + phone
        if len(phone) != 10:
            self.m_status_lbl.text = "เบอร์โทรต้องมี 10 หลัก"
            return
        name = self.m_name_in.text.strip() or "ลูกค้าสมาชิก"
        try:
            pts = max(0, int(self.m_pts_in.text.strip() or "0"))
        except ValueError:
            pts = 0
        self.db.add_or_update_member(phone, name, pts)
        self.m_status_lbl.text = f"บันทึกสมาชิก '{name}' เรียบร้อย"
        self.refresh_member_list()

    def refresh_member_list(self):
        mems = self.db.get_all_members()
        lines = [f"{m[0]} | {m[1]} | {m[2]} แต้ม (มูลค่าส่วนลด {m[2]/POINTS_PER_DISCOUNT_BAHT:,.0f} ฿)" for m in mems]
        self.member_display.text = "\n".join(lines) if lines else "ยังไม่มีรายชื่อสมาชิก"

    # --------------------------------------------------------------------------
    # 4. Report, Profit, Void Bill, Backup/Restore & Admin PIN
    # --------------------------------------------------------------------------
    def _build_report_screen(self):
        scr = Screen(name="report")
        layout = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))

        # แถวตั้งค่าร้าน + พร้อมเพย์ + PIN
        set_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        self.rep_store_in = xp_input(hint="ชื่อร้านค้าบนใบเสร็จและป้าย QR", font_size=14)
        self.rep_store_in.text = self.db.get_setting("store_name", "SMART POS XP WINDOWS")
        self.rep_pp_in = xp_input(hint="เบอร์พร้อมเพย์ / เลขผู้เสียภาษี", font_size=14, size_hint_x=0.6)
        self.rep_pp_in.text = self.db.get_setting("promptpay_id", "0812345678")
        self.rep_pin_in = xp_input(hint="Admin PIN", password=True, font_size=14, size_hint_x=None, width=dp(110))
        self.rep_pin_in.text = self.db.get_setting("admin_pin", "1234")
        save_set_b = xp_button("บันทึกตั้งค่า (PIN)", bg=C_XP_BLUE, fg=C_WHITE, font_size=13, size_hint_x=None, width=dp(145))
        save_set_b.bind(on_release=self.save_settings)
        set_row.add_widget(self.rep_store_in)
        set_row.add_widget(self.rep_pp_in)
        set_row.add_widget(self.rep_pin_in)
        set_row.add_widget(save_set_b)
        layout.add_widget(set_row)

        # แถวตัวกรองและเครื่องมือจัดการ
        ctrl_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        self.per_today_b = xp_button("วันนี้", bg=C_XP_ORANGE, fg=C_WHITE, font_size=13)
        self.per_today_b.bind(on_release=lambda *_: self._set_report_period("today"))
        self.per_month_b = xp_button("เดือนนี้", bg=C_XP_DARK_BLUE, fg=C_WHITE, font_size=13)
        self.per_month_b.bind(on_release=lambda *_: self._set_report_period("month"))
        self.per_all_b = xp_button("ทั้งหมด", bg=C_XP_DARK_BLUE, fg=C_WHITE, font_size=13)
        self.per_all_b.bind(on_release=lambda *_: self._set_report_period("all"))

        self.rep_mode_bills_b = xp_button("รายบิล+สินค้า", bg=C_XP_GREEN, fg=C_WHITE, font_size=13)
        self.rep_mode_bills_b.bind(on_release=lambda *_: self._set_report_mode("bills"))
        self.rep_mode_prod_b = xp_button("สรุปรายสินค้า", bg=C_XP_BLUE, fg=C_WHITE, font_size=13)
        self.rep_mode_prod_b.bind(on_release=lambda *_: self._set_report_mode("products"))

        void_b = xp_button("ยกเลิกบิล (Void)", bg=C_DANGER, fg=C_WHITE, font_size=13)
        void_b.bind(on_release=self.open_void_bill_popup)
        csv_b = xp_button("ส่งออก CSV", bg=C_XP_GREEN, fg=C_WHITE, font_size=13)
        csv_b.bind(on_release=self.export_csv)
        bak_b = xp_button("สำรอง DB", bg=C_XP_BLUE, fg=C_WHITE, font_size=13)
        bak_b.bind(on_release=self.backup_database)
        res_b = xp_button("กู้คืน DB", bg=C_XP_ORANGE, fg=C_WHITE, font_size=13)
        res_b.bind(on_release=self.restore_database)

        for w in (self.per_today_b, self.per_month_b, self.per_all_b, self.rep_mode_bills_b, self.rep_mode_prod_b, void_b, csv_b, bak_b, res_b):
            ctrl_row.add_widget(w)
        layout.add_widget(ctrl_row)

        self.rep_summary_lbl = Label(
            text="ยอดขายรวม: 0.00 ฿ | กำไรสุทธิ: 0.00 ฿",
            font_size=dp(15), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(28)
        )
        layout.add_widget(self.rep_summary_lbl)

        self.sales_display = TextInput(readonly=True, font_size=dp(14), background_color=C_WHITE, foreground_color=C_BLACK)
        layout.add_widget(self.sales_display)

        scr.add_widget(layout)
        return scr

    def _set_report_period(self, period):
        self.report_period = period
        self.per_today_b.background_color = C_XP_ORANGE if period == "today" else C_XP_DARK_BLUE
        self.per_month_b.background_color = C_XP_ORANGE if period == "month" else C_XP_DARK_BLUE
        self.per_all_b.background_color = C_XP_ORANGE if period == "all" else C_XP_DARK_BLUE
        self.refresh_sales_list()

    def _set_report_mode(self, mode):
        self.report_view_mode = mode
        self.rep_mode_bills_b.background_color = C_XP_GREEN if mode == "bills" else C_XP_BLUE
        self.rep_mode_prod_b.background_color = C_XP_GREEN if mode == "products" else C_XP_BLUE
        self.refresh_sales_list()

    def save_settings(self, *_):
        self._verify_admin_pin("บันทึกการตั้งค่าร้านค้าและพร้อมเพย์", self._do_save_settings)

    def _do_save_settings(self):
        sname = self.rep_store_in.text.strip() or "SMART POS XP WINDOWS"
        pp = "".join(ch for ch in self.rep_pp_in.text.strip() if ch.isdigit())
        new_pin = "".join(ch for ch in self.rep_pin_in.text.strip() if ch.isdigit())
        if len(pp) not in (10, 13, 15):
            self.rep_summary_lbl.text = "พร้อมเพย์ต้องเป็น 10, 13 หรือ 15 หลัก"
            return
        if len(new_pin) < 4:
            self.rep_summary_lbl.text = "รหัส PIN ต้องมีตัวเลขอย่างน้อย 4 หลัก"
            return
        self.db.set_setting("store_name", sname)
        self.db.set_setting("promptpay_id", pp)
        self.db.set_setting("admin_pin", new_pin)
        self.rep_summary_lbl.text = f"บันทึกตั้งค่าเรียบร้อย ({sname} | PromptPay: {pp})"

    def open_void_bill_popup(self, *_):
        def show_void_dialog():
            box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
            apply_bg(box, C_BG_MAIN)
            box.add_widget(Label(text="กรอกเลขที่ใบเสร็จที่ต้องการยกเลิก (Void):\n(ระบบจะคืนสต็อกและปรับแต้มสมาชิกกลับอัตโนมัติ)", font_size=dp(13), color=C_BLACK, size_hint_y=None, height=dp(46)))
            rc_in = xp_input(hint="เช่น RC-261217-12345", font_size=16, size_hint_y=None, height=dp(44))
            box.add_widget(rc_in)

            pop = Popup(title="ยกเลิกบิล (Void Bill)", content=box, size_hint=(0.45, 0.38))

            def do_void(*_):
                rc = rc_in.text.strip()
                if not rc:
                    return
                ok, msg = self.db.void_sale(rc)
                self.rep_summary_lbl.text = msg
                self.refresh_sales_list()
                self.refresh_stock_list()
                self.refresh_member_list()
                pop.dismiss()

            row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
            ok_b = xp_button("ยืนยันยกเลิกบิล", bg=C_DANGER, fg=C_WHITE)
            ok_b.bind(on_release=do_void)
            cancel_b = xp_button("ปิด", bg=C_XP_BLUE, fg=C_WHITE)
            cancel_b.bind(on_release=pop.dismiss)
            row.add_widget(ok_b)
            row.add_widget(cancel_b)
            box.add_widget(row)
            pop.open()

        self._verify_admin_pin("ยกเลิกใบเสร็จ (Void Bill)", show_void_dialog)

    def backup_database(self, *_):
        try:
            dl_dir = self._get_downloads_dir()
            bak_path = os.path.join(dl_dir, f"smartpos_win_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
            self.db.conn.commit()
            shutil.copy2(self.db.db_path, bak_path)
            latest_path = os.path.join(dl_dir, "smartpos_win_backup_latest.db")
            shutil.copy2(self.db.db_path, latest_path)
            self.rep_summary_lbl.text = f"สำรองข้อมูลลง Downloads แล้ว: {os.path.basename(bak_path)}"
        except Exception as e:
            self.rep_summary_lbl.text = f"สำรองข้อมูลล้มเหลว: {e}"

    def restore_database(self, *_):
        def do_restore():
            try:
                dl_dir = self._get_downloads_dir()
                latest_path = os.path.join(dl_dir, "smartpos_win_backup_latest.db")
                if not os.path.exists(latest_path):
                    self.rep_summary_lbl.text = "ไม่พบไฟล์ smartpos_win_backup_latest.db ในโฟลเดอร์ Downloads"
                    return
                self.db.conn.close()
                shutil.copy2(latest_path, self.db.db_path)
                self.db = WinPOSDatabase(os.path.dirname(os.path.abspath(__file__)))
                self.refresh_stock_list()
                self.refresh_member_list()
                self.refresh_sales_list()
                self.rep_summary_lbl.text = "กู้คืนฐานข้อมูลจาก smartpos_win_backup_latest.db สำเร็จ!"
            except Exception as e:
                self.rep_summary_lbl.text = f"กู้คืนล้มเหลว: {e}"

        self._verify_admin_pin("กู้คืนฐานข้อมูลทับข้อมูลปัจจุบัน", do_restore)

    def export_csv(self, *_):
        rows = self.db.get_detailed_sales_rows(self.report_period)
        if not rows:
            self.rep_summary_lbl.text = "ยังไม่มีข้อมูลยอดขายในช่วงเวลานี้"
            return
        dl_dir = self._get_downloads_dir()
        out_path = os.path.join(dl_dir, f"sales_win_{self.report_period}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
        with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(["Receipt", "Date", "Status", "Member", "Method", "SKU", "ProductName", "UnitPrice", "UnitCost", "Qty", "LineTotal", "BillDiscount", "BillGrandTotal"])
            writer.writerows(rows)
        self.rep_summary_lbl.text = f"บันทึก CSV ลง Downloads แล้ว: {os.path.basename(out_path)}"

    def refresh_sales_list(self):
        b_cnt, t_qty, t_rev, t_cost, profit = self.db.get_period_profit_stats(self.report_period)
        p_label = {"today": "วันนี้", "month": "เดือนนี้", "all": "ทั้งหมด"}.get(self.report_period, "ทั้งหมด")
        self.rep_summary_lbl.text = f"[{p_label}] {b_cnt} บิล ({t_qty} ชิ้น) | ยอดขาย {t_rev:,.2f} ฿ | ต้นทุน {t_cost:,.2f} ฿ | กำไรสุทธิ {profit:,.2f} ฿"

        rows = self.db.get_sales_by_period(self.report_period)
        if not rows:
            self.sales_display.text = f"ยังไม่มีรายการขายในช่วง ({p_label})"
            return

        if self.report_view_mode == "products":
            prod_rows = self.db.get_product_sales_summary(self.report_period)
            if not prod_rows:
                self.sales_display.text = "ยังไม่มีข้อมูลยอดขายรายสินค้า"
                return
            lines = [f"=== สรุปยอดขายและกำไรรายสินค้า ({p_label}) ==="]
            for idx, (sku, name, p_qty, p_rev, p_prof) in enumerate(prod_rows, start=1):
                lines.append(f"{idx}. [{sku}] {name} — ขายได้: {p_qty} ชิ้น | ยอดขาย: {p_rev:,.2f} ฿ | กำไร: {p_prof:,.2f} ฿")
            self.sales_display.text = "\n".join(lines)
        else:
            lines = []
            for r in rows:
                rc_no, dt_str, mem_ph, t_items, disc, grand, pay_m, status = r
                void_tag = " [ยกเลิกแล้ว/VOID]" if status == "VOIDED" else ""
                mem_tag = f" | สมาชิก: {mem_ph}" if mem_ph else ""
                disc_tag = f" (ส่วนลด -{disc:,.2f})" if disc > 0 else ""
                lines.append(f"[{rc_no}]{void_tag} {dt_str} | {pay_m}{mem_tag}")
                items = self.db.get_sale_items(rc_no)
                if items:
                    for sku, name, price, cost, qty, l_tot in items:
                        lines.append(f"   • [{sku}] {name} x{qty} (@{price:,.2f}) = {l_tot:,.2f} ฿")
                else:
                    lines.append(f"   • (บิลเก่า: จำนวน {t_items} ชิ้น)")
                lines.append(f"   ยอดสุทธิบิลนี้: {grand:,.2f} ฿{disc_tag}")
                lines.append("-" * 55)
            self.sales_display.text = "\n".join(lines)


if __name__ == "__main__":
    SmartPOSWinApp().run()