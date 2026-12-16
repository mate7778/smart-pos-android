import os
import csv
import sqlite3
import time
import traceback
from datetime import datetime
import qrcode
from PIL import Image as PILImage, ImageOps

from kivy.app import App
from kivy.core.text import LabelBase
from kivy.config import Config
if os.path.exists("tahoma.ttf"):
    Config.set("kivy", "default_font", ["Tahoma", "tahoma.ttf", "tahoma.ttf", "tahoma.ttf", "tahoma.ttf"])
    LabelBase.register(name="Roboto", fn_regular="tahoma.ttf", fn_bold="tahoma.ttf")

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


# ==============================================================================
# Pure-Python Multi-Angle EAN-13 / UPC-A / EAN-8 Barcode Decoder (Adaptive)
# ==============================================================================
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
    # 1) EAN-13 (95 modules, 59 runs)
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

    # 2) EAN-8 (67 modules, 43 runs)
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
    if n < 120:
        return ""
    # Adaptive window thresholding เพื่อสู้กับแสงสะท้อนบนซองสินค้า
    win = max(24, n // 12)
    raw_bits = []
    for i in range(n):
        s = max(0, i - win)
        e = min(n, i + win)
        sub = row_vals[s:e]
        mn, mx = min(sub), max(sub)
        if mx - mn < 22:
            raw_bits.append("0")
        else:
            raw_bits.append("1" if row_vals[i] < (mn + mx) * 0.52 else "0")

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
    # ปรับ contrast อัตโนมัติและเช็กทั้งแนวนอน + หมุน 90 องศา + กลับซ้ายขวา (Mirror ของกล้อง Kivy)
    enhanced = ImageOps.autocontrast(pil_gray, cutoff=2)
    candidates = [
        enhanced,
        enhanced.rotate(90, expand=True),
        ImageOps.mirror(enhanced),
        ImageOps.mirror(enhanced.rotate(90, expand=True)),
    ]
    for img in candidates:
        w, h = img.size
        for ratio in (0.50, 0.45, 0.55, 0.40, 0.60):
            y = int(h * ratio)
            row = [img.getpixel((x, y)) for x in range(w)]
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
        self.torch_on = False
        self.scan_target_mode = "pos"
        self.scanner_popup = None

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

        header = BoxLayout(size_hint_y=None, height=dp(44), padding=[dp(10), dp(4)], spacing=dp(6))
        apply_bg(header, C_XP_BLUE)
        header.add_widget(Label(
            text="Smart POS 2001 (Mobile)",
            font_size=dp(15), bold=True, color=C_WHITE, halign="left", valign="middle"
        ))
        self.cam_toggle_btn = xp_button("สแกนกล้องใหญ่", bg=C_XP_ORANGE, fg=C_WHITE, font_size=12, size_hint_x=None, width=dp(112))
        self.cam_toggle_btn.bind(on_release=lambda *_: self.open_big_scanner_popup("stock" if self.sm.current == "stock" else "pos"))
        header.add_widget(self.cam_toggle_btn)
        root.add_widget(header)

        # ใช้ความละเอียด HD (1280x720) เพื่อให้เส้นบาร์โค้ดคมชัด
        self.camera_widget = Camera(resolution=(1280, 720), play=False)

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

    def _enable_android_autofocus(self, torch=False):
        if platform != "android":
            return
        try:
            cam_obj = getattr(self.camera_widget, "_camera", None)
            android_cam = getattr(cam_obj, "_android_camera", None)
            if android_cam is not None:
                params = android_cam.getParameters()
                focus_modes = params.getSupportedFocusModes()
                if focus_modes is not None:
                    if focus_modes.contains("continuous-picture"):
                        params.setFocusMode("continuous-picture")
                    elif focus_modes.contains("continuous-video"):
                        params.setFocusMode("continuous-video")
                    elif focus_modes.contains("auto"):
                        params.setFocusMode("auto")
                flash_modes = params.getSupportedFlashModes()
                if flash_modes is not None:
                    if torch and flash_modes.contains("torch"):
                        params.setFlashMode("torch")
                    elif flash_modes.contains("off"):
                        params.setFlashMode("off")
                android_cam.setParameters(params)
                android_cam.autoFocus(None)
        except Exception as e:
            print("AutoFocus setup:", e)

    def _trigger_tap_focus(self, *_):
        self._enable_android_autofocus(torch=self.torch_on)
        if hasattr(self, "popup_scan_status"):
            self.popup_scan_status.text = "กำลังโฟกัสกล้องใหม่... วางบาร์โค้ดให้ตรงเส้นสีแดง"

    def _toggle_torch(self, btn):
        self.torch_on = not self.torch_on
        self._enable_android_autofocus(torch=self.torch_on)
        btn.text = "ปิดแฟลช" if self.torch_on else "เปิดแฟลช"
        btn.background_color = C_XP_ORANGE if self.torch_on else C_XP_BLUE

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

    def open_big_scanner_popup(self, target="pos"):
        self.scan_target_mode = target
        if self.scanner_popup is not None:
            return

        # ย้ายกล้องเข้าสู่หน้าต่างสแกนขนาดใหญ่เต็มตา
        if self.camera_widget.parent:
            self.camera_widget.parent.remove_widget(self.camera_widget)

        root_box = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(6))
        apply_bg(root_box, C_BG_MAIN)

        cam_stage = FloatLayout(size_hint=(1, 1))
        apply_bg(cam_stage, C_BLACK)
        self.camera_widget.size_hint = (1, 1)
        self.camera_widget.pos_hint = {"x": 0, "y": 0}
        cam_stage.add_widget(self.camera_widget)

        # วาดเส้นเล็งสีแดงตรงกลางจอเพื่อให้วางบาร์โค้ดตรงแนวสแกน
        guide_overlay = FloatLayout(size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        with guide_overlay.canvas:
            Color(1, 0.1, 0.1, 0.9)
            red_line = Line(points=[0, 0, 100, 100], width=dp(2))

        def update_guide(inst, *_):
            cx, cy = inst.center
            w, h = inst.size
            red_line.points = [cx - w * 0.42, cy, cx + w * 0.42, cy]

        guide_overlay.bind(pos=update_guide, size=update_guide)
        cam_stage.add_widget(guide_overlay)
        root_box.add_widget(cam_stage)

        self.popup_scan_status = Label(
            text="วางบาร์โค้ดให้เส้นสีแดงพาดผ่านทุกแท่ง (แตะปุ่มโฟกัสหากภาพเบลอ)",
            font_size=dp(12), bold=True, color=C_XP_DARK_BLUE, size_hint_y=None, height=dp(26)
        )
        root_box.add_widget(self.popup_scan_status)

        ctrl_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        focus_b = xp_button("โฟกัสใหม่", bg=C_XP_GREEN, fg=C_WHITE, font_size=13)
        focus_b.bind(on_release=self._trigger_tap_focus)

        flash_b = xp_button("เปิดแฟลช", bg=C_XP_BLUE, fg=C_WHITE, font_size=13)
        flash_b.bind(on_release=lambda inst: self._toggle_torch(inst))

        close_b = xp_button("ปิดกล้อง", bg=C_DANGER, fg=C_WHITE, font_size=13)
        ctrl_row.add_widget(focus_b)
        ctrl_row.add_widget(flash_b)
        ctrl_row.add_widget(close_b)
        root_box.add_widget(ctrl_row)

        pop = Popup(
            title="สแกนบาร์โค้ด (วางให้พาดเส้นสีแดง)",
            content=root_box,
            size_hint=(0.94, 0.82),
            auto_dismiss=False
        )
        self.scanner_popup = pop

        def close_scanner(*_):
            self.cam_enabled = False
            self.torch_on = False
            try:
                self._enable_android_autofocus(torch=False)
                self.camera_widget.play = False
            except Exception:
                pass
            if self.camera_widget.parent:
                self.camera_widget.parent.remove_widget(self.camera_widget)
            if self.sm.current == "stock":
                self.stock_cam_holder.add_widget(self.camera_widget)
            else:
                self.pos_cam_holder.add_widget(self.camera_widget)
            self.scanner_popup = None
            pop.dismiss()

        close_b.bind(on_release=close_scanner)
        pop.open()

        self.cam_enabled = True
        try:
            self.camera_widget.play = True
            Clock.schedule_once(lambda dt: self._enable_android_autofocus(torch=False), 0.6)
            Clock.schedule_once(lambda dt: self._enable_android_autofocus(torch=False), 1.5)
        except Exception as e:
            self.popup_scan_status.text = f"เปิดกล้องไม่สำเร็จ: {e}"

    def launch_native_scanner(self, target="pos"):
        self.open_big_scanner_popup(target)

    def _handle_scanned_result(self, code):
        self._play_beep_and_vibrate()
        # ปิดหน้าต่างกล้องใหญ่อัตโนมัติเมื่อสแกนติด แล้วส่งรหัสเข้าหน้าจอทันที
        if self.scanner_popup is not None:
            pop = self.scanner_popup
            self.cam_enabled = False
            self.torch_on = False
            try:
                self._enable_android_autofocus(torch=False)
                self.camera_widget.play = False
            except Exception:
                pass
            if self.camera_widget.parent:
                self.camera_widget.parent.remove_widget(self.camera_widget)
            if self.sm.current == "stock":
                self.stock_cam_holder.add_widget(self.camera_widget)
            else:
                self.pos_cam_holder.add_widget(self.camera_widget)
            self.scanner_popup = None
            pop.dismiss()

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
            self.pos_left_col.size_hint = (0.45, 1)
            self.pos_right_col.size_hint = (0.55, 1)
        else:
            self.pos_root.orientation = "vertical"
            self.pos_left_col.size_hint = (1, None)
            self.pos_left_col.height = dp(215)
            self.pos_right_col.size_hint = (1, 1)

        if is_landscape:
            self.stock_root.orientation = "horizontal"
            self.stock_left_col.size_hint = (0.48, 1)
            self.stock_right_col.size_hint = (0.52, 1)
        else:
            self.stock_root.orientation = "vertical"
            self.stock_left_col.size_hint = (1, None)
            self.stock_left_col.height = dp(185)
            self.stock_right_col.size_hint = (1, 1)

    def _attach_camera_to(self, holder):
        if self.scanner_popup is not None:
            return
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
                code = decode_barcode_pil(pil_img)

            if code:
                now_t = time.time()
                if code != self.last_scan_code or (now_t - self.last_scan_time) > 2.0:
                    self.last_scan_code = code
                    self.last_scan_time = now_t
                    self._handle_scanned_result(code)
        except Exception:
            pass

    def _build_pos_screen(self):
        scr = Screen(name="pos")
        self.pos_root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(6))

        self.pos_left_col = BoxLayout(orientation="vertical", spacing=dp(4))

        # การ์ดแสดงสินค้าล่าสุด + ปุ่มเปิดหน้าต่างสแกนขนาดใหญ่
        self.pos_hero_box = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(2), size_hint_y=None, height=dp(96))
        apply_bg(self.pos_hero_box, C_WHITE)
        self.hero_title_lbl = Label(
            text="พร้อมสแกนสินค้า...", font_size=dp(16), bold=True, color=C_XP_DARK_BLUE,
            halign="left", valign="middle"
        )
        self.hero_title_lbl.bind(size=self.hero_title_lbl.setter("text_size"))
        self.hero_sub_lbl = Label(
            text="กดปุ่มสีส้ม 'สแกนกล้องใหญ่' เพื่อเปิดกล้องเต็มจอ", font_size=dp(11), color=(0.3, 0.3, 0.3, 1),
            halign="left", valign="middle"
        )
        self.hero_sub_lbl.bind(size=self.hero_sub_lbl.setter("text_size"))
        self.hero_price_lbl = Label(
            text="0.00 บาท", font_size=dp(18), bold=True, color=C_XP_GREEN,
            halign="right", valign="middle"
        )
        self.hero_price_lbl.bind(size=self.hero_price_lbl.setter("text_size"))
        self.pos_hero_box.add_widget(self.hero_title_lbl)
        self.pos_hero_box.add_widget(self.hero_sub_lbl)
        self.pos_hero_box.add_widget(self.hero_price_lbl)
        self.pos_left_col.add_widget(self.pos_hero_box)

        # ซ่อนช่องกล้องจิ๋วไว้ (ย้ายกล้องไปแสดงใหญ่เต็มตาใน Popup เมื่อกดสแกน)
        self.pos_cam_holder = BoxLayout(size_hint_y=None, height=0)

        scan_row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
        self.pos_sku_in = xp_input(hint="รหัสบาร์โค้ด เช่น 8850123456789", font_size=14)
        self.pos_sku_in.bind(on_text_validate=self.on_manual_scan)
        cam_scan_btn = xp_button("สแกน", bg=C_XP_ORANGE, fg=C_WHITE, font_size=13, size_hint_x=None, width=dp(68))
        cam_scan_btn.bind(on_release=lambda *_: self.open_big_scanner_popup("pos"))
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
        self.stock_cam_holder = BoxLayout(size_hint_y=None, height=0)

        sku_row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
        self.st_sku_in = xp_input(hint="รหัสบาร์โค้ด", font_size=14)
        st_scan_b = xp_button("สแกน", bg=C_XP_ORANGE, fg=C_WHITE, font_size=13, size_hint_x=None, width=dp(68))
        st_scan_b.bind(on_release=lambda *_: self.open_big_scanner_popup("stock"))
        sku_row.add_widget(self.st_sku_in)
        sku_row.add_widget(st_scan_b)

        self.st_name_in = xp_input(hint="ชื่อสินค้า เช่น น้ำดื่ม 600 มล.", font_size=14, size_hint_y=None, height=dp(40))
        self.st_price_in = xp_input(hint="ราคาขาย (บาท) เช่น 15.00", font_size=14, size_hint_y=None, height=dp(40))
        self.stock_left_col.add_widget(sku_row)
        self.stock_left_col.add_widget(self.st_name_in)
        self.stock_left_col.add_widget(self.st_price_in)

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
            text="กดปุ่ม 'สแกน' เพื่อเปิดกล้องใหญ่ส่องบาร์โค้ดเข้าช่องรหัสอัตโนมัติ",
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