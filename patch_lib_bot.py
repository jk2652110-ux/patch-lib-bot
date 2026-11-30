#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PATCH_LIB Bot PREMIUM - offset -> PATCH + HOOK (Dobby)
- Custom bytes: libUE4.so 0x6B20D14 1F 20 03 D5 -> PATCH_LIB(...)
- Offset only:  libanogs.so 0x1C79D4 -> Return0/Return1/NOP/RET + Dobby Hook
"""

import re
import os
import sys
import time
import threading

BOT_TOKEN = os.environ.get("BOT_TOKEN", "") or "9234035952:AAHR58GzTeZ4mzRNaKr4vzA3v1F1l1A35Io"
DEFAULT_LIB = "libUE4.so"

LIB_RE = re.compile(r'(lib[\w\.\-]+\.so)', re.IGNORECASE)

PATCH_PRESETS = {
    "r0":  ("Return 0", "00 00 80 D2 C0 03 5F D6"),
    "r1":  ("Return 1", "20 00 80 D2 C0 03 5F D6"),
    "nop": ("NOP", "1F 20 03 D5"),
    "ret": ("RET", "C0 03 5F D6"),
}

def norm_hex_bytes(s: str) -> str:
    h = re.sub(r'0x', '', s, flags=re.IGNORECASE)
    h = re.sub(r'[^0-9a-fA-F]', '', h)
    if len(h) % 2 == 1:
        h = "0" + h
    h = h.upper()
    return " ".join(h[i:i+2] for i in range(0, len(h), 2))

def norm_offset(s: str) -> str:
    s = s.strip()
    if not s.lower().startswith("0x"):
        s = "0x" + s
    return "0x" + s[2:].upper().lstrip("0").zfill(1) if s[2:] else "0x0"

def _split_lib_rest(line: str, default_lib: str):
    lib_m = LIB_RE.search(line)
    lib = lib_m.group(1) if lib_m else default_lib
    rest = LIB_RE.sub(" ", line)
    rest = re.sub(r'[:;|,=]', ' ', rest)
    return lib, rest.split()

def parse_line(line: str, default_lib: str = DEFAULT_LIB):
    """Custom bytes wali line -> (lib, offset, hexbytes). Fail=None."""
    line = line.strip()
    if not line or "PATCH_LIB" in line or "DobbyHook" in line:
        return None
    lib, toks = _split_lib_rest(line, default_lib)
    if not toks:
        return None
    offset = None
    offset_idx = -1
    for i, t in enumerate(toks):
        if t.lower().startswith("0x") and re.fullmatch(r'0[xX][0-9a-fA-F]+', t):
            offset = norm_offset(t)
            offset_idx = i
            break
    if offset is None:
        for i, t in enumerate(toks):
            if re.fullmatch(r'[0-9a-fA-F]{3,16}', t) and i < len(toks) - 1:
                offset = norm_offset(t)
                offset_idx = i
                break
    if offset is None:
        return None
    hexbytes = norm_hex_bytes(" ".join(toks[offset_idx + 1:]))
    if not hexbytes or len(hexbytes.replace(" ", "")) < 2:
        return None
    return (lib, offset, hexbytes)

def parse_lib_offset(line: str, default_lib: str = DEFAULT_LIB):
    """Offset-only line -> (lib, offset). Bytes hon to bhi chalega (offset nikal lega)."""
    line = line.strip()
    if not line or line.startswith("/") or "PATCH_LIB" in line or "DobbyHook" in line:
        return None
    # button texts skip
    if any(k in line for k in ("PATCH", "HOOK", "Custom", "Help", "✅", "🔧", "🪝", "📝", "📚")):
        return None
    lib, toks = _split_lib_rest(line, default_lib)
    if not toks:
        return None
    for t in toks:
        if t.lower().startswith("0x") and re.fullmatch(r'0[xX][0-9a-fA-F]+', t):
            return (lib, norm_offset(t))
    for t in toks:
        if re.fullmatch(r'[0-9a-fA-F]{3,16}', t):
            return (lib, norm_offset(t))
    return None

def to_patch_lib(lib: str, offset: str, hexbytes: str) -> str:
    return f'PATCH_LIB("{lib}", "{offset}", "{hexbytes}");'

def make_patch(lib: str, offset: str, preset: str) -> str:
    name, hx = PATCH_PRESETS[preset]
    return to_patch_lib(lib, offset, hx)

def make_hook_dobby(lib: str, offset: str, ret: int = 0) -> str:
    tag = offset[2:]  # 0x hatao, func name ke liye
    if ret == 0:
        return (
            f'// Hook Return 0 - {lib} {offset}\n'
            f'int (*old_R0_{tag})(void *instance);\n'
            f'int my_R0_{tag}(void *instance) {{ return 0; }}\n'
            f'// hack thread me:\n'
            f'DobbyHook((void*)getAbsoluteAddress("{lib}", {offset}), (void*)my_R0_{tag}, (void**)&old_R0_{tag});'
        )
    else:
        return (
            f'// Hook Return 1 - {lib} {offset}\n'
            f'int (*old_R1_{tag})(void *instance);\n'
            f'int my_R1_{tag}(void *instance) {{ return 1; }}\n'
            f'// hack thread me:\n'
            f'DobbyHook((void*)getAbsoluteAddress("{lib}", {offset}), (void*)my_R1_{tag}, (void**)&old_R1_{tag});'
        )

def convert_text(text: str, default_lib: str = DEFAULT_LIB):
    ok, err = [], []
    for line in text.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        if "PATCH_LIB" in line:
            ok.append(line if line.endswith(";") else line + ";")
            continue
        p = parse_line(line, default_lib)
        if p:
            ok.append(to_patch_lib(*p))
        else:
            err.append(line)
    return ok, err

# ---------- Telegram Bot ----------
def run_bot():
    try:
        import telebot
        import html
        from telebot import types
    except ImportError:
        print("pip install pyTelegramBotAPI karo")
        sys.exit(1)
    if not BOT_TOKEN or ":" not in BOT_TOKEN:
        print("BOT_TOKEN set karo")
        sys.exit(1)
    bot = telebot.TeleBot(BOT_TOKEN)
    user_lib = {}
    user_last = {}   # chat_id -> (lib, offset)
    user_mode = {}   # chat_id -> preset/mode

    HELP = (
        "Bhejo is form me:\n"
        "libUE4.so 0x6B20D14 1F 20 03 D5  (custom)\n"
        "libanogs.so 0x1C79D4  (sirf offset = auto Return0/Hook)\n\n"
        "Neeche buttons se mode chuno, phir offset bhejo.\n"
        "/lib libanogs.so - default lib\n"
        "/ex - example"
    )

    def reply_kb():
        kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
        kb.row("🔧 PATCH R0", "🪝 HOOK R0")
        kb.row("🔧 PATCH R1", "🪝 HOOK R1")
        kb.row("📝 Custom", "📚 Help")
        return kb

    def inline_kb():
        kb = types.InlineKeyboardMarkup()
        kb.row(
            types.InlineKeyboardButton("🔧 P-R0", callback_data="p:r0"),
            types.InlineKeyboardButton("🔧 P-R1", callback_data="p:r1"),
            types.InlineKeyboardButton("NOP", callback_data="p:nop"),
        )
        kb.row(
            types.InlineKeyboardButton("🪝 H-R0", callback_data="h:r0"),
            types.InlineKeyboardButton("🪝 H-R1", callback_data="h:r1"),
            types.InlineKeyboardButton("📦 ALL", callback_data="all"),
        )
        return kb

    def send_premium(chat_id, lib, offset):
        user_last[chat_id] = (lib, offset)
        p0 = make_patch(lib, offset, "r0")
        p1 = make_patch(lib, offset, "r1")
        h0 = make_hook_dobby(lib, offset, 0)
        h1 = make_hook_dobby(lib, offset, 1)
        msg = (
            f"<b>✨ {html.escape(lib)} {html.escape(offset)}</b>\n\n"
            f"<b>🔧 PATCH Return 0:</b>\n<pre>{html.escape(p0)}</pre>\n"
            f"<b>🔧 PATCH Return 1:</b>\n<pre>{html.escape(p1)}</pre>\n"
            f"<b>🪝 HOOK Return 0 (Dobby):</b>\n<pre>{html.escape(h0)}</pre>\n"
            f"<b>🪝 HOOK Return 1 (Dobby):</b>\n<pre>{html.escape(h1)}</pre>"
        )
        bot.send_message(chat_id, msg, parse_mode="HTML", reply_markup=inline_kb())

    @bot.message_handler(commands=["start", "help"])
    def _start(m):
        bot.send_message(m.chat.id, "✅ Bot start ho gaya — PREMIUM 🔥\n\n" + HELP, reply_markup=reply_kb())

    @bot.message_handler(commands=["ex"])
    def _ex(m):
        send_premium(m.chat.id, "libanogs.so", "0x1C79D4")

    @bot.message_handler(commands=["lib"])
    def _lib(m):
        parts = m.text.split()
        if len(parts) >= 2 and parts[1].endswith(".so"):
            user_lib[m.chat.id] = parts[1]
            bot.send_message(m.chat.id, f"Default lib set: {parts[1]}", reply_markup=reply_kb())
        else:
            bot.send_message(m.chat.id, "Use: /lib libanogs.so", reply_markup=reply_kb())

    @bot.callback_query_handler(func=lambda c: True)
    def _cb(c):
        lib_off = user_last.get(c.message.chat.id)
        if not lib_off:
            bot.answer_callback_query(c.id, "Pehle offset bhejo!")
            return
        lib, offset = lib_off
        try:
            if c.data == "p:r0":
                bot.send_message(c.message.chat.id, f"<pre>{html.escape(make_patch(lib, offset, 'r0'))}</pre>", parse_mode="HTML")
            elif c.data == "p:r1":
                bot.send_message(c.message.chat.id, f"<pre>{html.escape(make_patch(lib, offset, 'r1'))}</pre>", parse_mode="HTML")
            elif c.data == "p:nop":
                bot.send_message(c.message.chat.id, f"<pre>{html.escape(make_patch(lib, offset, 'nop'))}</pre>", parse_mode="HTML")
            elif c.data == "h:r0":
                bot.send_message(c.message.chat.id, f"<pre>{html.escape(make_hook_dobby(lib, offset, 0))}</pre>", parse_mode="HTML")
            elif c.data == "h:r1":
                bot.send_message(c.message.chat.id, f"<pre>{html.escape(make_hook_dobby(lib, offset, 1))}</pre>", parse_mode="HTML")
            elif c.data == "all":
                send_premium(c.message.chat.id, lib, offset)
            bot.answer_callback_query(c.id, "Done ✅")
        except Exception as e:
            bot.answer_callback_query(c.id, f"Error: {e}")

    @bot.message_handler(func=lambda m: True)
    def _all(m):
        cid = m.chat.id
        dlib = user_lib.get(cid, DEFAULT_LIB)
        txt = (m.text or "").strip()

        # --- reply keyboard modes ---
        if txt == "🔧 PATCH R0":
            user_mode[cid] = "patch_r0"
            bot.send_message(cid, "🔧 Mode: PATCH Return 0\nAb offset bhejo:\nlibanogs.so 0x1C79D4", reply_markup=reply_kb())
            return
        if txt == "🔧 PATCH R1":
            user_mode[cid] = "patch_r1"
            bot.send_message(cid, "🔧 Mode: PATCH Return 1\nAb offset bhejo.", reply_markup=reply_kb())
            return
        if txt == "🪝 HOOK R0":
            user_mode[cid] = "hook_r0"
            bot.send_message(cid, "🪝 Mode: HOOK Return 0 (Dobby)\nAb offset bhejo.", reply_markup=reply_kb())
            return
        if txt == "🪝 HOOK R1":
            user_mode[cid] = "hook_r1"
            bot.send_message(cid, "🪝 Mode: HOOK Return 1 (Dobby)\nAb offset bhejo.", reply_markup=reply_kb())
            return
        if txt == "📝 Custom":
            user_mode[cid] = None
            bot.send_message(cid, "📝 Custom mode\nBhejo: libUE4.so 0x1234 1F 20 03 D5", reply_markup=reply_kb())
            return
        if txt == "📚 Help":
            bot.send_message(cid, HELP, reply_markup=reply_kb())
            return

        mode = user_mode.get(cid)

        # --- custom bytes wali lines ---
        customs = []
        customs_meta = []
        rest_lines = []
        for line in txt.splitlines():
            line = line.strip()
            if not line:
                continue
            p = parse_line(line, dlib)
            if p:
                customs.append(to_patch_lib(*p))
                customs_meta.append(p)
            else:
                rest_lines.append(line)

        if customs:
            user_last[cid] = (customs_meta[0][0], customs_meta[0][1])
            out = "\n".join(customs)
            if len(out) > 3500:
                bot.send_message(cid, out, reply_markup=reply_kb())
            else:
                bot.send_message(cid, f"<b>📝 Custom PATCH:</b>\n<pre>{html.escape(out)}</pre>", parse_mode="HTML", reply_markup=inline_kb())
            # bachi lines offset-only ho sakti hain
            txt = "\n".join(rest_lines)
            if not txt.strip():
                return

        # --- offset-only lines ---
        offs = []
        errs = []
        for line in txt.splitlines():
            line = line.strip()
            if not line:
                continue
            lo = parse_lib_offset(line, dlib)
            if lo:
                offs.append(lo)
            else:
                errs.append(line)
        if not offs:
            if not customs:
                bot.send_message(cid, "Samajh nahi aaya ❌\nEx:\nlibanogs.so 0x1C79D4\nlibUE4.so 0x6B20D14 1F 20 03 D5", reply_markup=reply_kb())
            return

        # mode set hai to single-type output
        if mode == "patch_r0":
            out = "\n".join(make_patch(l, o, "r0") for l, o in offs)
            user_last[cid] = offs[0]
            bot.send_message(cid, f"<pre>{html.escape(out)}</pre>", parse_mode="HTML", reply_markup=inline_kb())
            return
        if mode == "patch_r1":
            out = "\n".join(make_patch(l, o, "r1") for l, o in offs)
            user_last[cid] = offs[0]
            bot.send_message(cid, f"<pre>{html.escape(out)}</pre>", parse_mode="HTML", reply_markup=inline_kb())
            return
        if mode == "hook_r0":
            out = "\n\n".join(make_hook_dobby(l, o, 0) for l, o in offs)
            user_last[cid] = offs[0]
            bot.send_message(cid, f"<pre>{html.escape(out)}</pre>", parse_mode="HTML", reply_markup=inline_kb())
            return
        if mode == "hook_r1":
            out = "\n\n".join(make_hook_dobby(l, o, 1) for l, o in offs)
            user_last[cid] = offs[0]
            bot.send_message(cid, f"<pre>{html.escape(out)}</pre>", parse_mode="HTML", reply_markup=inline_kb())
            return

        # no mode: single offset -> full premium, bulk -> R0 patches
        if len(offs) == 1:
            send_premium(cid, offs[0][0], offs[0][1])
        else:
            user_last[cid] = offs[0]
            out = "\n".join(make_patch(l, o, "r0") for l, o in offs)
            bot.send_message(cid, f"<b>🔧 Bulk PATCH Return 0 ({len(offs)}):</b>\n<pre>{html.escape(out)}</pre>", parse_mode="HTML", reply_markup=inline_kb())

    # ---- AUTO RESTART: har 5 ghante 57 minute (5:57) par ----
    def auto_restart():
        RESTART_TIME = 5 * 3600 + 57 * 60  # 21420 sec = 5:57
        time.sleep(RESTART_TIME)
        print("⏰ 5:57 poore — bot auto-restart ho raha hai...", flush=True)
        python = sys.executable
        os.execl(python, python, *sys.argv)

    threading.Thread(target=auto_restart, daemon=True).start()

    print("Bot chal raha hai... Ctrl+C se band karo.", flush=True)
    bot.infinity_polling(skip_pending=True)

# ---------- CLI ----------
def run_cli():
    args = [a for a in sys.argv[1:] if a not in ("--cli", "--bot")]
    if args:
        text = " ".join(args) if len(args) == 1 and "\n" not in args[0] else "\n".join(args)
        if len(args) >= 2 and "\n" not in text:
            text = " ".join(args)
        ok, err = convert_text(text)
        for l in ok:
            print(l)
        # offset-only ke liye R0 patch bhi dikhao
        for line in text.splitlines():
            if parse_line(line) is None:
                lo = parse_lib_offset(line)
                if lo:
                    print(make_patch(lo[0], lo[1], "r0"))
        for l in err:
            lo = parse_lib_offset(l)
            if not lo:
                print(f"# SKIP: {l}", file=sys.stderr)
        return
    print("PATCH_LIB Premium (exit: q)\nEx: libanogs.so 0x1C79D4\nEx: libUE4.so 0x6B20D14 1F 20 03 D5\n")
    try:
        while True:
            try:
                line = input("> ").strip()
            except EOFError:
                break
            if line.lower() in ("q", "quit", "exit"):
                break
            if not line:
                continue
            p = parse_line(line)
            if p:
                print(to_patch_lib(*p))
                continue
            lo = parse_lib_offset(line)
            if lo:
                print(make_patch(lo[0], lo[1], "r0"))
                print(make_hook_dobby(lo[0], lo[1], 0))
                continue
            print("Skip: samajh nahi aaya")
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    if "--bot" in sys.argv:
        run_bot()
    else:
        run_cli()
