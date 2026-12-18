#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار النافذة من غير شاشة: بيدّي tkinter مزيف وبيشغّل بناء الواجهة كلها.

الهدف إنه يمسك أي غلطة في أسماء المتغيرات أو الدوال جوه النافذة قبل ما
المستخدم يشغّلها على ويندوز.
"""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class FakeWidget:
    def __init__(self, *args, **kwargs):
        self._args = args
        self._kwargs = kwargs
        self.calls = []

    # أي ميثود في tk بنستخدمها بتترجع None أو قيمة بسيطة
    def pack(self, *a, **k):
        self.calls.append(("pack", a, k))

    def pack_forget(self, *a, **k):
        self.calls.append(("pack_forget", a, k))

    def configure(self, *a, **k):
        self.calls.append(("configure", a, k))
        if "command" in k:
            self._kwargs["command"] = k["command"]

    config = configure

    def cget(self, *a, **k):
        return ""

    def insert(self, *a, **k):
        pass

    def delete(self, *a, **k):
        pass

    def index(self, *a, **k):
        return "1.0"

    def see(self, *a, **k):
        pass

    def tag_add(self, *a, **k):
        pass

    def tag_configure(self, *a, **k):
        pass

    def bind(self, *a, **k):
        pass

    def edit_modified(self, *a, **k):
        return False

    def focus_set(self, *a, **k):
        pass

    def title(self, *a, **k):
        pass

    def geometry(self, *a, **k):
        pass

    def minsize(self, *a, **k):
        pass

    def iconbitmap(self, *a, **k):
        pass

    def start(self, *a, **k):
        pass

    def stop(self, *a, **k):
        pass

    def after(self, *a, **k):
        pass  # من غير تكرار، عشان ما نعملش لوب

    def winfo_screenwidth(self, *a, **k):
        return 1366

    def winfo_screenheight(self, *a, **k):
        return 768

    def bind_all(self, *a, **k):
        pass

    def unbind_all(self, *a, **k):
        pass

    def create_window(self, *a, **k):
        return 1

    def itemconfigure(self, *a, **k):
        pass

    def bbox(self, *a, **k):
        return (0, 0, 100, 100)

    def yview_scroll(self, *a, **k):
        pass

    def yview(self, *a, **k):
        pass

    def xview(self, *a, **k):
        pass

    def set(self, *a, **k):
        pass

    def cget(self, *a, **k):
        return "#f0f0f0"

    def winfo_children(self, *a, **k):
        return []

    def mainloop(self, *a, **k):
        return None


class FakeVar:
    def __init__(self, value=None, **kwargs):
        self._value = value

    def get(self):
        return self._value

    def set(self, value):
        self._value = value


def build_fake_tk():
    tk = types.ModuleType("tkinter")
    for name in ("Tk", "Frame", "Label", "Entry", "Text", "Button", "Checkbutton",
                 "Radiobutton", "LabelFrame", "OptionMenu", "Canvas", "Scrollbar", "Menu",
                 "Toplevel"):
        setattr(tk, name, type(name, (FakeWidget,), {}))
    tk.StringVar = FakeVar
    tk.BooleanVar = FakeVar
    tk.IntVar = FakeVar
    filedialog = types.ModuleType("tkinter.filedialog")
    filedialog.askopenfilenames = lambda **k: ()
    filedialog.askopenfilename = lambda **k: ""
    filedialog.askdirectory = lambda **k: ""
    ttk = types.ModuleType("tkinter.ttk")
    ttk.Progressbar = type("Progressbar", (FakeWidget,), {})
    ttk.Notebook = type("Notebook", (FakeWidget,), {})
    tk.filedialog = filedialog
    tk.ttk = ttk
    sys.modules["tkinter"] = tk
    sys.modules["tkinter.filedialog"] = filedialog
    sys.modules["tkinter.ttk"] = ttk
    return tk


def main() -> int:
    build_fake_tk()
    import techno_maker

    created = []
    original_init = FakeWidget.__init__

    def track(self, *a, **k):
        original_init(self, *a, **k)
        created.append(self)

    FakeWidget.__init__ = track

    rc = techno_maker.main_gui(None)
    print(f"main_gui رجّع {rc} | عدد الويدجتس: {len(created)}")
    if rc != 0:
        return 1

    # نجرّب كل زراير وأزرار الاختيار اللي اتعملت (تشغيل/إلغاء/تغيير وضع)
    pressed = 0
    for widget in created:
        command = widget._kwargs.get("command")
        if callable(command):
            try:
                command()
                pressed += 1
            except Exception as exc:  # noqa: BLE001
                print(f"✗ الزرار {widget._kwargs.get('text', '?')} وقع: {exc}")
                return 1
    print(f"زراير اتجربت: {pressed}")

    # حارس النسخة القديمة: نفس فكرة حارس الواترمارك
    old_tree = Path("/tmp/tbmt")
    if old_tree.is_dir():
        ok_old = techno_maker.tool_supports_flag(old_tree, "--bg")
        ok_new = techno_maker.tool_supports_flag(Path(__file__).resolve().parent.parent, "--bg")
        print(f"حارس النسخة القديمة: قديمة={ok_old} جديدة={ok_new}")
        if ok_old or not ok_new:
            print("✗ حارس النسخة القديمة مش شغال زي المتوقع")
            return 1
        try:
            techno_maker.v2_flags(old_tree, {"bg": ["x.jpg"]})
            print("✗ النسخة القديمة عدّت من غير رسالة")
            return 1
        except RuntimeError:
            print("✓ النسخة القديمة وقفت برسالة واضحة")
        flags = techno_maker.v2_flags(Path(__file__).resolve().parent.parent,
                                      {"bg": ["a.jpg", "b.jpg"], "bg_blur": 8, "fixed_title": True,
                                       "labels": True, "screen": "shot.png", "screen_in": "2,3"})
        print("flags:", " ".join(flags))
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
