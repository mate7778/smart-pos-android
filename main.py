import os
import csv
import sqlite3
import time
import traceback
from datetime import datetime
import qrcode
from PIL import Image as PILImage, ImageDraw, ImageFont, ImageOps

from kivy.app import App
from kivy.core.text import LabelBase
from kivy.config import Config
if os.path.exists("tahoma.ttf"):
    Config.set("kivy", "default_font", ["Tahoma", "tahoma.ttf", "tahoma.ttf", "tahoma.ttf", "tahoma.ttf"])
    LabelBase.register(name="Roboto", fn_regular="tahoma.ttf", fn_bold="tahoma.ttf")

from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle, Line, PushMatrix, PopMatrix, Rotate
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
    from kivy.utils import platform
except ImportError:
    platform = "win"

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
    for fpath in ("tahoma.ttf", "/system/fonts/DroidSansThai.ttf", "/system/fonts/NotoSansThai-Regular.ttf", "/system/fonts/Roboto-Regular.ttf"):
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


EAN_L = {
    "0001101": "0", "0011001": "1", "0010011": "2", "0111101": "3", "0100011": "4",
    "0110001": "5", "0101111": "6", "0111011": "7", "0110111": "8", "0001011": "9"
}
EAN_G = {
    "0100111": "0", "0110011": "1", "0011011": "2", "0100001": "3", "0011101": "4",
    "0111001": "5", "0000101": "6", "0010001": "7", "0001001": "8", "0010111": "9"
}
EAN_R = {
    "1110010": "0", "1100110": "1", "1101100": "2", "1000010": "3", "1011100": "4",
    "1001110": "5", "1010000": "6", "1000100": "7", "1001000": "8", "1110100": "9"
}
EAN_FIRST = {
    "LLLLLL": "0", "LLGLGG": "1", "LLGGLG": "2", "LLGGGL": "3", "LGLLGG": "4",
    "LGGLLG": "5", "LGGGLL": "6", "LGLGLG": "7", "LGLGGL": "8", "LGGLGL": "9"
}


def _verify_ean13(code: str) -> bool:
    if len(code) != 13 or not code.isdigit():
        return False
    s = sum(int(code[i]) * (1 if i % 2 == 0 else 3) for i in range(12))
    return ((10 - (s % 10)) % 10) == int(code[12])


def _verify_ean8(code: str) -> bool:
    if len(code) != 8 or not code.isdigit():
        return False
    s = sum(int(code[i]) * (3 if i % 2 == 0 else 1) for i in range(7))
    return ((10 - (s % 10)) % 10) == int(code[7])


def _decode_bits_ean(bits_str: str) -> str:
    idx = bits_str.find("101")
    while idx != -1 and idx + 95 <= len(bits_str):
        seg = bits_str[idx:idx + 95]
        if seg[45:50] == "01010" and seg[92:95] == "101":
            left_bits = seg[3:45]
            right_bits = seg[50:92]
            parity = ""
            digits = ""
            ok = True
            for i in range(6):
                chunk = left_bits[i * 7:(i + 1) * 7]
                if chunk in EAN_L:
                    parity += "L"
                    digits += EAN_L[chunk]
                elif chunk in EAN_G:
                    parity += "G"
                    digits += EAN_G[chunk]
                else:
                    ok = False
                    break
            if ok and parity in EAN_FIRST:
                first_d = EAN_FIRST[parity]
                for i in range(6):
                    chunk = right_bits[i * 7:(i + 1) * 7]
                    if chunk in EAN_R:
                        digits += EAN_R[chunk]
                    else:
                        ok = False
                        break
                if ok and _verify_ean13(first_d + digits):
                    return first_d + digits
        idx = bits_str.find("101", idx + 1)

    idx = bits_str.find("101")
    while idx != -1 and idx + 67 <= len(bits_str):
        seg = bits_str[idx:idx + 67]
        if seg[31:36] == "01010" and seg[64:67] == "101":
            left_bits = seg[3:31]
            right_bits = seg[36:64]
            digits = ""
            ok = True
            for i in range(4):
                c = left_bits[i * 7:(i + 1) * 7]
                if c in EAN_L:
                    digits += EAN_L[c]
                else:
                    ok = False
                    break
            if ok:
                for i in range(4):
                    c = right_bits[i * 7:(i + 1) * 7]
                    if c in EAN_R:
                        digits += EAN_R[c]
                    else:
                        ok = False
                        break
            if ok and _verify_ean8(digits):
                return digits
        idx = bits_str.find("101", idx + 1)
    return ""


def _scan_1d_row(row_vals) -> str:
    n = len(row_vals)
    if n < 110:
        return ""
    win = max(20, n // 14)
    raw_bits = []
    for i in range(n):
        s = max(0, i - win)
        e = min(n, i + win)
        sub = row_vals[s:e]
        mn, mx = min(sub), max(sub)
        if mx - mn < 18:
            raw_bits.append("0")
        else:
            raw_bits.append("1" if row_vals[i] < (mn + mx) * 0.50 else "0")

    runs = []
    cur = raw_bits[0]
    cnt = 1
    for b in raw_bits[1:]:
        if b == cur:
            cnt += 1
        else:
            runs.append((cur, cnt))
            cur = b
            cnt = 1
    runs.append((cur, cnt))

    if len(runs) < 43:
        return ""

    for start in range(len(runs) - 42):
        if runs[start][0] == "1":
            mod_w = (runs[start][1] + runs[start + 1][1] + runs[start + 2][1]) / 3.0
            if 1.0 <= mod_w <= 25.0:
                end_idx = min(len(runs), start + 60)
                norm = "".join(c * max(1, min(4, round(cnt_v / mod_w))) for c, cnt_v in runs[start:end_idx])
                res = _decode_bits_ean(norm)
                if res:
                    return res
    return ""


def decode_barcode_pil(pil_gray: PILImage.Image) -> str:
    enhanced = ImageOps.autocontrast(pil_gray, cutoff=2)
    for img in (enhanced, enhanced.rotate(90, expand=True)):
        iw, ih = img.size
        for ratio in (0.50, 0.44, 0.56, 0.38, 0.62):
            yc = int(ih * ratio)
            y0 = max(0, yc - 2)
            y1 = min(ih, yc + 3)
            band = img.crop((0, y0, iw, y1))
            bh = y1 - y0
            px = list(band.getdata())
            row = [sum(px[r * iw + x] for r in range(bh)) // bh for x in range(iw)]
            res = _scan_1d_row(row)
            if res:
                return res
    return ""


class MobilePOSDatabase:
    def __init__(self, data_dir: str):
        os.makedirs(data_dir, exist_ok=True)
        self.db_path = os.path.join(data_dir, "smartpos_mobile.db")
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
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('store_name', 'XP MOBILE POS STORE')")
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

    def bulk_upsert_products(self, items_list):
        cur = self.conn.cursor()
        count = 0
        for sku, name, detail, price, cost, stock in items_list:
            cur.execute("""
                INSERT INTO products (sku, name, detail, price, cost, stock) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(sku) DO UPDATE SET
                    name=excluded.name,
                    detail=excluded.detail,
                    price=excluded.price,
                    cost=excluded.cost,
                    stock=excluded.stock
            """, (str(sku), str(name), str(detail), float(price), float(cost), int(stock)))
            count += 1
        self.conn.commit()
        return count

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


class SmartPOSMobileApp(App):
    def build(self):
        self.title = "Smart POS XP Mobile"
        Window.clearcolor = C_BG_MAIN
        self.db = MobilePOSDatabase(self.user_data_dir)

        self.cart = {}
        self.held_bills = []
        self.active_member = None
        self.redeemed_points = 0
        self.last_scan_code = ""
        self.last_scan_time = 0.0
        self.scan_ready_time = 0.0
        self.receipt_counter = int(time.time()) % 100000
        self.cam_enabled = False
        self.torch_on = False
        self.continuous_scan_mode = False
        self.scan_target_mode = "pos"
        self.scanner_popup = None
        self.cam_rotation_offset = 0
        self.af_event = None
        self.report_view_mode = "bills"
        self.report_period = "today"
        self.camera_widget = None

        if platform == "android":
            try:
                from android.permissions import Permission, request_permissions
                request_permissions([
                    Permission.CAMERA,
                    Permission.WRITE_EXTERNAL_STORAGE,
                    Permission.READ_EXTERNAL_STORAGE,
                ])
            except Exception as e:
                print("Permission request error:", e)

        root = BoxLayout(orientation="vertical")
        apply_bg(root, C_BG_MAIN)

        header = BoxLayout(size_hint_y=None, height=dp(44), padding=[dp(8), dp(4)], spacing=dp(4))
        apply_bg(header, C_XP_BLUE)
        header.add_widget(Label(
            text="Smart POS XP",
            font_size=dp(15), bold=True, color=C_WHITE, halign="left", valign="middle"
        ))
        self.hold_hdr_btn = xp_button("พักบิล (0)", bg=C_XP_DARK_BLUE, fg=C_WHITE, font_size=11, size_hint_x=None, width=dp(82))
        self.hold_hdr_btn.bind(on_release=self.open_hold_bills_popup)
        header.add_widget(self.hold_hdr_btn)

        self.cam_toggle_btn = xp_button("สแกนกล้อง", bg=C_XP_ORANGE, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(92))
        self.cam_toggle_btn.bind(on_release=lambda *_: self.open_big_scanner_popup("stock" if self.sm.current == "stock" else "pos"))
        header.add_widget(self.cam_toggle_btn)
        root.add_widget(header)

        self.sm = ScreenManager()
        self.sm.add_widget(self._build_pos_screen())
        self.sm.add_widget(self._build_stock_screen())
        self.sm.add_widget(self._build_member_screen())
        self.sm.add_widget(self._build_report_screen())
        root.add_widget(self.sm)

        nav = GridLayout(cols=4, size_hint_y=None, height=dp(48), spacing=dp(2), padding=dp(2))
        apply_bg(nav, C_XP_DARK_BLUE)
        nav_items = [
            ("1. คิดเงิน", "pos", C_XP_GREEN),
            ("2. คลังสินค้า", "stock", C_XP_BLUE),
            ("3. สมาชิก", "members", C_XP_BLUE),
            ("4. รายงาน", "report", C_XP_BLUE),
        ]
        self.nav_buttons = {}
        for label, scr_name, col in nav_items:
            b = xp_button(label, bg=col, fg=C_WHITE, font_size=13)
            b.bind(on_release=lambda inst, s=scr_name: self.switch_screen(s))
            nav.add_widget(b)
            self.nav_buttons[scr_name] = b
        root.add_widget(nav)

        Window.bind(size=self.on_window_resize)
        Clock.schedule_once(lambda dt: self.on_window_resize(Window, Window.size), 0.1)

        Clock.schedule_interval(self._scan_camera_frame, 0.20)
        self.refresh_cart_ui()
        self.refresh_stock_list()
        self.refresh_member_list()
        self.refresh_sales_list()
        return root

    def _get_public_download_dir(self):
        if platform == "android":
            dl = "/storage/emulated/0/Download"
            if os.path.isdir(dl) and os.access(dl, os.W_OK):
                return dl
        return self.user_data_dir

    def _copy_binary_file(self, src_path: str, dst_path: str):
        with open(src_path, "rb") as rf:
            data = rf.read()
        with open(dst_path, "wb") as wf:
            wf.write(data)

    def _verify_admin_pin(self, action_title: str, on_success):
        saved_pin = self.db.get_setting("admin_pin", "1234")
        box = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        apply_bg(box, C_BG_MAIN)
        lbl = Label(text=f"กรอกรหัส PIN เจ้าของร้านเพื่อ:\n{action_title}", font_size=dp(13), color=C_BLACK, size_hint_y=None, height=dp(44))
        pin_in = xp_input(hint="รหัส PIN (ค่าเริ่มต้น 1234)", password=True, font_size=18, size_hint_y=None, height=dp(44))
        box.add_widget(lbl)
        box.add_widget(pin_in)

        pop = Popup(title="ยืนยันสิทธิ์เจ้าของร้าน (Admin PIN)", content=box, size_hint=(0.82, 0.42), auto_dismiss=False)

        def check_pin(*_):
            if pin_in.text.strip() == saved_pin:
                pop.dismiss()
                on_success()
            else:
                lbl.text = "รหัส PIN ไม่ถูกต้อง! กรุณาลองใหม่"
                lbl.color = C_DANGER
                pin_in.text = ""

        row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        ok_b = xp_button("ยืนยัน", bg=C_XP_GREEN, fg=C_WHITE)
        ok_b.bind(on_release=check_pin)
        cancel_b = xp_button("ยกเลิก", bg=C_DANGER, fg=C_WHITE)
        cancel_b.bind(on_release=pop.dismiss)
        row.add_widget(ok_b)
        row.add_widget(cancel_b)
        box.add_widget(row)
        pop.open()

    def _bind_camera_orientation_fix(self):
        if self.camera_widget is None:
            return
        with self.camera_widget.canvas.before:
            PushMatrix()
            self.cam_rot = Rotate(angle=0, origin=self.camera_widget.center)
        with self.camera_widget.canvas.after:
            PopMatrix()

        def update_cam_rot(*_):
            if self.camera_widget is None:
                return
            self.cam_rot.origin = self.camera_widget.center
            if platform == "android":
                is_portrait = Window.height >= Window.width
                base_angle = -90 if is_portrait else 0
                self.cam_rot.angle = (base_angle + self.cam_rotation_offset) % 360
            else:
                self.cam_rot.angle = self.cam_rotation_offset % 360

        self.camera_widget.bind(pos=update_cam_rot, size=update_cam_rot)
        self._update_cam_rot_fn = update_cam_rot

    def _rotate_camera_90(self, *_):
        self.cam_rotation_offset = (self.cam_rotation_offset + 90) % 360
        if hasattr(self, "_update_cam_rot_fn"):
            self._update_cam_rot_fn()

    def _get_real_android_camera(self):
        if self.camera_widget is None:
            return None
        cam_obj = getattr(self.camera_widget, "_camera", None)
        if cam_obj is None:
            return None
        return getattr(cam_obj, "_device", None) or getattr(cam_obj, "_android_camera", None)

    def _enable_android_autofocus(self, torch=False):
        if platform != "android":
            return
        try:
            android_cam = self._get_real_android_camera()
            if android_cam is not None:
                params = android_cam.getParameters()
                focus_modes = params.getSupportedFocusModes()
                if focus_modes is not None:
                    for mode_name in ("continuous-picture", "continuous-video", "macro", "auto"):
                        if focus_modes.contains(mode_name):
                            params.setFocusMode(mode_name)
                            break
                flash_modes = params.getSupportedFlashModes()
                if flash_modes is not None:
                    if torch and flash_modes.contains("torch"):
                        params.setFlashMode("torch")
                    elif flash_modes.contains("off"):
                        params.setFlashMode("off")
                android_cam.setParameters(params)
                try:
                    android_cam.cancelAutoFocus()
                except Exception:
                    pass
                android_cam.autoFocus(None)
        except Exception as e:
            print("AutoFocus setup:", e)

    def _periodic_autofocus(self, dt):
        if self.cam_enabled:
            self._enable_android_autofocus(torch=self.torch_on)

    def _trigger_tap_focus(self, *_):
        self._enable_android_autofocus(torch=self.torch_on)
        if hasattr(self, "popup_scan_status"):
            self.popup_scan_status.text = "กำลังล็อกโฟกัสระยะใกล้... ถือห่างบาร์โค้ด ~12-15 ซม."

    def _toggle_torch(self, btn):
        self.torch_on = not self.torch_on
        self._enable_android_autofocus(torch=self.torch_on)
        btn.text = "ปิดแฟลช" if self.torch_on else "แฟลช"
        btn.background_color = C_XP_ORANGE if self.torch_on else C_XP_BLUE

    def _toggle_continuous_mode(self, btn):
        self.continuous_scan_mode = not self.continuous_scan_mode
        if self.continuous_scan_mode:
            btn.text = "สแกนรัว: เปิด"
            btn.background_color = C_XP_GREEN
            self.popup_scan_status.text = "โหมดสแกนรัวเปิดอยู่: ส่องชิ้นถัดไปได้ต่อเนื่องเลย!"
        else:
            btn.text = "สแกนรัว: ปิด"
            btn.background_color = C_BG_ELEV
            self.popup_scan_status.text = "โหมดสแกนทีละชิ้น: เจอสินค้าแล้วจะปิดกล้องอัตโนมัติ"

    def _init_gms_barcode_detector(self):
        if hasattr(self, "gms_detector"):
            return self.gms_detector
        self.gms_detector = None
        if platform == "android":
            try:
                from jnius import autoclass
                PythonActivity = autoclass("org.kivy.android.PythonActivity")
                BarcodeDetectorBuilder = autoclass("com.google.android.gms.vision.barcode.BarcodeDetector$Builder")
                FrameBuilder = autoclass("com.google.android.gms.vision.Frame$Builder")
                self.Bitmap = autoclass("android.graphics.Bitmap")
                self.BitmapConfig = autoclass("android.graphics.Bitmap$Config")
                self.ByteBuffer = autoclass("java.nio.ByteBuffer")
                self.FrameBuilder = FrameBuilder

                ctx = PythonActivity.mActivity.getApplicationContext()
                detector = BarcodeDetectorBuilder(ctx).build()
                if detector.isOperational():
                    self.gms_detector = detector
            except Exception as e:
                print("GMS Vision init error:", e)
        return self.gms_detector

    def _play_beep_and_vibrate(self):
        if platform != "android":
            return
        try:
            from jnius import autoclass
            ToneGenerator = autoclass("android.media.ToneGenerator")
            AudioManager = autoclass("android.media.AudioManager")
            tg = ToneGenerator(AudioManager.STREAM_NOTIFICATION, 100)
            tg.startTone(ToneGenerator.TONE_PROP_BEEP, 150)
        except Exception:
            pass

    def _destroy_camera_widget(self):
        self.cam_enabled = False
        self.torch_on = False
        if self.af_event is not None:
            self.af_event.cancel()
            self.af_event = None
        if self.camera_widget is not None:
            try:
                self._enable_android_autofocus(torch=False)
                self.camera_widget.play = False
                core_cam = getattr(self.camera_widget, "_camera", None)
                if core_cam is not None and hasattr(core_cam, "stop"):
                    core_cam.stop()
                android_cam = self._get_real_android_camera()
                if android_cam is not None:
                    android_cam.stopPreview()
                    android_cam.release()
            except Exception:
                pass
            if self.camera_widget.parent:
                self.camera_widget.parent.remove_widget(self.camera_widget)
            self.camera_widget = None

    def open_big_scanner_popup(self, target="pos"):
        self.scan_target_mode = target
        if self.scanner_popup is not None:
            return

        self._destroy_camera_widget()
        self.last_scan_code = ""
        self.scan_ready_time = time.time() + 0.65

        self.camera_widget = Camera(resolution=(1280, 720), play=False)
        self._bind_camera_orientation_fix()

        root_box = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(6))
        apply_bg(root_box, C_BG_MAIN)

        cam_stage = FloatLayout(size_hint=(1, 1))
        apply_bg(cam_stage, C_BLACK)
        self.camera_widget.size_hint = (1, 1)
        self.camera_widget.pos_hint = {"x": 0, "y": 0}
        cam_stage.add_widget(self.camera_widget)

        guide_overlay = FloatLayout(size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        with guide_overlay.canvas:
            Color(1, 0.1, 0.1, 0.9)
            red_line = Line(points=[0, 0, 100, 100], width=dp(2))

        def update_guide(inst, *_):
            cx, cy = inst.center
            w, h = inst.size
            red_line.points = [cx - w * 0.42, cy, cx + w * 0.42, cy]

        guide_overlay.bind(pos=update_guide, size=update_guide)
        cam_stage.bind(on_touch_down=lambda inst, touch: self._trigger_tap_focus() if inst.collide_point(*touch.pos) else None)
        cam_stage.add_widget(guide_overlay)
        root_box.add_widget(cam_stage)

        self.popup_scan_status = Label(
            text="ถือห่างบาร์โค้ด ~12-15 ซม. ให้เส้นแดงพาดผ่าน (แตะจอเพื่อโฟกัส)",
            font_size=dp(11), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(28)
        )
        root_box.add_widget(self.popup_scan_status)

        ctrl_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(3))

        if target == "pos":
            cont_b = xp_button(
                "สแกนรัว: เปิด" if self.continuous_scan_mode else "สแกนรัว: ปิด",
                bg=C_XP_GREEN if self.continuous_scan_mode else C_BG_ELEV,
                fg=C_WHITE if self.continuous_scan_mode else C_BLACK,
                font_size=11
            )
            cont_b.bind(on_release=lambda inst: self._toggle_continuous_mode(inst))
            ctrl_row.add_widget(cont_b)

        focus_b = xp_button("โฟกัส", bg=C_XP_BLUE, fg=C_WHITE, font_size=11)
        focus_b.bind(on_release=self._trigger_tap_focus)

        rot_b = xp_button("หมุน", bg=C_XP_DARK_BLUE, fg=C_WHITE, font_size=11, size_hint_x=0.75)
        rot_b.bind(on_release=self._rotate_camera_90)

        flash_b = xp_button("แฟลช", bg=C_XP_BLUE, fg=C_WHITE, font_size=11, size_hint_x=0.8)
        flash_b.bind(on_release=lambda inst: self._toggle_torch(inst))

        close_b = xp_button("เสร็จสิ้น", bg=C_DANGER, fg=C_WHITE, font_size=11, size_hint_x=0.85)
        ctrl_row.add_widget(focus_b)
        ctrl_row.add_widget(rot_b)
        ctrl_row.add_widget(flash_b)
        ctrl_row.add_widget(close_b)
        root_box.add_widget(ctrl_row)

        pop = Popup(
            title="สแกนบาร์โค้ด (เปิด 'สแกนรัว' เพื่อยิงต่อเนื่อง)",
            content=root_box,
            size_hint=(0.95, 0.86),
            auto_dismiss=False
        )
        self.scanner_popup = pop

        def close_scanner(*_):
            self._destroy_camera_widget()
            self.scanner_popup = None
            pop.dismiss()

        close_b.bind(on_release=close_scanner)
        pop.open()

        self.cam_enabled = True
        try:
            self.camera_widget.play = True
            if hasattr(self, "_update_cam_rot_fn"):
                Clock.schedule_once(lambda dt: self._update_cam_rot_fn(), 0.1)
            Clock.schedule_once(lambda dt: self._enable_android_autofocus(torch=False), 0.5)
            self.af_event = Clock.schedule_interval(self._periodic_autofocus, 1.8)
        except Exception as e:
            self.popup_scan_status.text = f"เปิดกล้องไม่สำเร็จ: {e}"

    def _handle_scanned_result(self, code):
        self._play_beep_and_vibrate()

        if self.scan_target_mode == "pos" and self.continuous_scan_mode:
            found = self.process_barcode(code)
            subtotal, qty, disc, grand = self.get_totals()
            if found:
                item_name = self.cart[code]["name"]
                item_qty = self.cart[code]["qty"]
                self.popup_scan_status.text = f"+ {item_name} (x{item_qty}) | ตะกร้ารวม {qty} ชิ้น ({grand:,.2f} ฿)"
                self.popup_scan_status.color = C_XP_GREEN
            else:
                self.popup_scan_status.text = f"ไม่พบรหัส {code} ในคลัง! (ส่องชิ้นถัดไปได้)"
                self.popup_scan_status.color = C_DANGER
            self.scan_ready_time = time.time() + 1.35
            return

        if self.scanner_popup is not None:
            pop = self.scanner_popup
            self._destroy_camera_widget()
            self.scanner_popup = None
            pop.dismiss()

        if self.scan_target_mode == "stock":
            self.st_sku_in.text = code
            existing = self.db.get_product(code)
            if existing:
                self.st_name_in.text = existing[1]
                self.st_price_in.text = f"{existing[3]:.2f}"
                self.st_cost_in.text = f"{existing[4]:.2f}"
                self.st_stock_in.text = str(existing[5])
                self.st_status_lbl.text = f"พบรหัสเดิม: {code} (แก้ไขได้เลย)"
            else:
                self.st_status_lbl.text = f"สแกนรหัสใหม่สำเร็จ: {code}"
        else:
            self.process_barcode(code)

    def _scan_camera_frame(self, dt):
        if not self.cam_enabled or self.camera_widget is None:
            return
        if time.time() < self.scan_ready_time:
            return
        tex = getattr(self.camera_widget, "texture", None)
        if tex is None:
            return
        try:
            w, h = tex.size
            pixels = tex.pixels
            code = ""

            if platform == "android":
                detector = self._init_gms_barcode_detector()
                if detector is not None:
                    bmp = self.Bitmap.createBitmap(w, h, self.BitmapConfig.ARGB_8888)
                    buf = self.ByteBuffer.wrap(pixels)
                    bmp.copyPixelsFromBuffer(buf)
                    frame = self.FrameBuilder().setBitmap(bmp).build()
                    barcodes = detector.detect(frame)
                    if barcodes.size() > 0:
                        bc = barcodes.valueAt(0)
                        if bc and bc.rawValue:
                            code = str(bc.rawValue).strip()

            if not code:
                pil_img = PILImage.frombytes("RGBA", (w, h), pixels).convert("L")
                if HAS_ZBAR:
                    decoded = zbar_decode(pil_img) or zbar_decode(pil_img.rotate(90, expand=True))
                    if decoded:
                        code = decoded[0].data.decode("utf-8", errors="ignore").strip()
                if not code:
                    code = decode_barcode_pil(pil_img)

            if code:
                now_t = time.time()
                cooldown = 1.6 if self.continuous_scan_mode else 2.0
                if code != self.last_scan_code or (now_t - self.last_scan_time) > cooldown:
                    self.last_scan_code = code
                    self.last_scan_time = now_t
                    self._handle_scanned_result(code)
        except Exception:
            pass

    def on_window_resize(self, win, size):
        w, h = size
        is_landscape = w > h

        if is_landscape:
            self.pos_root.orientation = "horizontal"
            self.pos_left_col.size_hint = (0.46, 1)
            self.pos_right_col.size_hint = (0.54, 1)
        else:
            self.pos_root.orientation = "vertical"
            self.pos_left_col.size_hint = (1, None)
            self.pos_left_col.height = dp(208)
            self.pos_right_col.size_hint = (1, 1)

        if is_landscape:
            self.stock_root.orientation = "horizontal"
            self.stock_left_col.size_hint = (0.48, 1)
            self.stock_right_col.size_hint = (0.52, 1)
        else:
            self.stock_root.orientation = "vertical"
            self.stock_left_col.size_hint = (1, None)
            self.stock_left_col.height = dp(248)
            self.stock_right_col.size_hint = (1, 1)

    def switch_screen(self, screen_name):
        self.sm.current = screen_name
        for name, btn in self.nav_buttons.items():
            btn.background_color = C_XP_GREEN if name == screen_name else C_XP_BLUE
        if screen_name == "stock":
            self.refresh_stock_list()
        elif screen_name == "members":
            self.refresh_member_list()
        elif screen_name == "report":
            self.refresh_sales_list()

    def _build_pos_screen(self):
        scr = Screen(name="pos")
        self.pos_root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(6))

        self.pos_left_col = BoxLayout(orientation="vertical", spacing=dp(4))

        self.pos_hero_box = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(2), size_hint_y=None, height=dp(88))
        apply_bg(self.pos_hero_box, C_WHITE)
        self.hero_title_lbl = Label(
            text="พร้อมสแกนสินค้า...", font_size=dp(15), bold=True, color=C_XP_DARK_BLUE,
            halign="left", valign="middle"
        )
        self.hero_title_lbl.bind(size=self.hero_title_lbl.setter("text_size"))
        self.hero_sub_lbl = Label(
            text="สแกนบาร์โค้ด หรือกด 'เลือกสินค้า' เพื่อค้นหาจากชื่อ", font_size=dp(11), color=(0.3, 0.3, 0.3, 1),
            halign="left", valign="middle"
        )
        self.hero_sub_lbl.bind(size=self.hero_sub_lbl.setter("text_size"))
        self.hero_price_lbl = Label(
            text="0.00 บาท", font_size=dp(17), bold=True, color=C_XP_GREEN,
            halign="right", valign="middle"
        )
        self.hero_price_lbl.bind(size=self.hero_price_lbl.setter("text_size"))
        self.pos_hero_box.add_widget(self.hero_title_lbl)
        self.pos_hero_box.add_widget(self.hero_sub_lbl)
        self.pos_hero_box.add_widget(self.hero_price_lbl)
        self.pos_left_col.add_widget(self.pos_hero_box)

        scan_row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
        self.pos_sku_in = xp_input(hint="รหัสบาร์โค้ด", font_size=14)
        self.pos_sku_in.bind(on_text_validate=self.on_manual_scan)
        cam_scan_btn = xp_button("สแกน", bg=C_XP_ORANGE, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(56))
        cam_scan_btn.bind(on_release=lambda *_: self.open_big_scanner_popup("pos"))
        pick_btn = xp_button("เลือกสินค้า", bg=C_XP_DARK_BLUE, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(82))
        pick_btn.bind(on_release=self.open_quick_product_picker)
        add_btn = xp_button("เพิ่ม", bg=C_XP_BLUE, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(50))
        add_btn.bind(on_release=self.on_manual_scan)
        scan_row.add_widget(self.pos_sku_in)
        scan_row.add_widget(cam_scan_btn)
        scan_row.add_widget(pick_btn)
        scan_row.add_widget(add_btn)
        self.pos_left_col.add_widget(scan_row)

        mem_row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(4))
        self.pos_mem_in = xp_input(hint="เบอร์สมาชิก 10 หลัก", font_size=13)
        mem_btn = xp_button("สมาชิก", bg=C_XP_BLUE, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(62))
        mem_btn.bind(on_release=self.lookup_member)
        redeem_btn = xp_button("ใช้แต้มลด", bg=C_XP_GREEN, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(74))
        redeem_btn.bind(on_release=self.redeem_all_points)
        mem_row.add_widget(self.pos_mem_in)
        mem_row.add_widget(mem_btn)
        mem_row.add_widget(redeem_btn)
        self.pos_left_col.add_widget(mem_row)

        self.pos_mem_status = Label(
            text="สมาชิก: ไม่ระบุ (25 ฿ = 1 แต้ม | 10 แต้ม = ลด 1 ฿)",
            font_size=dp(11), color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(20)
        )
        self.pos_left_col.add_widget(self.pos_mem_status)
        self.pos_root.add_widget(self.pos_left_col)

        self.pos_right_col = BoxLayout(orientation="vertical", spacing=dp(4))

        scroll = ScrollView()
        apply_bg(scroll, C_WHITE)
        self.cart_list = GridLayout(cols=1, size_hint_y=None, spacing=dp(4), padding=dp(6))
        self.cart_list.bind(minimum_height=self.cart_list.setter("height"))
        scroll.add_widget(self.cart_list)
        self.pos_right_col.add_widget(scroll)

        total_bar = BoxLayout(size_hint_y=None, height=dp(42), padding=[dp(8), dp(2)])
        apply_bg(total_bar, C_XP_DARK_BLUE)
        self.pos_summary_lbl = Label(
            text="0 ชิ้น | ลด 0.00 ฿", font_size=dp(12), color=C_WHITE, halign="left"
        )
        self.pos_total_lbl = Label(
            text="0.00 บาท", font_size=dp(20), bold=True, color=C_YELLOW, halign="right"
        )
        total_bar.add_widget(self.pos_summary_lbl)
        total_bar.add_widget(self.pos_total_lbl)
        self.pos_right_col.add_widget(total_bar)

        act_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        cash_btn = xp_button("เงินสด", bg=C_XP_GREEN, fg=C_WHITE, font_size=13)
        cash_btn.bind(on_release=lambda *_: self.open_checkout_popup("CASH"))
        qr_btn = xp_button("QR พร้อมเพย์", bg=C_XP_ORANGE, fg=C_WHITE, font_size=13)
        qr_btn.bind(on_release=lambda *_: self.open_checkout_popup("QR"))
        hold_btn = xp_button("พักบิล", bg=C_XP_BLUE, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(60))
        hold_btn.bind(on_release=self.hold_current_bill)
        clr_btn = xp_button("ล้าง", bg=C_DANGER, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(52))
        clr_btn.bind(on_release=lambda *_: self.clear_cart())
        act_row.add_widget(cash_btn)
        act_row.add_widget(qr_btn)
        act_row.add_widget(hold_btn)
        act_row.add_widget(clr_btn)
        self.pos_right_col.add_widget(act_row)

        self.pos_root.add_widget(self.pos_right_col)
        scr.add_widget(self.pos_root)
        return scr

    def open_quick_product_picker(self, *_):
        box = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
        apply_bg(box, C_BG_MAIN)

        search_in = xp_input(hint="พิมพ์ชื่อสินค้า หรือรหัสบาร์โค้ดเพื่อค้นหา...", font_size=14, size_hint_y=None, height=dp(42))
        box.add_widget(search_in)

        scroll = ScrollView()
        apply_bg(scroll, C_WHITE)
        grid = GridLayout(cols=1, size_hint_y=None, spacing=dp(4), padding=dp(4))
        grid.bind(minimum_height=grid.setter("height"))
        scroll.add_widget(grid)
        box.add_widget(scroll)

        pop = Popup(title="เลือกสินค้าลงตะกร้า (Quick Picker)", content=box, size_hint=(0.92, 0.85))

        def populate_list(kw=""):
            grid.clear_widgets()
            prods = self.db.get_all_products(kw)
            if not prods:
                grid.add_widget(Label(text="ไม่พบรายการสินค้าในคลัง", color=C_BLACK, size_hint_y=None, height=dp(40)))
                return
            for sku, name, detail, price, cost, stock in prods:
                st_txt = f"คงเหลือ {stock}" if stock > 0 else "หมดสต็อก!"
                btn = xp_button(
                    f"{name} ({price:,.2f} ฿) | [{st_txt}]",
                    bg=C_BG_CARD if stock > 0 else (0.98, 0.85, 0.85, 1),
                    fg=C_BLACK, font_size=13, size_hint_y=None, height=dp(44)
                )
                btn.bind(on_release=lambda inst, s=sku: (self.process_barcode(s), pop.dismiss()))
                grid.add_widget(btn)

        search_in.bind(text=lambda inst, val: populate_list(val))
        populate_list()

        close_b = xp_button("ปิดหน้าต่าง", bg=C_DANGER, fg=C_WHITE, size_hint_y=None, height=dp(42))
        close_b.bind(on_release=pop.dismiss)
        box.add_widget(close_b)
        pop.open()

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
        self.hero_sub_lbl.text = f"กดปุ่ม 'พักบิล ({len(self.held_bills)})' ด้านบนเพื่อเรียกคืน"

    def open_hold_bills_popup(self, *_):
        box = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
        apply_bg(box, C_BG_MAIN)

        scroll = ScrollView()
        apply_bg(scroll, C_WHITE)
        grid = GridLayout(cols=1, size_hint_y=None, spacing=dp(4), padding=dp(4))
        grid.bind(minimum_height=grid.setter("height"))
        scroll.add_widget(grid)
        box.add_widget(scroll)

        pop = Popup(title=f"รายการบิลที่พักไว้ ({len(self.held_bills)} บิล)", content=box, size_hint=(0.90, 0.75))

        if not self.held_bills:
            grid.add_widget(Label(text="ไม่มีบิลที่พักไว้", color=C_BLACK, size_hint_y=None, height=dp(40)))
        else:
            for idx, hb in enumerate(self.held_bills):
                cnt = sum(i["qty"] for i in hb["cart"].values())
                row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(4))
                restore_b = xp_button(
                    f"บิล #{idx+1} ({hb['time']}) - {cnt} ชิ้น | {hb['total']:,.2f} ฿",
                    bg=C_XP_GREEN, fg=C_WHITE, font_size=12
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
                row.add_widget(restore_b)
                grid.add_widget(row)

        close_b = xp_button("ปิด", bg=C_DANGER, fg=C_WHITE, size_hint_y=None, height=dp(42))
        close_b.bind(on_release=pop.dismiss)
        box.add_widget(close_b)
        pop.open()

    def on_manual_scan(self, *_):
        code = self.pos_sku_in.text.strip()
        self.pos_sku_in.text = ""
        if code:
            self.process_barcode(code)

    def process_barcode(self, code) -> bool:
        prod = self.db.get_product(code)
        if not prod:
            self.hero_title_lbl.text = f"ไม่พบรหัส: {code}"
            self.hero_sub_lbl.text = "ไปแท็บ '2. คลังสินค้า' เพื่อเพิ่มสินค้านี้"
            self.hero_price_lbl.text = "0.00 บาท"
            return False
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
        warn_stock = f" | เหลือ {stock - qty}" if stock > 0 else " | สต็อกในคลัง 0!"
        self.hero_title_lbl.text = f"{name} (x{qty})"
        self.hero_sub_lbl.text = f"SKU: {sku} | @{price:,.2f} ฿{warn_stock}"
        self.hero_price_lbl.text = f"{price * qty:,.2f} บาท"
        self.refresh_cart_ui()
        return True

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
        self.pos_mem_status.text = f"สมาชิก: {mem[1]} ({mem[0]}) | แต้ม: {mem[2]}"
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
            row = BoxLayout(size_hint_y=None, height=dp(42), padding=[dp(6), dp(2)], spacing=dp(4))
            apply_bg(row, C_BG_CARD if idx % 2 == 1 else C_BG_ELEV)
            row.add_widget(Label(
                text=f"{idx}. {it['name']} (@{it['price']:,.0f})",
                font_size=dp(13), color=C_BLACK, halign="left"
            ))
            minus_b = xp_button("-", bg=C_BG_MAIN, size_hint_x=None, width=dp(32))
            minus_b.bind(on_release=lambda inst, s=sku: self.change_qty(s, -1))
            plus_b = xp_button("+", bg=C_BG_MAIN, size_hint_x=None, width=dp(32))
            plus_b.bind(on_release=lambda inst, s=sku: self.change_qty(s, 1))
            row.add_widget(minus_b)
            row.add_widget(Label(text=str(it["qty"]), font_size=dp(13), bold=True, color=C_BLACK, size_hint_x=None, width=dp(26)))
            row.add_widget(plus_b)
            row.add_widget(Label(
                text=f"{it['price'] * it['qty']:,.2f}", font_size=dp(13), bold=True,
                color=C_XP_DARK_BLUE, size_hint_x=None, width=dp(70)
            ))
            self.cart_list.add_widget(row)

        self.pos_summary_lbl.text = f"{qty} ชิ้น | ลด {disc:,.2f} ฿"
        self.pos_total_lbl.text = f"{grand:,.2f} บาท"

    def clear_cart(self):
        self.cart.clear()
        self.active_member = None
        self.redeemed_points = 0
        self.pos_mem_in.text = ""
        self.pos_mem_status.text = "สมาชิก: ไม่ระบุ (25 ฿ = 1 แต้ม | 10 แต้ม = ลด 1 ฿)"
        self.hero_title_lbl.text = "พร้อมสแกนสินค้า..."
        self.hero_sub_lbl.text = "สแกนบาร์โค้ด หรือกด 'เลือกสินค้า' เพื่อค้นหาจากชื่อ"
        self.hero_price_lbl.text = "0.00 บาท"
        self.refresh_cart_ui()

    def open_checkout_popup(self, mode="CASH"):
        try:
            subtotal, qty, disc, grand = self.get_totals()
            if qty <= 0 and grand <= 0:
                self.hero_sub_lbl.text = "กรุณาเพิ่มสินค้าลงตะกร้าก่อนชำระเงิน"
                return

            content = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
            apply_bg(content, C_BG_MAIN)

            if mode == "QR":
                pp_id = self.db.get_setting("promptpay_id", "0812345678")
                store_name = self.db.get_setting("store_name", "XP MOBILE POS STORE")
                payload = generate_promptpay_payload(pp_id, grand)
                qr_card_tex = create_thai_qr_card_texture(payload, store_name, pp_id, grand)
                qr_img = Image(texture=qr_card_tex, size_hint=(1, 1), allow_stretch=True, keep_ratio=True)
                content.add_widget(qr_img)
                cash_in = None
            else:
                content.add_widget(Label(
                    text=f"ยอดสุทธิ: {grand:,.2f} บาท", font_size=dp(20), bold=True,
                    color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(36)
                ))
                content.add_widget(Label(
                    text="รับเงินสดมา (เลือกปุ่มด่วนหรือกรอกตัวเลข):", font_size=dp(13), color=C_BLACK,
                    size_hint_y=None, height=dp(24)
                ))
                cash_in = xp_input(hint=f"{grand:.2f}", font_size=18, size_hint_y=None, height=dp(44))
                content.add_widget(cash_in)

                quick_row = GridLayout(cols=4, size_hint_y=None, height=dp(38), spacing=dp(4))
                for label_txt, val_amt in [("พอดี", grand), ("100 ฿", 100), ("500 ฿", 500), ("1,000 ฿", 1000)]:
                    qb = xp_button(label_txt, bg=C_XP_BLUE, fg=C_WHITE, font_size=12)
                    qb.bind(on_release=lambda inst, v=val_amt: setattr(cash_in, "text", f"{v:.2f}"))
                    quick_row.add_widget(qb)
                content.add_widget(quick_row)

                change_lbl = Label(
                    text="เงินทอน: 0.00 บาท", font_size=dp(18), bold=True,
                    color=C_XP_GREEN, size_hint_y=None, height=dp(36)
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
                size_hint=(0.90, 0.88 if mode == "QR" else 0.78),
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

            btn_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
            ok_b = xp_button("ยืนยันรับเงินแล้ว", bg=C_XP_GREEN, fg=C_WHITE, font_size=14)
            ok_b.bind(on_release=confirm_pay)
            cancel_b = xp_button("ยกเลิก", bg=C_DANGER, fg=C_WHITE, font_size=13, size_hint_x=0.38)
            cancel_b.bind(on_release=pop.dismiss)
            btn_row.add_widget(ok_b)
            btn_row.add_widget(cancel_b)
            content.add_widget(btn_row)
            pop.open()
        except Exception as e:
            self.hero_title_lbl.text = "QR/Checkout Error"
            self.hero_sub_lbl.text = str(e)
            traceback.print_exc()

    def _share_image_android(self, img_path: str):
        if platform != "android":
            return False
        try:
            from jnius import autoclass
            Intent = autoclass("android.content.Intent")
            Uri = autoclass("android.net.Uri")
            File = autoclass("java.io.File")
            StrictMode = autoclass("android.os.StrictMode")
            VmPolicyBuilder = autoclass("android.os.StrictMode$VmPolicy$Builder")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")

            StrictMode.setVmPolicy(VmPolicyBuilder().build())
            intent = Intent(Intent.ACTION_SEND)
            intent.setType("image/png")
            intent.putExtra(Intent.EXTRA_STREAM, Uri.fromFile(File(img_path)))
            chooser = Intent.createChooser(intent, "แชร์ใบเสร็จรับเงิน")
            PythonActivity.mActivity.startActivity(chooser)
            return True
        except Exception as e:
            print("Share image error:", e)
            return False

    def show_receipt_popup(self, rc_no, items_snap, subtotal, disc, grand, method, cash, change, mem_phone, mem_name, used_pts, earned_pts, new_pts):
        store = self.db.get_setting("store_name", "XP MOBILE POS STORE")
        lines = [
            f"=== {store} ===",
            f"ใบเสร็จ: {rc_no}",
            f"วันที่: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}",
            "-" * 34,
        ]
        for sku, it in items_snap.items():
            lines.append(f"{it['qty']}x {it['name']} = {it['price']*it['qty']:,.2f} ฿")
        pre_vat = grand / (1 + VAT_RATE)
        lines.extend([
            "-" * 34,
            f"รวม: {subtotal:,.2f} | ส่วนลด: -{disc:,.2f}",
            f"ก่อน VAT: {pre_vat:,.2f} | VAT 7%: {grand - pre_vat:,.2f}",
            f"ยอดสุทธิ: {grand:,.2f} บาท ({method})",
            f"รับเงิน: {cash:,.2f} | ทอน: {change:,.2f} บาท",
        ])
        if mem_phone:
            lines.append(f"สมาชิก: {mem_name} (-{used_pts} / +{earned_pts} / คงเหลือ {new_pts} แต้ม)")

        box = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
        apply_bg(box, C_BG_MAIN)
        status_lbl = Label(text="บันทึกยอดขายและตัดสต็อกเรียบร้อย", font_size=dp(12), color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(22))
        txt = TextInput(text="\n".join(lines), readonly=True, font_size=dp(13), background_color=C_WHITE, foreground_color=C_BLACK)
        box.add_widget(status_lbl)
        box.add_widget(txt)

        def save_and_share(share=False):
            dl_dir = self._get_public_download_dir()
            out_png = os.path.join(dl_dir, f"{rc_no}.png")
            render_receipt_image(lines, out_png)
            status_lbl.text = f"บันทึกรูปสลิปแล้ว: {out_png}"
            if share:
                self._share_image_android(out_png)

        act_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        save_img_b = xp_button("บันทึกรูปสลิป", bg=C_XP_GREEN, fg=C_WHITE, font_size=12)
        save_img_b.bind(on_release=lambda *_: save_and_share(False))
        share_b = xp_button("แชร์สลิป", bg=C_XP_ORANGE, fg=C_WHITE, font_size=12)
        share_b.bind(on_release=lambda *_: save_and_share(True))
        close_b = xp_button("ปิด", bg=C_XP_BLUE, fg=C_WHITE, font_size=12, size_hint_x=0.5)

        pop = Popup(title="ใบเสร็จรับเงิน", content=box, size_hint=(0.90, 0.84))
        close_b.bind(on_release=pop.dismiss)
        act_row.add_widget(save_img_b)
        act_row.add_widget(share_b)
        act_row.add_widget(close_b)
        box.add_widget(act_row)
        pop.open()

    def _build_stock_screen(self):
        scr = Screen(name="stock")
        self.stock_root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(6))

        self.stock_left_col = BoxLayout(orientation="vertical", spacing=dp(4))
        self.stock_cam_holder = BoxLayout(size_hint_y=None, height=0)

        sku_row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(4))
        self.st_sku_in = xp_input(hint="รหัสบาร์โค้ด", font_size=14)
        st_scan_b = xp_button("สแกน", bg=C_XP_ORANGE, fg=C_WHITE, font_size=13, size_hint_x=None, width=dp(68))
        st_scan_b.bind(on_release=lambda *_: self.open_big_scanner_popup("stock"))
        sku_row.add_widget(self.st_sku_in)
        sku_row.add_widget(st_scan_b)

        self.st_name_in = xp_input(hint="ชื่อสินค้า เช่น น้ำดื่ม 600 มล.", font_size=14, size_hint_y=None, height=dp(38))

        num_row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(4))
        self.st_price_in = xp_input(hint="ราคาขาย (฿)", font_size=13)
        self.st_cost_in = xp_input(hint="ราคาทุน (฿)", font_size=13)
        self.st_stock_in = xp_input(hint="จำนวนสต็อก", font_size=13)
        num_row.add_widget(self.st_price_in)
        num_row.add_widget(self.st_cost_in)
        num_row.add_widget(self.st_stock_in)

        self.stock_left_col.add_widget(sku_row)
        self.stock_left_col.add_widget(self.st_name_in)
        self.stock_left_col.add_widget(num_row)

        btn_row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(4))
        save_b = xp_button("บันทึกสินค้า", bg=C_XP_GREEN, fg=C_WHITE, font_size=12)
        save_b.bind(on_release=self.save_stock_item)
        del_b = xp_button("ลบตามรหัส", bg=C_DANGER, fg=C_WHITE, font_size=12, size_hint_x=0.45)
        del_b.bind(on_release=self.delete_stock_item)
        btn_row.add_widget(save_b)
        btn_row.add_widget(del_b)
        self.stock_left_col.add_widget(btn_row)

        csv_row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(4))
        exp_csv_b = xp_button("ส่งออก CSV", bg=C_XP_BLUE, fg=C_WHITE, font_size=11)
        exp_csv_b.bind(on_release=self.export_products_csv)
        imp_csv_b = xp_button("นำเข้า CSV", bg=C_XP_DARK_BLUE, fg=C_WHITE, font_size=11)
        imp_csv_b.bind(on_release=self.import_products_csv)
        csv_row.add_widget(exp_csv_b)
        csv_row.add_widget(imp_csv_b)
        self.stock_left_col.add_widget(csv_row)

        self.stock_root.add_widget(self.stock_left_col)

        self.stock_right_col = BoxLayout(orientation="vertical", spacing=dp(4))
        self.st_status_lbl = Label(
            text="คลังสินค้า (ราคาขาย / ราคาทุน / สต็อกคงเหลือ):",
            font_size=dp(12), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(24)
        )
        self.stock_right_col.add_widget(self.st_status_lbl)

        self.stock_display = TextInput(readonly=True, font_size=dp(12), background_color=C_WHITE, foreground_color=C_BLACK)
        self.stock_right_col.add_widget(self.stock_display)
        self.stock_root.add_widget(self.stock_right_col)

        scr.add_widget(self.stock_root)
        return scr

    def export_products_csv(self, *_):
        try:
            prods = self.db.get_all_products()
            dl_dir = self._get_public_download_dir()
            ts_path = os.path.join(dl_dir, f"products_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
            tpl_path = os.path.join(dl_dir, "products_import.csv")

            for path_out in (ts_path, tpl_path):
                with open(path_out, "w", newline="", encoding="utf-8-sig") as f:
                    writer = csv.writer(f)
                    writer.writerow(["SKU", "Name", "Price", "Cost", "Stock", "Detail"])
                    if prods:
                        for sku, name, detail, price, cost, stock in prods:
                            writer.writerow([sku, name, f"{price:.2f}", f"{cost:.2f}", stock, detail])
                    else:
                        writer.writerow(["8850000000001", "ตัวอย่างสินค้า A", "20.00", "12.00", "50", ""])

            self.st_status_lbl.text = f"ส่งออก CSV แล้ว ({len(prods)} รายการ) -> Download/products_import.csv"
        except Exception as e:
            self.st_status_lbl.text = f"ส่งออก CSV ล้มเหลว: {e}"

    def import_products_csv(self, *_):
        def do_import():
            try:
                dl_dir = self._get_public_download_dir()
                csv_path = os.path.join(dl_dir, "products_import.csv")
                if not os.path.exists(csv_path):
                    self.export_products_csv()
                    self.st_status_lbl.text = "สร้างไฟล์ต้นแบบ Download/products_import.csv ให้แล้ว กรอกข้อมูลแล้วกดนำเข้าอีกครั้ง"
                    return

                parsed_items = []
                with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
                    reader = csv.reader(f)
                    for row_idx, row in enumerate(reader):
                        if not row or len(row) < 3:
                            continue
                        sku = str(row[0]).strip()
                        name = str(row[1]).strip()
                        if row_idx == 0 and sku.lower() in ("sku", "barcode", "รหัส", "รหัสบาร์โค้ด"):
                            continue
                        if not sku or not name:
                            continue
                        try:
                            price = float(str(row[2]).replace(",", "").strip())
                        except ValueError:
                            continue
                        try:
                            cost = float(str(row[3]).replace(",", "").strip()) if len(row) > 3 and str(row[3]).strip() else 0.0
                        except ValueError:
                            cost = 0.0
                        try:
                            stock = int(float(str(row[4]).replace(",", "").strip())) if len(row) > 4 and str(row[4]).strip() else 0
                        except ValueError:
                            stock = 0
                        detail = str(row[5]).strip() if len(row) > 5 else ""
                        parsed_items.append((sku, name, detail, price, cost, stock))

                if not parsed_items:
                    self.st_status_lbl.text = "ไม่พบข้อมูลสินค้าที่ถูกต้องใน Download/products_import.csv"
                    return

                cnt = self.db.bulk_upsert_products(parsed_items)
                self.refresh_stock_list()
                self.st_status_lbl.text = f"นำเข้าและอัปเดตสินค้าสำเร็จ {cnt} รายการ จาก products_import.csv!"
            except Exception as e:
                self.st_status_lbl.text = f"นำเข้า CSV ล้มเหลว: {e}"

        self._verify_admin_pin("นำเข้า/อัปเดตสินค้าจาก Download/products_import.csv", do_import)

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

    def _build_member_screen(self):
        scr = Screen(name="members")
        layout = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))

        self.m_phone_in = xp_input(hint="เบอร์โทรศัพท์ 10 หลัก", size_hint_y=None, height=dp(40))
        self.m_name_in = xp_input(hint="ชื่อสมาชิก", size_hint_y=None, height=dp(40))
        self.m_pts_in = xp_input(hint="แต้มสะสม เช่น 0", size_hint_y=None, height=dp(40))
        layout.add_widget(self.m_phone_in)
        layout.add_widget(self.m_name_in)
        layout.add_widget(self.m_pts_in)

        save_b = xp_button("บันทึกข้อมูลสมาชิก", bg=C_XP_GREEN, fg=C_WHITE, size_hint_y=None, height=dp(42))
        save_b.bind(on_release=self.save_member_item)
        layout.add_widget(save_b)

        self.m_status_lbl = Label(text="รายชื่อสมาชิกทั้งหมด:", font_size=dp(13), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(24))
        layout.add_widget(self.m_status_lbl)

        self.member_display = TextInput(readonly=True, font_size=dp(13), background_color=C_WHITE, foreground_color=C_BLACK)
        layout.add_widget(self.member_display)

        scr.add_widget(layout)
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
        lines = [f"{m[0]} | {m[1]} | {m[2]} แต้ม (ลด {m[2]/POINTS_PER_DISCOUNT_BAHT:,.0f} ฿)" for m in mems]
        self.member_display.text = "\n".join(lines) if lines else "ยังไม่มีรายชื่อสมาชิก"

    def _build_report_screen(self):
        scr = Screen(name="report")
        layout = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(4))

        set_row1 = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(4))
        self.rep_store_in = xp_input(hint="ชื่อร้านค้า", font_size=13)
        self.rep_store_in.text = self.db.get_setting("store_name", "XP MOBILE POS STORE")
        self.rep_pin_in = xp_input(hint="PIN", password=True, font_size=13, size_hint_x=None, width=dp(68))
        self.rep_pin_in.text = self.db.get_setting("admin_pin", "1234")
        set_row1.add_widget(self.rep_store_in)
        set_row1.add_widget(self.rep_pin_in)
        layout.add_widget(set_row1)

        set_row2 = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(4))
        self.rep_pp_in = xp_input(hint="เบอร์พร้อมเพย์ / เลขผู้เสียภาษี", font_size=13)
        self.rep_pp_in.text = self.db.get_setting("promptpay_id", "0812345678")
        save_set_b = xp_button("บันทึกตั้งค่า", bg=C_XP_BLUE, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(96))
        save_set_b.bind(on_release=self.save_settings)
        set_row2.add_widget(self.rep_pp_in)
        set_row2.add_widget(save_set_b)
        layout.add_widget(set_row2)

        filter_row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(3))
        self.per_today_b = xp_button("วันนี้", bg=C_XP_ORANGE, fg=C_WHITE, font_size=11)
        self.per_today_b.bind(on_release=lambda *_: self._set_report_period("today"))
        self.per_month_b = xp_button("เดือนนี้", bg=C_XP_DARK_BLUE, fg=C_WHITE, font_size=11)
        self.per_month_b.bind(on_release=lambda *_: self._set_report_period("month"))
        self.per_all_b = xp_button("ทั้งหมด", bg=C_XP_DARK_BLUE, fg=C_WHITE, font_size=11)
        self.per_all_b.bind(on_release=lambda *_: self._set_report_period("all"))

        self.rep_mode_bills_b = xp_button("รายบิล", bg=C_XP_GREEN, fg=C_WHITE, font_size=11)
        self.rep_mode_bills_b.bind(on_release=lambda *_: self._set_report_mode("bills"))
        self.rep_mode_prod_b = xp_button("รายสินค้า", bg=C_XP_BLUE, fg=C_WHITE, font_size=11)
        self.rep_mode_prod_b.bind(on_release=lambda *_: self._set_report_mode("products"))

        filter_row.add_widget(self.per_today_b)
        filter_row.add_widget(self.per_month_b)
        filter_row.add_widget(self.per_all_b)
        filter_row.add_widget(self.rep_mode_bills_b)
        filter_row.add_widget(self.rep_mode_prod_b)
        layout.add_widget(filter_row)

        tool_row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(3))
        void_b = xp_button("ยกเลิกบิล", bg=C_DANGER, fg=C_WHITE, font_size=11)
        void_b.bind(on_release=self.open_void_bill_popup)
        csv_b = xp_button("CSV", bg=C_XP_GREEN, fg=C_WHITE, font_size=11)
        csv_b.bind(on_release=self.export_csv)
        bak_b = xp_button("สำรอง DB", bg=C_XP_BLUE, fg=C_WHITE, font_size=11)
        bak_b.bind(on_release=self.backup_database)
        res_b = xp_button("กู้คืน DB", bg=C_XP_ORANGE, fg=C_WHITE, font_size=11)
        res_b.bind(on_release=self.restore_database)
        tool_row.add_widget(void_b)
        tool_row.add_widget(csv_b)
        tool_row.add_widget(bak_b)
        tool_row.add_widget(res_b)
        layout.add_widget(tool_row)

        self.rep_summary_lbl = Label(
            text="ยอดขายรวม: 0.00 ฿ | กำไรสุทธิ: 0.00 ฿",
            font_size=dp(12), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(24)
        )
        layout.add_widget(self.rep_summary_lbl)

        self.sales_display = TextInput(readonly=True, font_size=dp(12), background_color=C_WHITE, foreground_color=C_BLACK)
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
        sname = self.rep_store_in.text.strip() or "XP MOBILE POS STORE"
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
        self.rep_summary_lbl.text = f"บันทึกตั้งค่าแล้ว ({sname} | PP: {pp})"

    def open_void_bill_popup(self, *_):
        def show_void_dialog():
            box = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
            apply_bg(box, C_BG_MAIN)
            box.add_widget(Label(text="กรอกเลขที่ใบเสร็จที่ต้องการยกเลิก (Void):\n(ระบบจะคืนสต็อกและปรับแต้มสมาชิกกลับอัตโนมัติ)", font_size=dp(12), color=C_BLACK, size_hint_y=None, height=dp(44)))
            rc_in = xp_input(hint="เช่น RC-261217-12345", font_size=15, size_hint_y=None, height=dp(42))
            box.add_widget(rc_in)

            pop = Popup(title="ยกเลิกบิล (Void Bill)", content=box, size_hint=(0.86, 0.42))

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

            row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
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
            dl_dir = self._get_public_download_dir()
            bak_path = os.path.join(dl_dir, f"smartpos_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
            self.db.conn.commit()
            self._copy_binary_file(self.db.db_path, bak_path)
            latest_path = os.path.join(dl_dir, "smartpos_backup_latest.db")
            self._copy_binary_file(self.db.db_path, latest_path)
            self.rep_summary_lbl.text = f"สำรองข้อมูลแล้ว: {os.path.basename(bak_path)}"
        except Exception as e:
            self.rep_summary_lbl.text = f"สำรองข้อมูลล้มเหลว: {e}"

    def restore_database(self, *_):
        def do_restore():
            try:
                dl_dir = self._get_public_download_dir()
                latest_path = os.path.join(dl_dir, "smartpos_backup_latest.db")
                if not os.path.exists(latest_path):
                    self.rep_summary_lbl.text = "ไม่พบไฟล์ smartpos_backup_latest.db ในโฟลเดอร์ Download"
                    return
                self.db.conn.close()
                self._copy_binary_file(latest_path, self.db.db_path)
                self.db = MobilePOSDatabase(self.user_data_dir)
                self.refresh_stock_list()
                self.refresh_member_list()
                self.refresh_sales_list()
                self.rep_summary_lbl.text = "กู้คืนฐานข้อมูลจาก smartpos_backup_latest.db สำเร็จ!"
            except Exception as e:
                self.rep_summary_lbl.text = f"กู้คืนล้มเหลว: {e}"

        self._verify_admin_pin("กู้คืนฐานข้อมูลทับข้อมูลปัจจุบัน", do_restore)

    def export_csv(self, *_):
        rows = self.db.get_detailed_sales_rows(self.report_period)
        if not rows:
            self.rep_summary_lbl.text = "ยังไม่มีข้อมูลยอดขายในช่วงเวลานี้"
            return
        dl_dir = self._get_public_download_dir()
        out_path = os.path.join(dl_dir, f"sales_{self.report_period}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
        with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(["Receipt", "Date", "Status", "Member", "Method", "SKU", "ProductName", "UnitPrice", "UnitCost", "Qty", "LineTotal", "BillDiscount", "BillGrandTotal"])
            writer.writerows(rows)
        self.rep_summary_lbl.text = f"บันทึก CSV แล้ว: {os.path.basename(out_path)}"

    def refresh_sales_list(self):
        b_cnt, t_qty, t_rev, t_cost, profit = self.db.get_period_profit_stats(self.report_period)
        p_label = {"today": "วันนี้", "month": "เดือนนี้", "all": "ทั้งหมด"}.get(self.report_period, "ทั้งหมด")
        self.rep_summary_lbl.text = f"[{p_label}] {b_cnt} บิล ({t_qty} ชิ้น) | ขาย {t_rev:,.2f} ฿ | กำไร {profit:,.2f} ฿"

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
                lines.append(f"{idx}. {name} [{sku}]")
                lines.append(f"    ขาย: {p_qty} ชิ้น | ยอดขาย: {p_rev:,.2f} ฿ | กำไร: {p_prof:,.2f} ฿")
            self.sales_display.text = "\n".join(lines)
        else:
            lines = []
            for r in rows:
                rc_no, dt_str, mem_ph, t_items, disc, grand, pay_m, status = r
                void_tag = " [ยกเลิกแล้ว/VOID]" if status == "VOIDED" else ""
                mem_tag = f" | สมาชิก: {mem_ph}" if mem_ph else ""
                disc_tag = f" (ลด -{disc:,.2f})" if disc > 0 else ""
                lines.append(f"[{rc_no}]{void_tag} {dt_str[5:16]} | {pay_m}{mem_tag}")
                items = self.db.get_sale_items(rc_no)
                if items:
                    for sku, name, price, cost, qty, l_tot in items:
                        lines.append(f"   • {name} x{qty} (@{price:,.2f}) = {l_tot:,.2f} ฿")
                else:
                    lines.append(f"   • (บิลเก่า: จำนวน {t_items} ชิ้น)")
                lines.append(f"   ยอดสุทธิ: {grand:,.2f} ฿{disc_tag}")
                lines.append("-" * 38)
            self.sales_display.text = "\n".join(lines)


if __name__ == "__main__":
    SmartPOSMobileApp().run()