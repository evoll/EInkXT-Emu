"""Native Windows stock test. Use the same OCR checks as the browser."""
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

import socket,sys
class Native:
    def __init__(self):
        self.evidence=out
        self.sequence=0
    def key(self,name,hold_ms=250):
        code={'Confirm':'ret','Back':'esc','Down':'down','Up':'up','Right':'right','Left':'left'}[name]
        print('key',code,flush=True)
        qmp('send-key',keys=[{'type':'qcode','data':code}],**{'hold-time':hold_ms})
        time.sleep(2)
    def console(self):
        return ''
    def snapshot(self, step):
        self.sequence += 1
        stem = self.evidence / f"{self.sequence:03d}-{step}"
        tmp=out/'panel.ppm'
        qmp('screendump',filename=str(tmp),device='panel',format='ppm')
        raw=tmp.read_bytes()
        image = Image.open(io.BytesIO(raw)).convert("L")
        if image.width>image.height: image=image.transpose(Image.Transpose.ROTATE_270)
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


    def wait_screen(self, step, predicate, timeout=90):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            image, labels, text = self.snapshot(step)
            if predicate(text):
                return image, labels, text
            time.sleep(2000/1000)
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
        for _ in range(16):
            image, _, text = self.wait_screen(
                "first-boot", lambda t: home(t) or
                ("language" in t and "english" in t) or
                "first use" in t or "scan to open" in t or
                "scan to set up" in t or "quick start" in t or "hold back to skip" in t or ("wi-fi" in t and "scan" in t and "history" in t),
                timeout=150,
            )
            if home(text):
                return
            if "language" in text and "english" in text:
                confirmation = self.language_confirmation(image)
                if confirmation == "confirm":
                    self.key("Confirm")
                elif confirmation == "cancel":
                    self.key("Down")
                elif self.factory_overlay(image):
                    print("Factory-mode overlay reproduced without input; dismissing with Back", flush=True)
                    self.key("Back")
                elif self.normal_language_screen(text) and self.clean_language_page(image):
                    # Wait for the late factory overlay to appear, and
                    # recheck the *same* frame on which we will act.
                    time.sleep(2200/1000)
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
                    time.sleep(2000/1000)
            elif "wi-fi" in text and "scan" in text and "history" in text and "back" in text:
                self.key("Back")
            elif ("quick start" in text or "hold back to skip" in text) and "hold back" in text and "skip" in text:
                self.key("Back", hold_ms=2500)
            elif "scan to set up" in text and "skip" in text:
                self.key("Confirm")
            elif "first use" in text or "scan to open" in text:
                self.key("Back")
            else:
                time.sleep(2000/1000)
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


    def update_check(self):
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
                time.sleep(4000/1000)
                continue
            if negative.search(text):
                raise RuntimeError("Stock firmware reports an update-check failure")
            console = self.console()
            offered = re.search(r"system update\s+(20\d{6})\s+20\d\d-\d\d-\d\dt\S+\s+\d+(?:\.\d+)?\s*mb\s+new features", text)
            if (positive.search(text) or offered):
                result = {"result": "stock-update-check", "screen": text,
                          "relay_hosts": sorted(set(re.findall(
                              r"end-to-end TLS via configured relay for ([A-Za-z0-9.-]+)", console)))}
                (self.evidence / "result.json").write_text(json.dumps(result, indent=2) + "\n")
                print(json.dumps(result), flush=True)
                if not offered or "press ok to update" not in text:
                    raise RuntimeError("No explicit installation prompt")
                version = offered.group(1)
                self.key("Confirm")
                until = time.monotonic() + 900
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
                    time.sleep(3000/1000)
                raise RuntimeError("No verified Licorice installation")
            time.sleep(2000/1000)
        raise RuntimeError("No positive update-check result from stock firmware")



p=argparse.ArgumentParser()
p.add_argument('--qemu',type=Path,required=True)
p.add_argument('--firmware',type=Path,required=True)
p.add_argument('--sd',type=Path,required=True)
p.add_argument('--evidence',type=Path,required=True)
p.add_argument('--rom-dir',type=Path)
p.add_argument('--offline',action='store_true')
p.add_argument('--pace',type=int,default=500)
a=p.parse_args()
out=a.evidence.resolve();out.mkdir(parents=True,exist_ok=True)
root=Path.cwd()
shutil.copyfile(a.firmware,out/'flash.bin')
shutil.copyfile(a.sd,out/'sd.img')
with socket.socket() as reserve:
    reserve.bind(('127.0.0.1',0))
    port=reserve.getsockname()[1]
args=[str(a.qemu.resolve()),'-machine','x4classic,panel=uc8279-68','-icount','shift=0,sleep=on','-display','none','-qmp',f'tcp:127.0.0.1:{port},server=on,wait=off','-net','nic,netdev=nat,model=esp32_wifi','-object',f'filter-dump,id=cap,netdev=nat,file={out}/trace.pcap','-netdev','user,id=nat'+(',restrict=on' if a.offline else ''),'-drive',f'file={out}/flash.bin,if=mtd,format=raw','-drive',f'file={out}/sd.img,if=sd,format=raw,id=sd-card','-chardev','stdio,id=cdc,mux=off','-serial','null','-global','driver=misc.esp32s3.usb_serial_jtag,property=chardev,value=cdc']
if a.rom_dir: args+=['-L',str(a.rom_dir.resolve())]
for g in ['driver=ssi.esp32s3.gpspi,property=transaction-overhead-us,value=0','driver=ssi.esp32s3.gpspi,property=transaction-overhead-ns,value=0','driver=ssi.esp32s3.gpspi,property=buffer-overhead-ns,value=0','driver=ssi.esp32s3.gpspi,property=zero-wire-time,value=on','dwc_sdmmc.timing=off',f'esp32_wifi.rx-frame-us={a.pace}','uc8179.frame-us=1','uc8179.pon-ms=1','uc8179.pof-ms=1','uc8179.busy-ms=1','uc8179.ghosting=off']:
    args+=['-global',g]
with (out/'guest.log').open('wb') as log:
    proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
    try:
        until=time.monotonic()+15
        while True:
            try: sock=socket.create_connection(('127.0.0.1',port),timeout=10);break
            except OSError:
                if proc.poll() is not None or time.monotonic()>until:raise
                time.sleep(.2)
        with sock,sock.makefile('rwb',buffering=0) as f:
            def receive():
                return json.loads(f.readline())
            receive()
            def qmp(cmd,**kwargs):
                f.write(json.dumps({'execute':cmd,'arguments':kwargs}).encode()+b'\n')
                while True:
                    r=receive()
                    if 'error' in r:raise RuntimeError(r)
                    if 'return' in r:return r['return']
            qmp('qmp_capabilities')
            Native().update_check()
    finally:
        proc.terminate();proc.wait(timeout=10)
        for file in ['sd.img','flash.bin','trace.pcap','panel.ppm']:
            (out/file).unlink(missing_ok=True)
