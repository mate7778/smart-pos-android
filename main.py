import os
import csv
import sqlite3
import time
import traceback
from datetime import datetime
import qrcode
from PIL import Image as PILImage

from kivy.app import App
from kivy.core.text import LabelBase
from kivy.config import Config
if os.path.exists("tahoma.ttf"):
    Config.set("kivy", "default_font", ["Tahoma", "tahoma.ttf", "tahoma.ttf", "tahoma.ttf", "tahoma.ttf"])
    LabelBase.register(name="Roboto", fn_regular="tahoma.ttf", fn_bold="tahoma.ttf")

from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle
from kivy.graphics.texture import Texture
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.camera import Camera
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


def create_qr_texture(payload: str, size=320) -> Texture:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=3,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    pil_img = qr.make_image(fill_color="black", back_color="white").convert("RGBA")
    pil_img = pil_img.resize((size, size), PILImage.NEAREST)
    pil_img = pil_img.transpose(PILImage.FLIP_TOP_BOTTOM)

    tex = Texture.create(size=(size, size), colorfmt="rgba")
    tex.blit_buffer(pil_img.tobytes(), colorfmt="rgba", bufferfmt="ubyte")
    return tex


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

def _decode_ean13_row(bits_str: str) -> str:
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
                chunk = left_bits[i*7:(i+1)*7]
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
                    chunk = right_bits[i*7:(i+1)*7]
                    if chunk in EAN_R:
                        digits += EAN_R[chunk]
                    else:
                        ok = False
                        break
                if ok:
                    full = first_d + digits
                    s = sum(int(full[i]) * (1 if i % 2 == 0 else 3) for i in range(12))
                    chk = (10 - (s % 10)) % 10
                    if chk == int(full[12]):
                        return full
        idx = bits_str.find("101", idx + 1)
    return ""

def decode_barcode_pil(pil_gray: PILImage.Image) -> str:
    w, h = pil_gray.size
    for ratio in (0.5, 0.4, 0.6, 0.3, 0.7):
        y = int(h * ratio)
        row = [pil_gray.getpixel((x, y)) for x in range(w)]
        if not row:
            continue
        mn, mx = min(row), max(row)
        if mx - mn < 35:
            continue
        thresh = (mn + mx) / 2.0
        raw_bits = ["1" if v < thresh else "0" for v in row]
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
        if len(runs) < 59:
            continue
        for start in range(len(runs) - 58):
            if runs[start][0] == "1":
                mod_w = (runs[start][1] + runs[start+1][1] + runs[start+2][1]) / 3.0
                if mod_w >= 1.0:
                    norm = "".join(c * max(1, min(4, round(n / mod_w))) for c, n in runs[start:start+59])
                    res = _decode_ean13_row(norm)
                    if res:
                        return res
    return ""

class MobilePOSDatabase:
    def __init__(self, data_dir: str):
        os.makedirs(data_dir, exist_ok=True)
        self.db_path = os.path.join(data_dir, "smartpos_mobile.db")
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.create_tables()

    def create_tables(self):
        cur = self.conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS products (
                sku TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                detail TEXT DEFAULT '',
                price REAL NOT NULL
            )
        """)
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
                change_amount REAL NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('promptpay_id', '0812345678')")
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('store_name', 'XP MOBILE POS STORE')")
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

    def add_or_update_product(self, sku, name, detail, price):
        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO products (sku, name, detail, price) VALUES (?, ?, ?, ?)
            ON CONFLICT(sku) DO UPDATE SET name=excluded.name, detail=excluded.detail, price=excluded.price
        """, (str(sku), str(name), str(detail), float(price)))
        self.conn.commit()

    def get_product(self, sku):
        cur = self.conn.cursor()
        cur.execute("SELECT sku, name, detail, price FROM products WHERE sku = ?", (str(sku),))
        return cur.fetchone()

    def delete_product(self, sku):
        cur = self.conn.cursor()
        cur.execute("DELETE FROM products WHERE sku = ?", (str(sku),))
        self.conn.commit()

    def get_all_products(self):
        cur = self.conn.cursor()
        cur.execute("SELECT sku, name, detail, price FROM products ORDER BY sku ASC")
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

    def save_sale(self, receipt_no, mem_phone, total_items, disc, grand_total, method, cash, change):
        cur = self.conn.cursor()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute("""
            INSERT INTO sales_history
            (receipt_no, created_at, member_phone, total_items, discount_amount,
             grand_total, payment_method, cash_received, change_amount)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (receipt_no, now_str, mem_phone, int(total_items), float(disc),
              float(grand_total), method, float(cash), float(change)))
        self.conn.commit()

    def get_all_sales(self):
        cur = self.conn.cursor()
        cur.execute("""
            SELECT receipt_no, created_at, member_phone, total_items, discount_amount, grand_total, payment_method
            FROM sales_history ORDER BY sale_id DESC
        """)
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
        self.active_member = None
        self.redeemed_points = 0
        self.last_scan_code = ""
        self.last_scan_time = 0.0
        self.receipt_counter = int(time.time()) % 100000
        self.cam_enabled = False
        self.scan_target_mode = "pos"

        if platform == "android":
            try:
                from android.permissions import Permission, request_permissions
                from android import activity
                request_permissions([
                    Permission.CAMERA,
                    Permission.WRITE_EXTERNAL_STORAGE,
                    Permission.READ_EXTERNAL_STORAGE,
                ])
                activity.bind(on_activity_result=self._on_android_activity_result)
            except Exception as e:
                print("Android init error:", e)

        root = BoxLayout(orientation="vertical")
        apply_bg(root, C_BG_MAIN)

        header = BoxLayout(size_hint_y=None, height=dp(44), padding=[dp(10), dp(4)], spacing=dp(6))
        apply_bg(header, C_XP_BLUE)
        header.add_widget(Label(
            text="Smart POS 2001 (Mobile)",
            font_size=dp(15), bold=True, color=C_WHITE, halign="left", valign="middle"
        ))
        self.cam_toggle_btn = xp_button("กล้องสด", bg=C_XP_GREEN, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(82))
        self.cam_toggle_btn.bind(on_release=self.toggle_camera)
        header.add_widget(self.cam_toggle_btn)
        root.add_widget(header)

        self.camera_widget = Camera(resolution=(640, 480), play=False)

        self.sm = ScreenManager()
        self.sm.add_widget(self._build_pos_screen())
        self.sm.add_widget(self._build_stock_screen())
        self.sm.add_widget(self._build_member_screen())
        self.sm.add_widget(self._build_report_screen())
        root.add_widget(self.sm)

        self.pos_cam_holder.add_widget(self.camera_widget)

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

        Clock.schedule_interval(self._scan_camera_frame, 0.25)
        self.refresh_cart_ui()
        self.refresh_stock_list()
        self.refresh_member_list()
        self.refresh_sales_list()
        return root

    def launch_native_scanner(self, target="pos"):
        self.scan_target_mode = target
        if not self.cam_enabled:
            self.toggle_camera()
        msg = "เปิดกล้องสแกนในแอปแล้ว วางบาร์โค้ดให้พาดขวางตรงกลางจอ"
        if target == "stock":
            self.st_status_lbl.text = msg
        else:
            self.hero_sub_lbl.text = msg

    def _on_android_activity_result(self, requestCode, resultCode, intent):
        if requestCode == 1001 and resultCode == -1 and intent is not None:
            try:
                code = intent.getStringExtra("SCAN_RESULT")
                if code:
                    code = str(code).strip()
                    Clock.schedule_once(lambda dt: self._handle_scanned_result(code), 0)
            except Exception as e:
                print("Scan result error:", e)

    def _handle_scanned_result(self, code):
        if self.scan_target_mode == "stock":
            self.st_sku_in.text = code
            existing = self.db.get_product(code)
            if existing:
                self.st_name_in.text = existing[1]
                self.st_price_in.text = f"{existing[3]:.2f}"
                self.st_status_lbl.text = f"พบรหัสเดิม: {code} (แก้ไขได้เลย)"
            else:
                self.st_status_lbl.text = f"สแกนรหัสใหม่สำเร็จ: {code}"
        else:
            self.process_barcode(code)

    def on_window_resize(self, win, size):
        w, h = size
        is_landscape = w > h

        if is_landscape:
            self.pos_root.orientation = "horizontal"
            self.pos_left_col.size_hint = (0.44, 1)
            self.pos_right_col.size_hint = (0.56, 1)
            self.pos_top_box.orientation = "vertical"
            self.pos_top_box.size_hint = (1, 1)
            self.pos_cam_holder.size_hint = (1, 0.55)
            self.pos_hero_box.size_hint = (1, 0.45)
        else:
            self.pos_root.orientation = "vertical"
            self.pos_left_col.size_hint = (1, None)
            self.pos_left_col.height = dp(238)
            self.pos_right_col.size_hint = (1, 1)
            self.pos_top_box.orientation = "horizontal"
            self.pos_top_box.size_hint = (1, None)
            self.pos_top_box.height = dp(115)
            self.pos_cam_holder.size_hint = (0.40, 1)
            self.pos_hero_box.size_hint = (0.60, 1)

        if is_landscape:
            self.stock_root.orientation = "horizontal"
            self.stock_left_col.size_hint = (0.48, 1)
            self.stock_right_col.size_hint = (0.52, 1)
            self.stock_top_box.size_hint = (1, 1)
        else:
            self.stock_root.orientation = "vertical"
            self.stock_left_col.size_hint = (1, None)
            self.stock_left_col.height = dp(185)
            self.stock_right_col.size_hint = (1, 1)
            self.stock_top_box.size_hint = (1, None)
            self.stock_top_box.height = dp(132)

    def _attach_camera_to(self, holder):
        if self.camera_widget.parent:
            self.camera_widget.parent.remove_widget(self.camera_widget)
        holder.add_widget(self.camera_widget)

    def switch_screen(self, screen_name):
        self.sm.current = screen_name
        for name, btn in self.nav_buttons.items():
            btn.background_color = C_XP_GREEN if name == screen_name else C_XP_BLUE
        if screen_name == "pos":
            self._attach_camera_to(self.pos_cam_holder)
        elif screen_name == "stock":
            self._attach_camera_to(self.stock_cam_holder)
            self.refresh_stock_list()
        elif screen_name == "members":
            self.refresh_member_list()
        elif screen_name == "report":
            self.refresh_sales_list()

    def toggle_camera(self, *_):
        self.cam_enabled = not self.cam_enabled
        try:
            self.camera_widget.play = self.cam_enabled
            if self.cam_enabled:
                self.cam_toggle_btn.text = "ปิดกล้อง"
                self.cam_toggle_btn.background_color = C_DANGER
                self.hero_sub_lbl.text = "เปิดกล้องสดแล้ว หรือกดปุ่ม 'สแกน' เพื่อโฟกัสบาร์โค้ด"
                self.st_status_lbl.text = "เปิดกล้องสดแล้ว หรือกดปุ่ม 'สแกน' ด้านล่าง"
            else:
                self.cam_toggle_btn.text = "กล้องสด"
                self.cam_toggle_btn.background_color = C_XP_GREEN
                self.hero_sub_lbl.text = "กดปุ่ม 'สแกน' หรือกรอกรหัสบาร์โค้ด"
                self.st_status_lbl.text = "กดปุ่ม 'สแกนบาร์โค้ด' หรือพิมพ์รหัสสินค้า"
        except Exception as e:
            self.hero_sub_lbl.text = f"กล้องไม่พร้อม: {e}"

    def _scan_camera_frame(self, dt):
        if not self.cam_enabled:
            return
        tex = getattr(self.camera_widget, "texture", None)
        if tex is None:
            return
        try:
            w, h = tex.size
            pil_img = PILImage.frombytes("RGBA", (w, h), tex.pixels).convert("L")
            code = ""
            if HAS_ZBAR:
                decoded = zbar_decode(pil_img) or zbar_decode(pil_img.rotate(90, expand=True))
                if decoded:
                    code = decoded[0].data.decode("utf-8", errors="ignore").strip()
            if not code:
                code = decode_barcode_pil(pil_img) or decode_barcode_pil(pil_img.rotate(90, expand=True))

            if code:
                now_t = time.time()
                if code != self.last_scan_code or (now_t - self.last_scan_time) > 2.0:
                    self.last_scan_code = code
                    self.last_scan_time = now_t
                    self.scan_target_mode = "stock" if self.sm.current == "stock" else "pos"
                    self._handle_scanned_result(code)
        except Exception:
            pass

    def _build_pos_screen(self):
        scr = Screen(name="pos")
        self.pos_root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(6))

        self.pos_left_col = BoxLayout(orientation="vertical", spacing=dp(4))

        self.pos_top_box = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(115), spacing=dp(6))
        self.pos_cam_holder = BoxLayout(size_hint_x=0.40)
        apply_bg(self.pos_cam_holder, C_BLACK)
        self.pos_top_box.add_widget(self.pos_cam_holder)

        self.pos_hero_box = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(2))
        apply_bg(self.pos_hero_box, C_WHITE)
        self.hero_title_lbl = Label(
            text="พร้อมสแกนสินค้า...", font_size=dp(15), bold=True, color=C_XP_DARK_BLUE,
            halign="left", valign="middle"
        )
        self.hero_title_lbl.bind(size=self.hero_title_lbl.setter("text_size"))
        self.hero_sub_lbl = Label(
            text="กดปุ่ม 'สแกน' หรือกรอกบาร์โค้ด", font_size=dp(11), color=(0.3, 0.3, 0.3, 1),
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
        self.pos_top_box.add_widget(self.pos_hero_box)
        self.pos_left_col.add_widget(self.pos_top_box)

        scan_row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(4))
        self.pos_sku_in = xp_input(hint="รหัสบาร์โค้ด เช่น 8850123456789", font_size=14)
        self.pos_sku_in.bind(on_text_validate=self.on_manual_scan)
        cam_scan_btn = xp_button("สแกน", bg=C_XP_ORANGE, fg=C_WHITE, font_size=13, size_hint_x=None, width=dp(64))
        cam_scan_btn.bind(on_release=lambda *_: self.launch_native_scanner("pos"))
        add_btn = xp_button("เพิ่ม", bg=C_XP_BLUE, fg=C_WHITE, font_size=13, size_hint_x=None, width=dp(60))
        add_btn.bind(on_release=self.on_manual_scan)
        scan_row.add_widget(self.pos_sku_in)
        scan_row.add_widget(cam_scan_btn)
        scan_row.add_widget(add_btn)
        self.pos_left_col.add_widget(scan_row)

        mem_row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(4))
        self.pos_mem_in = xp_input(hint="เบอร์สมาชิก 10 หลัก", font_size=13)
        mem_btn = xp_button("สมาชิก", bg=C_XP_BLUE, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(64))
        mem_btn.bind(on_release=self.lookup_member)
        redeem_btn = xp_button("ใช้แต้มลด", bg=C_XP_GREEN, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(76))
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
        cash_btn = xp_button("เงินสด (Cash)", bg=C_XP_GREEN, fg=C_WHITE, font_size=13)
        cash_btn.bind(on_release=lambda *_: self.open_checkout_popup("CASH"))
        qr_btn = xp_button("QR พร้อมเพย์", bg=C_XP_ORANGE, fg=C_WHITE, font_size=13)
        qr_btn.bind(on_release=lambda *_: self.open_checkout_popup("QR"))
        clr_btn = xp_button("ล้างบิล", bg=C_DANGER, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(68))
        clr_btn.bind(on_release=lambda *_: self.clear_cart())
        act_row.add_widget(cash_btn)
        act_row.add_widget(qr_btn)
        act_row.add_widget(clr_btn)
        self.pos_right_col.add_widget(act_row)

        self.pos_root.add_widget(self.pos_right_col)
        scr.add_widget(self.pos_root)
        return scr

    def on_manual_scan(self, *_):
        code = self.pos_sku_in.text.strip()
        self.pos_sku_in.text = ""
        if code:
            self.process_barcode(code)

    def process_barcode(self, code):
        prod = self.db.get_product(code)
        if not prod:
            self.hero_title_lbl.text = f"ไม่พบรหัส: {code}"
            self.hero_sub_lbl.text = "ไปแท็บ '2. คลังสินค้า' เพื่อเพิ่มสินค้านี้"
            self.hero_price_lbl.text = "0.00 บาท"
            return
        sku, name, detail, price = prod
        if sku in self.cart:
            self.cart[sku]["qty"] += 1
        else:
            self.cart[sku] = {"name": name, "detail": detail, "price": float(price), "qty": 1}
        qty = self.cart[sku]["qty"]
        self.hero_title_lbl.text = f"{name} (x{qty})"
        self.hero_sub_lbl.text = f"SKU: {sku} | @{price:,.2f} บาท"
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
        self.hero_sub_lbl.text = "กดปุ่ม 'สแกน' หรือกรอกรหัสสินค้า"
        self.hero_price_lbl.text = "0.00 บาท"
        self.refresh_cart_ui()

    def open_checkout_popup(self, mode="CASH"):
        try:
            subtotal, qty, disc, grand = self.get_totals()
            if qty <= 0 and grand <= 0:
                self.hero_sub_lbl.text = "กรุณาเพิ่มสินค้าลงตะกร้าก่อนชำระเงิน"
                return

            content = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(6))
            apply_bg(content, C_BG_MAIN)

            content.add_widget(Label(
                text=f"ยอดสุทธิ: {grand:,.2f} บาท", font_size=dp(20), bold=True,
                color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(36)
            ))

            if mode == "QR":
                pp_id = self.db.get_setting("promptpay_id", "0812345678")
                payload = generate_promptpay_payload(pp_id, grand)
                qr_tex = create_qr_texture(payload, size=340)
                qr_img = Image(texture=qr_tex, size_hint=(1, 1))
                content.add_widget(qr_img)
                content.add_widget(Label(
                    text=f"PromptPay: {pp_id} | สแกนจ่ายได้ทุกธนาคาร",
                    font_size=dp(13), bold=True, color=C_BLACK, size_hint_y=None, height=dp(26)
                ))
                cash_in = None
            else:
                content.add_widget(Label(
                    text="รับเงินสดมา (เว้นว่าง = จ่ายพอดี):", font_size=dp(14), color=C_BLACK,
                    size_hint_y=None, height=dp(26)
                ))
                cash_in = xp_input(hint=f"{grand:.2f}", font_size=18, size_hint_y=None, height=dp(44))
                content.add_widget(cash_in)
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
                title="ชำระเงิน (Checkout)",
                content=content,
                size_hint=(0.88, 0.85),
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

                self.db.save_sale(rc_no, mem_phone, qty, disc, grand, pay_label, cash_val, change_val)
                items_snap = dict(self.cart)
                pop.dismiss()
                self.clear_cart()
                self.show_receipt_popup(rc_no, items_snap, subtotal, disc, grand, pay_label, cash_val, change_val, mem_phone, mem_name, used_pts, earned_pts, new_pts)

            btn_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
            ok_b = xp_button("ยืนยันชำระเงิน", bg=C_XP_GREEN, fg=C_WHITE, font_size=14)
            ok_b.bind(on_release=confirm_pay)
            cancel_b = xp_button("ยกเลิก", bg=C_DANGER, fg=C_WHITE, font_size=13, size_hint_x=0.4)
            cancel_b.bind(on_release=pop.dismiss)
            btn_row.add_widget(ok_b)
            btn_row.add_widget(cancel_b)
            content.add_widget(btn_row)
            pop.open()
        except Exception as e:
            self.hero_title_lbl.text = "QR/Checkout Error"
            self.hero_sub_lbl.text = str(e)
            traceback.print_exc()

    def show_receipt_popup(self, rc_no, items_snap, subtotal, disc, grand, method, cash, change, mem_phone, mem_name, used_pts, earned_pts, new_pts):
        store = self.db.get_setting("store_name", "XP MOBILE POS STORE")
        lines = [
            f"=== {store} ===",
            f"ใบเสร็จ: {rc_no}",
            f"วันที่: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}",
            "-" * 32,
        ]
        for sku, it in items_snap.items():
            lines.append(f"{it['qty']}x {it['name']} = {it['price']*it['qty']:,.2f}")
        pre_vat = grand / (1 + VAT_RATE)
        lines.extend([
            "-" * 32,
            f"รวม: {subtotal:,.2f} | ส่วนลด: -{disc:,.2f}",
            f"ก่อน VAT: {pre_vat:,.2f} | VAT 7%: {grand - pre_vat:,.2f}",
            f"ยอดสุทธิ: {grand:,.2f} บาท ({method})",
            f"รับเงิน: {cash:,.2f} | ทอน: {change:,.2f} บาท",
        ])
        if mem_phone:
            lines.append(f"สมาชิก: {mem_name} (ใช้ -{used_pts} / ได้ +{earned_pts} / คงเหลือ {new_pts} แต้ม)")

        box = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(6))
        apply_bg(box, C_BG_MAIN)
        txt = TextInput(text="\n".join(lines), readonly=True, font_size=dp(13), background_color=C_WHITE, foreground_color=C_BLACK)
        box.add_widget(txt)
        close_b = xp_button("ตกลง (OK)", bg=C_XP_BLUE, fg=C_WHITE, size_hint_y=None, height=dp(42))
        pop = Popup(title="ใบเสร็จรับเงิน", content=box, size_hint=(0.88, 0.80))
        close_b.bind(on_release=pop.dismiss)
        box.add_widget(close_b)
        pop.open()

    def _build_stock_screen(self):
        scr = Screen(name="stock")
        self.stock_root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(6))

        self.stock_left_col = BoxLayout(orientation="vertical", spacing=dp(4))
        self.stock_top_box = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(132), spacing=dp(6))
        self.stock_cam_holder = BoxLayout(size_hint_x=0.38)
        apply_bg(self.stock_cam_holder, C_BLACK)
        self.stock_top_box.add_widget(self.stock_cam_holder)

        inputs_col = BoxLayout(orientation="vertical", spacing=dp(4))
        sku_row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
        self.st_sku_in = xp_input(hint="รหัสบาร์โค้ด", font_size=14)
        st_scan_b = xp_button("สแกน", bg=C_XP_ORANGE, fg=C_WHITE, font_size=13, size_hint_x=None, width=dp(64))
        st_scan_b.bind(on_release=lambda *_: self.launch_native_scanner("stock"))
        sku_row.add_widget(self.st_sku_in)
        sku_row.add_widget(st_scan_b)

        self.st_name_in = xp_input(hint="ชื่อสินค้า เช่น น้ำดื่ม 600 มล.", font_size=14, size_hint_y=None, height=dp(40))
        self.st_price_in = xp_input(hint="ราคาขาย (บาท) เช่น 15.00", font_size=14, size_hint_y=None, height=dp(40))
        inputs_col.add_widget(sku_row)
        inputs_col.add_widget(self.st_name_in)
        inputs_col.add_widget(self.st_price_in)
        self.stock_top_box.add_widget(inputs_col)
        self.stock_left_col.add_widget(self.stock_top_box)

        btn_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        save_b = xp_button("บันทึกสินค้า", bg=C_XP_GREEN, fg=C_WHITE)
        save_b.bind(on_release=self.save_stock_item)
        del_b = xp_button("ลบตามรหัส", bg=C_DANGER, fg=C_WHITE, size_hint_x=0.45)
        del_b.bind(on_release=self.delete_stock_item)
        btn_row.add_widget(save_b)
        btn_row.add_widget(del_b)
        self.stock_left_col.add_widget(btn_row)
        self.stock_root.add_widget(self.stock_left_col)

        self.stock_right_col = BoxLayout(orientation="vertical", spacing=dp(4))
        self.st_status_lbl = Label(
            text="กดปุ่ม 'สแกน' เพื่อส่องบาร์โค้ดเข้าช่องรหัสอัตโนมัติ",
            font_size=dp(12), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(24)
        )
        self.stock_right_col.add_widget(self.st_status_lbl)

        self.stock_display = TextInput(readonly=True, font_size=dp(13), background_color=C_WHITE, foreground_color=C_BLACK)
        self.stock_right_col.add_widget(self.stock_display)
        self.stock_root.add_widget(self.stock_right_col)

        scr.add_widget(self.stock_root)
        return scr

    def save_stock_item(self, *_):
        sku = self.st_sku_in.text.strip()
        name = self.st_name_in.text.strip()
        try:
            price = float(self.st_price_in.text.strip())
        except ValueError:
            self.st_status_lbl.text = "กรุณากรอกราคาเป็นตัวเลข"
            return
        if not sku or not name:
            self.st_status_lbl.text = "กรุณากรอกรหัสและชื่อสินค้า"
            return
        self.db.add_or_update_product(sku, name, "", price)
        self.st_status_lbl.text = f"บันทึก '{name}' ({sku}) เรียบร้อย"
        self.st_sku_in.text = ""
        self.st_name_in.text = ""
        self.st_price_in.text = ""
        self.refresh_stock_list()

    def delete_stock_item(self, *_):
        sku = self.st_sku_in.text.strip()
        if sku:
            self.db.delete_product(sku)
            self.st_status_lbl.text = f"ลบ '{sku}' เรียบร้อย"
            self.refresh_stock_list()

    def refresh_stock_list(self):
        prods = self.db.get_all_products()
        lines = [f"{p[0]} | {p[1]} | {p[3]:,.2f} ฿" for p in prods]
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
        layout = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))

        self.rep_store_in = xp_input(hint="ชื่อร้านค้าบนใบเสร็จ", size_hint_y=None, height=dp(40))
        self.rep_store_in.text = self.db.get_setting("store_name", "XP MOBILE POS STORE")
        self.rep_pp_in = xp_input(hint="เบอร์พร้อมเพย์ / เลขผู้เสียภาษีรับเงิน QR", size_hint_y=None, height=dp(40))
        self.rep_pp_in.text = self.db.get_setting("promptpay_id", "0812345678")
        layout.add_widget(self.rep_store_in)
        layout.add_widget(self.rep_pp_in)

        btn_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        save_set_b = xp_button("บันทึกตั้งค่า", bg=C_XP_BLUE, fg=C_WHITE)
        save_set_b.bind(on_release=self.save_settings)
        csv_b = xp_button("ส่งออก CSV", bg=C_XP_GREEN, fg=C_WHITE)
        csv_b.bind(on_release=self.export_csv)
        btn_row.add_widget(save_set_b)
        btn_row.add_widget(csv_b)
        layout.add_widget(btn_row)

        self.rep_summary_lbl = Label(text="ประวัติยอดขาย:", font_size=dp(13), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(24))
        layout.add_widget(self.rep_summary_lbl)

        self.sales_display = TextInput(readonly=True, font_size=dp(12), background_color=C_WHITE, foreground_color=C_BLACK)
        layout.add_widget(self.sales_display)

        scr.add_widget(layout)
        return scr

    def save_settings(self, *_):
        sname = self.rep_store_in.text.strip() or "XP MOBILE POS STORE"
        pp = "".join(ch for ch in self.rep_pp_in.text.strip() if ch.isdigit())
        if len(pp) not in (10, 13, 15):
            self.rep_summary_lbl.text = "พร้อมเพย์ต้องเป็น 10, 13 หรือ 15 หลัก"
            return
        self.db.set_setting("store_name", sname)
        self.db.set_setting("promptpay_id", pp)
        self.rep_summary_lbl.text = f"บันทึกตั้งค่าแล้ว (PromptPay: {pp})"

    def export_csv(self, *_):
        rows = self.db.get_all_sales()
        if not rows:
            self.rep_summary_lbl.text = "ยังไม่มีข้อมูลยอดขาย"
            return
        out_path = os.path.join(self.user_data_dir, f"sales_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
        with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(["Receipt", "Date", "Member", "Items", "Discount", "GrandTotal", "Method"])
            writer.writerows(rows)
        self.rep_summary_lbl.text = f"บันทึก CSV แล้ว: {os.path.basename(out_path)}"

    def refresh_sales_list(self):
        rows = self.db.get_all_sales()
        total = sum(r[5] for r in rows)
        self.rep_summary_lbl.text = f"ยอดขายรวม {len(rows)} บิล: {total:,.2f} บาท"
        lines = [f"{r[0]} | {r[1][5:16]} | {r[6]} | {r[5]:,.2f} ฿" for r in rows]
        self.sales_display.text = "\n".join(lines) if lines else "ยังไม่มีรายการขาย"


if __name__ == "__main__":
    SmartPOSMobileApp().run()