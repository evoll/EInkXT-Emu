"""Diagnostic: unmodified X4 Classic Licorice + real browser + TLS byte relay.

Serve the matching built WASM package over loopback HTTP with serve.py; run
server.py on loopback with an allowlist for the Xteink update origins.
RELAY_TOKEN is supplied by the caller, never written to evidence.
Requires Playwright, Pillow, Chromium and Tesseract. No firmware is included.
"""
import argparse
import csv
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import unicodedata

from PIL import Image, ImageFilter, ImageOps, ImageStat
from playwright.sync_api import sync_playwright


class GuestRecovery(Exception):
    pass


class StockBrowser:
    def __init__(self, page, evidence, token):
        self.page = page
        self.evidence = evidence
        self.token = token
        self.canvas = page.frame_locator("iframe").locator("canvas")
        self.sequence = 0

    def start_input_trace(self):
        # Read-only diagnostics around the same public input paths. The trace
        # excludes unrelated monitor output and never captures URLs or tokens.
        frame = self.page.locator("iframe").element_handle().content_frame()
        frame.evaluate(r"""() => {
            const trace = [];
            const record = (kind, detail) => {
                if (trace.length < 400) trace.push({kind, detail, ms: Math.round(performance.now())});
            };
            const originalCommand = window.command;
            const originalLine = window.monitorLine;
            window.command = function(text) {
                if (/^qom-(?:set|get) \/machine\/x4classic-keys (?:confirm|back|up|down|left|right)(?: (?:true|false))?$/.test(text)) {
                    record('command', text);
                } else if (/^xp \/1wx 0x6000(?:403c|8424)$/.test(text) || text === 'sendkey ret 120') {
                    record('command', text);
                }
                return originalCommand.call(this, text);
            };
            window.monitorLine = function(line) {
                // HMP errors may contain arbitrary text. Retain only the
                // classification; do not write raw monitor output to artifacts.
                const clean = line.replace(/\x1b\[[0-?]*[ -/]*[@-~]/g, '').trim();
                const rtc = clean.match(/^(?:0x)?0*(60008018|6000803c|6003100c|60031014|600312d8|60031010):\s*(?:0x)?([0-9a-f]{8})$/i);
                if (rtc) record('sleep-register', {register:rtc[1], value:rtc[2]});
                if (/^VM status: (running|paused|suspended)/.test(clean)) record('state',clean.slice(0,20));
                const pin = clean.match(/^(?:0x)?0*(6000403c|60008424):\s*(?:0x)?([0-9a-f]{8})$/i);
                if (pin) {
                    const bit = pin[1] === '6000403c' ? 8 : 18;
                    record('confirm-pin', {register: pin[1], high: !!(parseInt(pin[2],16) & (1 << bit))});
                } else if (/^(true|false)$/.test(clean)) record('qom-value', clean);
                else if (/error|not found|unknown command/i.test(clean)) record('monitor-error', 'HMP error');
                return originalLine.call(this, line);
            };
            window.stockInputTrace = trace;
            window.stockInputSample = (label, query) => {
                record('sample', {label, queuedBytes: monitorInput.length, physicalCodes: [...deviceKeys.keys()]});
                if (query) {
                    window.command('qom-get /machine/x4classic-keys confirm');
                    window.command('xp /1wx 0x6000403c');
                    window.command('xp /1wx 0x60008424');
                }
            };
        }""")
        self.input_frame = frame

    def input_sample(self, label, query=False):
        frame = getattr(self, "input_frame", None)
        if frame:
            frame.evaluate("([label, query]) => window.stockInputSample(label, query)", [label, query])

    def save_input_trace(self):
        frame = getattr(self, "input_frame", None)
        if frame:
            trace = frame.evaluate("() => window.stockInputTrace")
            (self.evidence / "input-trace.json").write_text(json.dumps(trace, indent=2) + "\n")

    def console(self):
        return self.page.locator("#console").inner_text().replace(self.token, "[redacted]")

    def snapshot(self, step):
        if "Guru Meditation" in self.console() and not getattr(self, "recovered", False):
            self.page.wait_for_timeout(30000)
            if "recovering with one board reset" in self.console():
                self.recovered = True
                print("Observed board recovery, resuming setup", flush=True)
                raise GuestRecovery()
        if self.console().count("Guru Meditation") > int(getattr(self, "recovered", False)):
            self.page.wait_for_timeout(30000)
            self.canvas.screenshot(path=str(self.evidence / "after-panic.png"))
            print("Panel after guest restart:", self.page.locator("#console").inner_text().count("ESP-ROM:"), flush=True)
            raise RuntimeError("Firmware panic observed in " + step)
        self.sequence += 1
        stem = self.evidence / f"{self.sequence:03d}-{step}"
        raw = self.canvas.screenshot(timeout=15000)
        image = Image.open(io.BytesIO(raw)).convert("L")
        image = image.resize((960, 1600))
        image.save(stem.with_suffix(".png"))
        # Stock Licorice uses a stippled grey background even with optical
        # ghosting disabled. Remove that pattern for OCR, but keep the raw
        # frame and use it for all geometry / selection checks.
        clean = image.filter(ImageFilter.GaussianBlur(1.2)).point(lambda v: 255 if v > 110 else 0)
        encoded = io.BytesIO()
        clean.save(encoded, format="PNG")
        output = subprocess.run(
            ["tesseract", "stdin", "stdout", "--psm", "11", "tsv"],
            input=encoded.getvalue(), check=True, capture_output=True, timeout=30,
        ).stdout.decode("utf-8")
        rows = list(csv.DictReader(io.StringIO(output), delimiter="\t"))
        lines = {}
        for row in rows:
            if row["text"].strip():
                key = tuple(row[name] for name in ("block_num", "par_num", "line_num"))
                lines.setdefault(key, []).append(row)
        labels = []
        for words in lines.values():
            label = " ".join(w["text"] for w in words).casefold()
            x = min(int(w["left"]) for w in words)
            y = min(int(w["top"]) for w in words)
            r = max(int(w["left"]) + int(w["width"]) for w in words)
            b = max(int(w["top"]) + int(w["height"]) for w in words)
            labels.append((label, (x, y, r, b)))
        # Tesseract often omits white text in a wide black selected row.
        # Detect such rows from luminance, then read the inverted label.
        dark = image.crop((100, 0, 860, 1600)).resize((1, 1600))
        spans = []
        start = None
        for y, value in enumerate([dark.getpixel((0, y)) for y in range(dark.height)] + [255]):
            if value < 90 and start is None:
                start = y
            elif value >= 90 and start is not None:
                if 42 <= y - start <= 165:
                    spans.append((start, y))
                start = None
        for y, b in spans:
            crop = ImageOps.invert(image.crop((48, y + 3, 780, b - 3)))
            encoded = io.BytesIO()
            crop.save(encoded, format="PNG")
            label = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "7"],
                                   input=encoded.getvalue(), check=True, capture_output=True,
                                   timeout=15).stdout.decode("utf-8").casefold().strip()
            if label:
                labels.append((label, (48, y + 4, 780, b - 4)))
        text = " ".join(label for label, _ in labels)
        stem.with_suffix(".txt").write_text(text + "\n", encoding="utf-8")
        (self.evidence / "guest-console.log").write_text(self.console(), encoding="utf-8")
        print(f"{step}: {text[:300]}", flush=True)
        return image, labels, text

    def key(self, name, hold_ms=250):
        # A real pointer hold, not a synthetic guest key or patched firmware.
        button = self.page.locator(f'#keys button[data-key="{name}"]')
        button.click(delay=hold_ms, timeout=10000)
        self.page.wait_for_timeout(1400)

    def wait_screen(self, step, predicate, timeout=90):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            image, labels, text = self.snapshot(step)
            if predicate(text):
                return image, labels, text
            self.page.wait_for_timeout(2000)
        raise RuntimeError(f"Timed out: {step}")

    @staticmethod
    def selected(image, labels, target, icon=False):
        for label, (x, y, r, b) in labels:
            if target not in label:
                continue
            # Stock lists put the selected row on a black background. The
            # home screen uses large icons above their labels.
            margin = 8 if icon else 30
            box = (max(0, x-margin), max(0, y-12), min(image.width, r+margin), min(image.height, b+12))
            if ImageStat.Stat(image.crop(box)).mean[0] < 115:
                return True
            if icon:
                w = max(r-x, 105)
                cx = (x+r)//2
                box = (max(0, cx-w//2), max(0, y-170), min(image.width, cx+w//2), max(1, y-10))
                if box[3] > box[1] and ImageStat.Stat(image.crop(box)).mean[0] < 115:
                    return True
        return False

    def select(self, target, *, icon=False):
        # Only confirm a visibly highlighted matching label. If OCR or the
        # input mapping changes, stop and retain the evidence instead.
        for n in range(24):
            image, labels, _ = self.snapshot("find-" + target.replace(" ", "-"))
            if self.selected(image, labels, target, icon):
                self.key("Confirm")
                return
            self.key("Down" if not icon or n < 12 else "Right")
        raise RuntimeError(f"Could not identify highlighted menu item: {target}")

    @staticmethod
    def normal_language_screen(text):
        # Tesseract often returns francais/espanol without diacritics.
        plain = "".join(c for c in unicodedata.normalize("NFKD", text)
                        if not unicodedata.combining(c))
        return sum(word in plain for word in ("deutsch", "italiano", "francais", "espanol")) >= 3

    @staticmethod
    def factory_overlay(image):
        # The actual factory-mode dialog is a boxed modal centered on the
        # Language page, with its first row selected. Require its interior
        # and both border edges, independently of OCR text recognition.
        def mean(box):
            return ImageStat.Stat(image.crop(box)).mean[0]
        return (mean((200, 580, 800, 650)) > 205
                and mean((200, 850, 800, 870)) < 100
                and mean((200, 910, 800, 950)) > 205
                and mean((72, 610, 84, 1100)) < 180
                and mean((876, 610, 890, 1100)) < 180
                and mean((90, 1132, 870, 1144)) < 180)

    @staticmethod
    def clean_language_page(image):
        # A modal can leave the English selection and surrounding language
        # labels visible. Only confirm when the entire lower language list
        # has no additional wide dark selection and the lateral margins
        # are clear. Fail closed during an intermediate refresh.
        rows = image.crop((100, 520, 860, 1170)).resize((1, 650))
        run = 0
        for y in range(rows.height):
            run = run + 1 if rows.getpixel((0, y)) < 115 else 0
            if run >= 24:
                return False
        return (ImageStat.Stat(image.crop((25, 550, 55, 1120))).mean[0] > 215
                and ImageStat.Stat(image.crop((905, 550, 935, 1120))).mean[0] > 215)

    @staticmethod
    def language_confirmation(image):
        # The second, ordinary language dialog is different from the factory
        # modal: two horizontal buttons and English in the dialog body.
        # OCR only the actual dialog, not the underlying language list.
        def mean(box):
            return ImageStat.Stat(image.crop(box)).mean[0]

        if not (mean((72, 620, 84, 970)) < 180
                and mean((876, 620, 890, 970)) < 180
                and mean((100, 830, 850, 850)) < 205):
            return None

        def read(box):
            crop = image.crop(box)
            if ImageStat.Stat(crop).mean[0] < 130:
                crop = ImageOps.invert(crop)
            encoded = io.BytesIO()
            crop.save(encoded, format="PNG")
            return subprocess.run(
                ["tesseract", "stdin", "stdout", "--psm", "6"],
                input=encoded.getvalue(), check=True, capture_output=True,
                timeout=15,
            ).stdout.decode("utf-8").casefold().split()

        left, right = (100, 860, 450, 970), (510, 860, 840, 970)
        if (read((100, 645, 650, 815)) != ["language", "english"]
                or read(left) != ["cancel"] or read(right) != ["confirm"]):
            return None
        if mean(left) < 115 and mean(right) > 180:
            return "cancel"
        if mean(right) < 115 and mean(left) > 180:
            return "confirm"
        return None

    def setup(self):
        def home(text):
            return "bookshelf" in text and "settings" in text
        reentries = 0
        deadline = time.monotonic() + 480
        while time.monotonic() < deadline:
            image, labels, text = self.wait_screen(
                "first-boot", lambda t: home(t) or
                ("language" in t and "english" in t) or
                ("history" in t and "picsimlabwifi" in t and "test2.4g" in t) or "system update" in t or "first use" in t or "scan to open" in t or
                "scan to set up" in t or "quick start" in t or "hold back to skip" in t or ("wi-fi" in t and "scan" in t and "history" in t),
                timeout=150,
            )
            if home(text):
                print("Completed setup, confirmed pairing returns:", reentries, flush=True)
                return
            if ("history" in text and "scan" in text and "switch" in text and "wi-fi" in text
                    and "picsimlabwifi" not in text and "scanning" not in text and "2.4g" not in text
                    and ImageStat.Stat(image.crop((840,280,850,293))).mean[0] < 80
                    and ImageStat.Stat(image.crop((817,280,829,293))).mean[0] > 170
                    and ImageStat.Stat(image.crop((859,280,872,293))).mean[0] < 80
                    and ImageStat.Stat(image.crop((440,270,515,295))).mean[0] < 80):
                print("Wi-Fi switch selected and off; enabling it", flush=True)
                self.key("Confirm")
                self.wait_screen("radio-start", lambda t: "picsimlabwifi" in t and "scan again" in t, timeout=90)
                continue
            if "history" in text and "picsimlabwifi" in text and "test2.4g" in text and "scan" not in text:
                self.key("Back", hold_ms=450)
                self.page.wait_for_timeout(3500)
                continue
            if "system update" in text:
                if "system busy" in text:
                    print("First network check reported busy", flush=True)
                if "skip" in text and "checking" not in text:
                    self.key("Back", hold_ms=450)
                else:
                    self.page.wait_for_timeout(3000)
                continue
            if "language" in text and "english" in text:
                confirmation = self.language_confirmation(image)
                if confirmation == "confirm":
                    self.key("Confirm", hold_ms=450)
                elif confirmation == "cancel":
                    self.key("Down")
                elif self.factory_overlay(image):
                    print("Factory-mode overlay reproduced without input; dismissing with Back", flush=True)
                    self.key("Back")
                elif self.normal_language_screen(text) and self.clean_language_page(image):
                    # Wait for the late factory overlay to appear, and
                    # recheck the *same* frame on which we will act.
                    self.page.wait_for_timeout(2200)
                    fresh, labels, fresh_text = self.snapshot("language-confirm-guard")
                    if self.factory_overlay(fresh):
                        self.key("Back")
                    elif (self.normal_language_screen(fresh_text)
                          and self.clean_language_page(fresh)
                          and self.selected(fresh, labels, "english")):
                        self.key("Confirm")
                    else:
                        print("Language confirmation withheld: ambiguous screen", flush=True)
                else:
                    # OCR may omit accents or a row during a screen refresh.
                    # Never confirm a menu when the overlay status is uncertain.
                    self.page.wait_for_timeout(2000)
            elif "wi-fi" in text and "scan" in text and "history" in text and "back" in text:
                if "connecting" in text or "scanning" in text:
                    self.page.wait_for_timeout(4000)
                elif "picsimlabwifi" in text and reentries < 8 and not getattr(self, 'recovered', False):
                    self.key("Back", hold_ms=450)
                    self.wait_screen("leaving-scanner", lambda t: "scan to set up" in t and "skip" in t, timeout=60)
                    reentries += 1
                    print("Confirmed return to pairing", reentries, flush=True)
                elif "picsimlabwifi" in text:
                    if self.selected(image, labels, "picsimlabwifi"):
                        self.key("Confirm")
                        self.page.wait_for_timeout(6500)
                    else:
                        self.key("Down")
                        self.page.wait_for_timeout(1900)
                else:
                    self.page.wait_for_timeout(3000)
            elif ("quick start" in text or "hold back to skip" in text) and "hold back" in text and "skip" in text:
                self.key("Back", hold_ms=2500)
            elif "scan to set up" in text and "skip" in text:
                # Let the QR screen finish rendering before leaving pairing.
                self.page.wait_for_timeout(750)
                print('Leaving pairing for Wi-Fi', reentries, flush=True)
                self.key("Confirm")
                self.wait_screen("entering-scanner", lambda t: "history" in t and "scan" in t or "system update" in t, timeout=60)
                self.page.wait_for_timeout(3500)
            elif "first use" in text or "scan to open" in text:
                self.key("Back")
            else:
                self.page.wait_for_timeout(2000)
        raise RuntimeError("Initial setup did not reach Home")

    @staticmethod
    def update_wifi_selected(image, text):
        # Only join the emulator's documented open access point, and only
        # on the actual WLAN modal with its first row highlighted. Stock
        # uses a stippled selection here rather than an inverted black row.
        if not all(word in text for word in ("wlan", "picsimlabwifi", "espressif",
                                               "masseywifi", "scan again")):
            return False
        def mean(box):
            return ImageStat.Stat(image.crop(box)).mean[0]

        return (mean((72, 550, 84, 1140)) < 180
                and mean((876, 550, 890, 1140)) < 180
                and mean((570, 690, 740, 775)) + 30 < mean((570, 820, 740, 895))
                and mean((570, 690, 740, 775)) + 30 < mean((570, 945, 740, 1025)))

    @staticmethod
    def read_label(image, box):
        encoded = io.BytesIO()
        image.crop(box).save(encoded, format="PNG")
        return subprocess.run(["tesseract", "stdin", "stdout", "--psm", "7"],
                              input=encoded.getvalue(), check=True,
                              capture_output=True, timeout=15).stdout.decode("utf-8").casefold().strip()

    @classmethod
    def xtos_settings_row(cls, image, text, label, y):
        if not all(word in text for word in ("settings", "wallpaper", "saved wifi")):
            return False
        if not (ImageStat.Stat(image.crop((19, y, 27, y + 60))).mean[0] < 120
                and ImageStat.Stat(image.crop((933, y, 941, y + 60))).mean[0] < 120):
            return False
        # Sparse OCR drops labels inside the outlined selected row.
        return cls.read_label(image, (45, y - 3, 850, y + 62)) == label

    @classmethod
    def xtos_upgrade_row(cls, image, text):
        return cls.xtos_settings_row(image, text, "upgrade to new system", 428)

    @classmethod
    def xtos_wifi_action(cls, image, text):
        # Scan order varies. Only confirm the exact selected SSID, never a
        # position or a fuzzy match. Move one row and verify the next frame.
        if "scan results" not in text:
            return None
        rows = (265, 370, 475)
        selected = [i for i, y in enumerate(rows)
                    if all(min(ImageStat.Stat(image.crop((x, y, x + 3, y + 60))).mean[0]
                               for x in span) < 110 for span in (range(57, 68), range(890, 903)))]
        if len(selected) != 1:
            return None
        i = selected[0]
        y = rows[i]
        label = cls.read_label(image, (150, y - 15, 810, y + 65))
        if label == "picsimlabwifi":
            return "Confirm"
        if label in ("espressif", "masseywifi") and i < 2:
            return "Down"
        return None

    @classmethod
    def xtos_empty_wifi_keyboard(cls, image, text):
        return ("only supports 2.4g wifi" in text and "compatibility mode" in text
                and cls.read_label(image, (150, 580, 810, 650)) == "picsimlabwifi"
                and ImageStat.Stat(image.crop((100, 650, 860, 730))).mean[0] > 225)

    @classmethod
    def xtos_wifi_ok(cls, image, text):
        return (cls.xtos_empty_wifi_keyboard(image, text)
                and min(ImageStat.Stat(image.crop((a, 1175, a+3, 1248))).mean[0] for a in range(414, 428)) < 110
                and min(ImageStat.Stat(image.crop((a, 1175, a+3, 1248))).mean[0] for a in range(523, 537)) < 110
                and cls.read_label(image, (430, 1180, 520, 1244)) == "ok")

    @staticmethod
    def is_xtos_home(text):
        # Sparse OCR can lose the update banner when Settings is highlighted.
        # Both legitimate variants retain the book prompt and home key hints.
        return ("choose a book" in text and "back select" in text
                and "left right" in text
                and ("update now" in text or ("settings" in text and "cloud" in text)))

    @classmethod
    def xtos_language_ready(cls, image, text):
        # The old Language page has no English header. Sparse OCR may
        # misread the selected English row, so verify its actual geometry
        # and read only its inverted interior. Keep the modal guard.
        return (cls.normal_language_screen(text)
                and "back select" in text and "left right" in text
                and cls.clean_language_page(image)
                and not cls.factory_overlay(image)
                and ImageStat.Stat(image.crop((100, 350, 850, 430))).mean[0] < 115
                and cls.read_label(ImageOps.invert(image), (80, 350, 770, 435)) == "english")

    def xtos_first_boot(self):
        attempts = 0
        for _ in range(16):
            image, labels, text = self.wait_screen("xtos-first-boot", lambda t:
                self.is_xtos_home(t) or ("english" in t and self.normal_language_screen(t))
                or "first use" in t or "scan to download" in t, timeout=100)
            if self.is_xtos_home(text):
                return
            if "first use" in text or "scan to download" in text:
                self.key("Back")
            elif self.xtos_language_ready(image, text):
                # A physically correct screen stayed unchanged after short
                # pointer presses on the slower Actions runner. Wait for
                # a stable frame, then retry with bounded real holds,
                # alternating the public pointer and keyboard paths.
                self.page.wait_for_timeout(5000)
                fresh, _, fresh_text = self.snapshot("xtos-language-guard")
                if not self.xtos_language_ready(fresh, fresh_text):
                    continue
                if attempts == 2 and 'DSLEEP' not in self.console() and getattr(self, "input_frame", None):
                    self.input_frame.evaluate("() => {for (const reg of ['60008018','6000803c','6003100c','60031014','600312d8','60031010']) window.command('xp /1wx 0x'+reg); window.command('info status')}")
                    self.page.wait_for_timeout(1200)
                    print("XTOS: testing power wake after missed taps", flush=True)
                    self.key("Power", hold_ms=450)
                    self.page.wait_for_timeout(7000)
                    attempts += 1
                    continue
                if attempts == 4 and getattr(self, "input_frame", None):
                    # Control experiment: QEMU's native input handler releases
                    # this key after 120 virtual milliseconds, independent of
                    # browser wall time. This is diagnostic only, never a UI
                    # workaround and never changes the guest's firmware.
                    attempts += 1
                    print("XTOS language: virtual-duration control (120 ms)", flush=True)
                    self.input_frame.evaluate("() => window.command('sendkey ret 120')")
                    self.page.wait_for_timeout(5000)
                    self.input_sample("virtual-tap-settled", query=True)
                    self.save_input_trace()
                    self.snapshot("xtos-virtual-duration-control")
                    raise RuntimeError("XTOS public input did not advance; virtual-duration control recorded")
                if attempts >= 4:
                    raise RuntimeError("XTOS English remains selected after guarded input and virtual-duration control")
                hold = (350, 450, 600, 650)[attempts]
                keyboard = attempts % 2 == 1
                attempts += 1
                print(f"XTOS language: Confirm via {'keyboard' if keyboard else 'pointer'} for {hold} ms (attempt {attempts})", flush=True)
                self.input_sample(f"before-{attempts}")
                if keyboard:
                    self.page.keyboard.down("Enter")
                    try:
                        self.page.wait_for_timeout(hold)
                        self.input_sample(f"held-{attempts}", query=attempts == 4)
                        if attempts == 4:
                            self.page.wait_for_timeout(120)
                    finally:
                        self.page.keyboard.up("Enter")
                else:
                    self.key("Confirm", hold_ms=hold)
                self.input_sample(f"released-{attempts}", query=attempts >= 3)
                self.page.wait_for_timeout(5000)
                self.input_sample(f"settled-{attempts}")
                self.save_input_trace()
            else:
                self.page.wait_for_timeout(2000)
        raise RuntimeError("XTOS setup did not reach Home")

    def xtos_join_wifi(self):
        # The factory seed may retain TEST2.4G. Select the actual open guest
        # access point through stock Wi-Fi Setup before asking for the OTA.
        for _ in range(5):
            image, _, text = self.snapshot("xtos-wifi-setup-row")
            if self.xtos_settings_row(image, text, "wifi setup", 530):
                self.key("Confirm")
                break
            self.key("Down")
        else:
            raise RuntimeError("XTOS Wi-Fi Setup row not selected")
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            image, _, text = self.snapshot("xtos-scan-results")
            action = self.xtos_wifi_action(image, text)
            if action:
                self.key(action)
                if action == "Confirm":
                    break
            self.page.wait_for_timeout(2000)
        else:
            raise RuntimeError("XTOS open access point not selected")
        # Stock V7.2.5 also displays the password keyboard for an open AP.
        # The observed initial selection is r; vertical navigation traverses
        # f, v and SPC, then Right selects OK. Never enter a character.
        for _ in range(9):
            image, _, text = self.snapshot("xtos-wifi-keyboard")
            if not self.xtos_empty_wifi_keyboard(image, text):
                self.page.wait_for_timeout(1000)
                continue
            if self.xtos_wifi_ok(image, text):
                self.key("Confirm")
                break
            if (min(ImageStat.Stat(image.crop((a, 1175, a+3, 1248))).mean[0] for a in range(222, 236)) < 110
                    and min(ImageStat.Stat(image.crop((a, 1175, a+3, 1248))).mean[0] for a in range(358, 372)) < 110):
                self.key("Right")
            elif any(min(ImageStat.Stat(image.crop((a, y, a+3, y+65))).mean[0] for a in range(261, 277)) < 110
                     for y in (885, 985, 1085)):
                self.key("Down")
            else:
                raise RuntimeError("Unrecognized XTOS password keyboard selection")
        else:
            raise RuntimeError("XTOS open Wi-Fi password confirmation not selected")
        self.page.wait_for_timeout(6000)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            image, _, text = self.snapshot("xtos-wifi-return")
            if self.xtos_settings_row(image, text, "wifi setup", 530):
                self.key("Up")
                return
            if re.search(r"connection failed|connect failed|wrong password", text):
                raise RuntimeError("XTOS guest reported Wi-Fi connection failure")
            self.page.wait_for_timeout(2000)
        raise RuntimeError("XTOS did not return to Wi-Fi Setup after password confirmation")

    @staticmethod
    def xtos_conversion_selected(image, text):
        # The real 7.2.5 migration first displays a release-notes dialog
        # with Convert / Cancel / Update. Full-screen OCR omits this footer.
        # Convert preserves reading data; never skip it or confirm Cancel.
        if ("version:" not in text or not re.search(r"\b20\d{6}\b", text) or
                "reading data must be converted" not in text or
                image.size != (960, 1600)):
            return False
        footer = image.crop((100, 1290, 860, 1357))
        encoded = io.BytesIO()
        footer.save(encoded, format="PNG")
        words = subprocess.run(
            ["tesseract", "stdin", "stdout", "--psm", "7"],
            input=encoded.getvalue(), check=True, capture_output=True, timeout=15,
        ).stdout.decode("utf-8").casefold()
        if re.findall(r"[a-z]+", words) != ["convert", "cancel", "update"]:
            return False
        # Require the visible outline around the left button independently
        # of OCR. Check the sides, not the glyphs inside it.
        def mean(box):
            return ImageStat.Stat(image.crop(box)).mean[0]
        return (mean((95, 1285, 99, 1341)) < 115 and
                mean((367, 1285, 371, 1341)) < 115 and
                mean((120, 1259, 345, 1263)) < 115)

    def xtos_upgrade(self):
        # V7.2.5 has an outlined list selection, rather than Licorice's
        # inverted row. Require the exact highlighted upgrade row observed
        # in native screenshots; never confirm an unidentified menu.
        self.xtos_first_boot()
        for _ in range(7):
            image, _, text = self.snapshot("xtos-home")
            if not self.is_xtos_home(text):
                raise RuntimeError("Unexpected XTOS home screen")
            if ImageStat.Stat(image.crop((80, 1080, 430, 1300))).mean[0] < 115:
                self.key("Confirm")
                break
            self.key("Down")
        else:
            raise RuntimeError("XTOS Settings icon not selected")
        self.wait_screen("xtos-settings", lambda t: "upgrade to new system" in t and "wifi setup" in t)
        self.xtos_join_wifi()
        for _ in range(5):
            image, _, text = self.snapshot("xtos-upgrade-row")
            if self.xtos_upgrade_row(image, text):
                self.key("Confirm")
                break
            if self.xtos_settings_row(image, text, "wifi setup", 530):
                self.key("Up")
            else:
                raise RuntimeError("Unexpected XTOS row after Wi-Fi setup")
        else:
            raise RuntimeError("XTOS upgrade row not selected")
        deadline = time.monotonic() + 600
        negative = re.compile(r"update failed|check failed|connection failed|check the network")
        joined = confirmed = conversion_started = start_pressed = False
        while time.monotonic() < deadline:
            image, labels, text = self.snapshot("xtos-upgrade")
            if negative.search(text):
                raise RuntimeError("XTOS guest reported upgrade failure")
            if not joined and self.update_wifi_selected(image, text):
                self.key("Confirm")
                joined = True
            elif not conversion_started and self.xtos_conversion_selected(image, text):
                self.key("Confirm")
                offered_version = re.search(r"\b20\d{6}\b", text).group()
                conversion_started = True
            elif (conversion_started and not start_pressed and image.size == (960, 1600)
                  and "will convert" in text and "original data is not modified" in text
                  and "saved wifi networks" in text):
                buf = io.BytesIO()
                image.crop((175,1266,820,1361)).save(buf, format="PNG")
                words = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "7"],
                    input=buf.getvalue(), check=True, capture_output=True, timeout=15).stdout.lower()
                if (re.findall(rb"[a-z]+", words) == [b"start", b"back"] and
                    all(min(ImageStat.Stat(image.crop((x,1290,x+3,1340))).mean[0]
                            for x in span) < 115 for span in (range(214,236), range(399,421)))):
                    self.key("Confirm")
                    start_pressed = True
            elif (start_pressed and not confirmed and image.size == (960, 1600)
                  and "records were found" in text and "update directly" in text
                  and "restart the device manually" in text):
                buf = io.BytesIO()
                image.crop((175,1266,820,1361)).save(buf, format="PNG")
                words = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "7"],
                    input=buf.getvalue(), check=True, capture_output=True, timeout=15).stdout.lower()
                if (re.findall(rb"[a-z]+", words) == [b"update", b"back"] and
                    all(min(ImageStat.Stat(image.crop((x,1290,x+3,1340))).mean[0]
                            for x in span) < 115 for span in (range(194,212), range(449,467)))):
                    self.key("Confirm")
                    confirmed = True
            elif (not confirmed and "note" in text and "restart" in text and
                  "update" in text and "back" in text and "updating" not in text and
                  "successful" not in text):
                # The V7.2.5 update dialog has a visibly outlined Update
                # button on the left. Fail closed if OCR/geometry differs.
                for label, (x, y, r, b) in labels:
                    if label.strip() != "update" or y < 1150 or b > 1450 or r > 500:
                        continue
                    top, bottom = y + 3, b - 3
                    if bottom <= top:
                        continue
                    def edge(lo, hi):
                        return min((ImageStat.Stat(image.crop((a, top, a + 3, bottom))).mean[0]
                                    for a in range(max(0, lo), min(957, hi))), default=255)
                    if edge(x - 45, x - 3) < 115 and edge(r + 3, r + 45) < 115:
                        self.key("Confirm")
                        confirmed = True
                        break
            elif ((confirmed and conversion_started and "language" in text and "english" in text) or "system update successful" in text or
                  ("bookshelf" in text and "settings" in text)):
                self.page.wait_for_timeout(10000)
                self.setup()
                self.select("settings", icon=True)
                self.wait_screen("post-ota-settings", lambda t: "settings" in t and "bookshelf" not in t)
                self.select("about")
                _, _, about = self.wait_screen("post-ota-about", lambda t:
                    "about" in t and "licorice" in t and conversion_started and offered_version in t)
                console = self.console()
                hosts = sorted(set(re.findall(r"end-to-end TLS via configured relay for ([A-Za-z0-9.-]+)", console)))
                cdns = ("fw.cdn-xteink.com", "overseas-cdn-file.xteink.com",
                        "overseas-static-file.oss-ap-southeast-1.aliyuncs.com")
                if not any(h in hosts or re.search(r"GET " + re.escape(h) + r"/[^\s]+\.xota[^\n]*→ 200", console) for h in cdns):
                    raise RuntimeError("New version rendered but OTA transport evidence missing")
                result = {"result": "stock-ota-upgrade", "screen": about, "relay_hosts": hosts}
                (self.evidence / "result.json").write_text(json.dumps(result, indent=2) + "\n")
                print(json.dumps(result), flush=True)
                return
            self.page.wait_for_timeout(2000)
        raise RuntimeError("No verified stock OTA migration to Licorice")

    def update_check(self, at_about=False):
        if not at_about:
            self.setup()
            self.select("settings", icon=True)
            self.wait_screen("settings", lambda t: "settings" in t and "bookshelf" not in t)
            self.select("about")
        self.wait_screen("about", lambda t: "about" in t and "system update" in t)
        before = self.console().count("end-to-end TLS via configured relay for ")
        self.select("system update")
        # A successful WebSocket connection alone is not a successful TLS or
        # HTTP request. Require a positive result rendered by the stock guest.
        positive = re.compile(r"up.to.date|already.{0,30}latest|latest.{0,30}version|no.{0,15}update|new.{0,20}version|update available|download update")
        negative = re.compile(r"check failed|update failed|network error|check the network|connection failed")
        deadline = time.monotonic() + 180
        joined = False
        while time.monotonic() < deadline:
            image, _, text = self.snapshot("system-update")
            if not joined and self.update_wifi_selected(image, text):
                print("Joining the emulated PICSimLabWifi access point", flush=True)
                self.key("Confirm")
                joined = True
                # Association and DHCP can take several seconds in guest time.
                self.page.wait_for_timeout(4000)
                continue
            if negative.search(text) or "system busy" in text:
                raise RuntimeError("Stock firmware reports an update-check failure")
            console = self.console()
            offered = re.search(r"system update\s+(20\d{6})\s+20\d\d-\d\d-\d\dt\S+\s+\d+(?:\.\d+)?\s*mb\s+new features", text)
            if (positive.search(text) or offered) and console.count("end-to-end TLS via configured relay for ") > before:
                result = {"result": "stock-update-check", "screen": text,
                          "relay_hosts": sorted(set(re.findall(
                              r"end-to-end TLS via configured relay for ([A-Za-z0-9.-]+)", console)))}
                (self.evidence / "result.json").write_text(json.dumps(result, indent=2) + "\n")
                print(json.dumps(result), flush=True)
                if getattr(self, "recovered", False):
                    if not re.search(r"up.to.date", text) or "20261229" not in text:
                        raise RuntimeError("Recovered guest version or update state unverified")
                    print("Confirmed post-recovery Licorice 20261229 update check", flush=True)
                    return
                if at_about:
                    if "Guru Meditation" in console:
                        raise RuntimeError("Firmware panic observed")
                    return
                if not offered or "press ok to update" not in text:
                    raise RuntimeError("No explicit installation prompt")
                version = offered.group(1)
                self.key("Confirm")
                until = time.monotonic() + 3150
                dismissed = False
                while time.monotonic() < until:
                    _, _, t = self.snapshot("licorice-install")
                    if negative.search(t) or "download failed" in t:
                        raise RuntimeError("Installation failed")
                    if not dismissed and "download resources" in t and "done" in t and "downloaded" in t:
                        self.key("Confirm")
                        dismissed = True
                        continue
                    if "wi-fi" in t and "scan" in t and "history" in t and "back" in t:
                        self.key("Back")
                        continue
                    if "language" in t and "english" in t:
                        self.setup()
                        continue
                    if "bookshelf" in t and "settings" in t:
                        self.select("settings", icon=True)
                        self.wait_screen("new-settings", lambda t: "settings" in t and "bookshelf" not in t)
                        self.select("about")
                        _, _, about = self.wait_screen("new-version", lambda t: "licorice" in t and version in t)
                        print("Verified installed Licorice", version, flush=True)
                        return
                    self.page.wait_for_timeout(3000)
                raise RuntimeError("No verified Licorice installation")
            self.page.wait_for_timeout(2000)
        raise RuntimeError("No positive update-check result from stock firmware")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upgrade-from-xtos", action="store_true", help="require V7.2.5 to Licorice OTA migration")
    parser.add_argument("--url", required=True)
    parser.add_argument("--firmware", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--relay", default="ws://127.0.0.1:8765/")
    parser.add_argument("--browser", default=shutil.which("google-chrome") or shutil.which("chromium"))
    args = parser.parse_args()
    token = os.environ.get("RELAY_TOKEN")
    if not token or len(token) < 32 or not args.firmware.is_file() or not args.browser:
        parser.error("RELAY_TOKEN, firmware and Chromium are required")
    args.evidence.mkdir(parents=True, exist_ok=True)
    (args.evidence / "result.json").unlink(missing_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=args.browser, args=["--no-sandbox", "--disable-dev-shm-usage", "--enable-unsafe-swiftshader"])
        context = browser.new_context(viewport={"width": 1500, "height": 1000}, service_workers="block")
        page = context.new_page()
        smoke = StockBrowser(page, args.evidence, token)
        try:
            page.goto(args.url + "#tlsRelay=ws%3A%2F%2F127.0.0.1%3A8000%2Frelay&relayToken=" + token, wait_until="domcontentloaded")
            page.wait_for_function('window.einkQemu && document.querySelector("#setup-relay-url")', timeout=60000)
            page.wait_for_function('window.einkQemu.image()?.byteLength > 0', timeout=60000)
            for width in (390, 1024, 1450):
                page.set_viewport_size({"width":width,"height":970})
                page.locator("#network").click(timeout=5000)
                box = page.locator("#network-card").bounding_box()
                assert box and box["x"] >= 0 and box["x"] + box["width"] <= width
                assert page.locator("#setup-relay-url").is_visible()
                page.keyboard.press("Escape")
                assert not page.locator("#network-card").is_visible()
            page.set_viewport_size({"width": 1500, "height": 1000})
            assert page.locator('meta[name="einkxt-gateway"]').count() == 0
            page.locator("#flash").click()
            if not page.locator("#setup-relay-enabled").is_checked() or token in page.url:
                raise RuntimeError("The launch link did not import the private relay")
            if page.locator("#setup-relay-url").input_value() != "ws://127.0.0.1:8000/relay":
                raise RuntimeError("Unexpected same-origin relay endpoint")
            with page.expect_file_chooser() as picker:
                page.locator("#setup-choose").click()
            picker.value.set_files(str(args.firmware.resolve()))
            smoke.canvas.wait_for(timeout=90000)
            page.wait_for_function('document.querySelector("#console").textContent.includes("end-to-end TLS relay configured")', timeout=90000)
            if args.upgrade_from_xtos:
                smoke.start_input_trace()
                try:
                    smoke.xtos_upgrade()
                except GuestRecovery:
                    smoke.update_check()
                else:
                    if "Guru Meditation" in smoke.console():
                        raise RuntimeError("Unexpected panic")
                    smoke.update_check(at_about=True)
                if smoke.console().count("Guru Meditation") > int(getattr(smoke, "recovered", False)):
                    raise RuntimeError("Firmware panic observed during OTA")
                if smoke.console().count("synthetic Power held") != 1 + int(getattr(smoke, "recovered", False)):
                    raise RuntimeError("Unexpected cold start during guest OTA")
                if getattr(smoke, "recovered", False):
                    raise RuntimeError("Recovered panic still counts as a regression")
            else:
                smoke.update_check()
        finally:
            # Do not publish a screenshot of the configuration form or the
            # firmware itself. Panel captures contain only the guest display.
            try:
                (args.evidence / "guest-console.log").write_text(smoke.console(), encoding="utf-8")
                for line in smoke.console().splitlines():
                    if re.match(r"^(?:PC +: 0x|EXCVADDR: 0x|ELF file SHA256: |rst:0x|Host not enabled|Guru Meditation)", line):
                        print(line[:96], flush=True)
            except Exception:
                pass
            try:
                smoke.save_input_trace()
            except Exception:
                pass
            browser.close()


if __name__ == "__main__":
    main()
