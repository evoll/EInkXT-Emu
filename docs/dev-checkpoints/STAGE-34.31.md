# Stage 34.31 — Factory firmware compatibility across device profiles

Date: 2026-12-17
Repository: https://github.com/evoll/EInkXT-Emu
Branch: `feature/x4classic-stock-otadata-seed-stage34-25`
Tested emulator commit: `d8b5c02dd7c805db19432d17766e713a687b32f1`

## Coverage

Every emulator profile is covered by an unmodified application image in the
current WASM/QEMU artifact. CrossPoint Reader 2.1.0 provides matching builds
for X3, X4, X4 Classic, X4 Pro, and BOOX Picco; all five reached Home and
showed their expected panel sizes. The four XTEINK profiles also have factory
English firmware images. Those were booted separately to validate compatibility
with the vendor baseline rather than relying only on CrossPoint.

No physical device was used. Each test runs firmware in the emulator and
captures its panel from QEMU. `--turbo` is used only to shorten functional
checks, not to measure timing.

## CrossPoint matrix

The release app hashes were checked against the release assets before making
16 MiB profile flash images with `mkflash.py --machine <profile>`.

| Profile | App | SHA-256 | Result |
| --- | --- | --- | --- |
| X3 | `crosspoint-2.1.0-x3-x4.bin` | `84a98c7ec30b6577f15c9fa8dd83304b46952bff47e941ff794d428dc3021cb0` | Home, 528×792 |
| X4 | `crosspoint-2.1.0-x3-x4.bin` | `84a98c7ec30b6577f15c9fa8dd83304b46952bff47e941ff794d428dc3021cb0` | Home, 480×800 |
| X4 Classic | `crosspoint-2.1.0-x4c.bin` | `ec3eeadc15388c5eaf456c2ec2ebdeea0f16116c0286db70e77b9aee8ceec461` | Home, 480×800 |
| X4 Pro | `crosspoint-2.1.0-x4pro.bin` | `e815cb538285c64ec8c532bcb5b91fd327cfb2f83ae3174f2802fe005199b771` | Home, 480×800 |
| Picco | `crosspoint-2.1.0-picco.bin` | `197207c5549b967ff90e2e4e6b49b5e0e1ad62214ecc6dd335906c134f3f1d` | Home, 480×800 |

## XTEINK factory matrix

The factory English images were downloaded through the CrossPoint project's
stock firmware endpoint and kept outside the repository. SHA-256 values below
identify the exact local app inputs. The smoke runner composes/runs flash images
without changing the original files.

| Profile | App bytes | SHA-256 | First-run result |
| --- | ---: | --- | --- |
| X3 | 6,497,824 | `20b8bc9371f9f0c80f63b81df6a6326eb4c2076c77039863718193870533d817` | Language → First Use → Home |
| X4 | 6,205,984 | `c81680aa23aa835720acaa2698ae47e2a4f4d8e76da064987be7d07272805aec` | Language → First Use → Home |
| X4 Classic | 6,422,448 | `aa3abbbabd30bd8cba1ef200394e7842812d42091e5e2b284fd14010f14d0c07` | Language → First Use → Home → SD listing → TXT reader (`test file` marker) |
| X4 Pro | 6,250,640 | `f68533a8c55c55144303605e6497a0178215d477ec2642375814e00612afe087` | Region → Global → restart → English → app-binding screen → Home |

The X4 Pro runner uses QEMU's GT911 `tap` property to select Global, confirm
the required restart, keep the default English language, and dismiss the
app-binding screen. HMP keyboard input alone does not advance the region
selector. Picco is a BOOX profile and has no XTEINK factory app; its baseline
result is the matching CrossPoint Picco build above.

## Reproducible checks

`eink-qemu/wasm/profile-smoke.py` checks CrossPoint Home and panel geometry for
all five profiles. `eink-qemu/wasm/stock-profile-smoke.py` checks the factory
first-run UI for each XTEINK model. Example commands:

```sh
python3 eink-qemu/mkflash.py --machine x4classic x4c-stock-en.bin stock-x4c-flash.bin
python3 eink-qemu/wasm/stock-profile-smoke.py x4classic stock-x4c-flash.bin test-sd.img --reader-test
```

The reader test expects `SAMPLE.TXT` containing the default marker `test file`.
For an X4 Classic/Pro build that needs a different controller, compose and run
with the same `--panel` value, for example `--panel ssd1677`. The stock smoke
runner copies flash and SD images into a temporary directory before launching
QEMU. Screenshots, OCR text, and logs stay in the local evidence folder;
stock/vendor images and cards are not committed or included in releases.

## Build and CI

Artifact tested: `eink-qemu-gd8b5c02d-wasm`, Actions run `50105521149`, from
commit `d8b5c02dd7c805db19432d17766e713a687b32f1`. ZIP SHA-256:
`e4dfaea3fa2040f7a2654b8c0292158d8fd38ba1c4707acc7e0fc3e36045d1a0`.
The run's WASM and Linux Xtensa jobs succeeded. Some macOS builds were still
running/cancelled when this checkpoint was prepared; no full-matrix pass is
claimed here.

Screenshots prove the app startup screens and the expected emulated UI only.
They do not measure physical refresh timing or prove features beyond the
emulated hardware model.


## Current PR artifact retest — CrossPoint development build

Date: 2026-12-17. The emulator WASM artifact from Actions run
[50146477015](https://github.com/evoll/EInkXT-Emu/actions/runs/50146477015)
was built from PR code commit `647279840c50b8d74643c8e4bc7d26701e396b49`
(its merge ref includes the same emulator code). The firmware came from
CrossPoint CI run
[50144289863](https://github.com/crosspoint-reader/crosspoint-reader/actions/runs/50144289863),
source commit `36156d4a7972cacad1a4426808ca91a597711149`; its build string
identifies `2.1.0-dev-develop-36156d4`. These are development builds, separate
from the 2.1.0 stable firmware tested above.

| Profile | App size | App SHA-256 | Result on PR artifact |
| --- | ---: | --- | --- |
| X3 | 3,659,733 bytes | `d55b5b9c564c6457f044957ff6f59c256a659f94e31913fdb406eb22c1006ded` | Home, 528×792 |
| X4 | 3,659,733 bytes | `d55b5b9c564c6457f044957ff6f59c256a659f94e31913fdb406eb22c1006ded` | Home, 480×800 |
| X4 Classic | 3,779,092 bytes | `5479a39889ae11fab35098016f04570a05855c9b12108247687bddea742f5eee` | Home, 480×800 |
| X4 Pro | 3,793,069 bytes | `c75d201c38b99ae2fa5f59cde766c106e42aac6b4f3b86c6d98330d288c03363` | Home, 480×800 |
| Picco | 3,792,187 bytes | `09083a6fc6283f0ca519cd41cb8b1479d098f3930587b1a1f410ef9a153a7f8d` | Home, 480×800 |

Each app was composed with `mkflash.py --machine <profile>` and checked by
`wasm/profile-smoke.py` with OCR and panel-size assertions. The shared empty
64 MiB FAT32 card had SHA-256
`99761ba7ab9297bd1df7f3a743ac620fa503765406d0c3c6fa21d1b9f162909a`;
its FAT32 layout parsed successfully in the repository's `FAT.open()` reader.
This rerun confirms the CrossPoint Home path across all five profiles on the
current PR code. The XTEINK factory matrix for X3, X4, and X4 Pro still needs a
fresh screen-level run on the current artifact. A second X4 Classic app input
has since been tested with the SSD1677 controller selection below. The separate
inkMOD 1.1.11 Pro null-framebuffer fault is tracked in
[INKMOD-1.1.11.md](INKMOD-1.1.11.md).


## Current PR artifact retest — alternate X4 Classic stock app / SSD1677

The user-provided `x4c-stock-en.bin` is 6,420,128 bytes with SHA-256
`607a6ea1943fd40b8204e1df5aeafeaaeb7011292697ef745fc6557ba6227f06`. It is
different from the earlier X4 Classic app in the matrix above (6,422,448 bytes,
SHA-256 `aa3abbbabd30bd8cba1ef200394e7842812d42091e5e2b284fd14010f14d0c07`).

On the PR WASM artifact from run [50146477015](https://github.com/evoll/EInkXT-Emu/actions/runs/50146477015),
the alternate app rendered blank with the default UC8279-68 selection. When the
flash image was composed with the SSD1677 screen type and QEMU used SSD1677, the
stock app reached Language → First Use → Home. With a 64 MiB FAT32 card holding
`SAMPLE.TXT`, it listed the file, opened it, and rendered the text. The reader
smoke passed using the marker `stock firmware SD smoke`. This demonstrates that
the app boots in the matching SSD1677 emulation path; it does not identify the
physical panel in the user's device or establish that every X4 Classic stock
build uses SSD1677.

Reproduce with the panel argument on both image composition and execution:

```sh
python3 eink-qemu/mkflash.py --machine x4classic --panel ssd1677 \\
  x4c-stock-en.bin stock-x4c-ssd1677.flash.bin
python3 eink-qemu/wasm/stock-profile-smoke.py x4classic \\
  stock-x4c-ssd1677.flash.bin test-sd.img --panel ssd1677 \\
  --reader-test --marker "stock firmware SD smoke"
```

The smoke runner now accepts `--panel {uc8179,uc8279-68,ssd1677}` for X4 Classic
and X4 Pro. It leaves the profile's default panel in place when the option is
omitted. Firmware inputs and screenshot evidence remain outside the repository.


## Current PR artifact — browser graphical smoke

The WASM package built from PR head `95db38567405b00d6d51c1841c32420f74e6e9a2`
was also launched through the browser UI in headless Chromium with a visible
rendered viewport. The 1440×1000 desktop and 390×844 mobile layouts loaded
without page errors or horizontal overflow; `crossOriginIsolated` was true.
With the user-provided alternate X4 Classic application and SSD1677 selected,
the browser emulator rendered the firmware's Language screen and reported
`Ready` after the display settled. This is a visual first-run check only; the
Node smoke result above separately covers Home and SD/TXT reading. Screenshots
were kept in temporary local test evidence and were not committed.


## Current artifact retest — restored user firmware images

The WASM artifact `eink-qemu-g138095a4-wasm` from Actions run
[50174528217](https://github.com/evoll/EInkXT-Emu/actions/runs/50174528217)
was tested with user-provided inputs restored from Library after the temporary
workspace was pruned. The artifact ZIP SHA-256 is
`aaf8ef7ad2256b9a3ff50542a7b86995f9349b660f856092792b17c04176843a`.

The alternate X4 Classic application is 6,420,128 bytes, SHA-256
`607a6ea1943fd40b8204e1df5aeafeaaeb7011292697ef745fc6557ba6227f06`.
Composed with `mkflash.py --machine x4classic --panel ssd1677`, the 16 MiB
flash image SHA-256 is
`bc1fc5da6b3b864c55b7afee5660fb0479ede5609a86bacdba33dc19cd3b20fa`.
The current-artifact `stock-profile-smoke.py` run with a blank FAT32 card and
SSD1677 reached Language → First Use → Home. The Node smoke used Turbo pacing;
it verifies guest screens, not physical refresh timing.

The supplied Pro image is inkMOD 1.1.11, 4,428,576 bytes,
SHA-256 `e8c005041aa78976ba0e63067132c861d7e3d7f1f85b015b4d3c132fb3910146`.
On the X4 Pro profile with SSD1677, the current artifact reproduced the known
Core 1 `LoadProhibited` at `EXCVADDR=0x000060f0`; OCR did not find the region
screen. This is the known inkMOD guest failure, not a factory-image result.
See [INKMOD-1.1.11.md](INKMOD-1.1.11.md).

These fresh runs update the X4 Classic alternate-app and inkMOD Pro evidence.
The full XTEINK factory first-run matrix for X3, X4, Classic, and Pro remains
the earlier run recorded above; the Pro image retested here is inkMOD, not the
vendor factory firmware. No firmware binaries or screenshots were committed.

## Stock smoke panic diagnostics

The XTEINK stock smoke runner now checks recent guest console output after
captures and fails immediately on an ESP32 Guru Meditation, an ESP-IDF
`assert failed:`, or `abort() was called`. Its error includes the recent guest
output, so a firmware panic is reported directly instead of being misreported
as a timeout waiting for the next screen. Python syntax and the fail-fast path
were checked with a pseudo-terminal input; the supplied inkMOD 1.1.11 Pro image
was rerun on the current WASM artifact and now reports the Core 1
`LoadProhibited` with `EXCVADDR=0x000060f0` panic directly. This confirms diagnosis
speed only; it does not fix that firmware-side null framebuffer fault.

## Live latest factory-firmware matrix

The stock updater now serves plain app images for four XTEINK profiles through
[CrossPoint's stock-firmware API](https://crosspointreader.com/api/firmware/stock).
The live metadata endpoint reported these English versions on 2026-12-18:
X3 `V6.5.5`, X4 `V6.5.5`, X4 Classic `V7.2.5`, and X4 Pro `V7.6.8`. The
Classic and Pro update sources are encrypted XOTA packages; the public API
returns the decrypted ESP app and its `X-Firmware-Version` response header.

Added `eink-qemu/wasm/stock-latest-smoke.sh` to fetch those current images,
compose matching 16 MiB profile flashes (SSD1677 for Classic and Pro), create a
blank FAT32 card, and run the first-boot smoke for X3, X4, Classic, and Pro.
Downloaded firmware and composed flashes live in a temporary directory and
are deleted at exit. The script prints each version, byte count and SHA-256;
screenshots, OCR, and QEMU logs go under `build-wasm/evidence/stock-latest`.
Run it after building the WASM package with Node.js, Tesseract, dosfstools,
curl, and Python 3 installed:

```sh
bash eink-qemu/wasm/stock-latest-smoke.sh
```

The script passed `bash -n`. The live version metadata was verified, but a
full latest-firmware run has not yet been performed: the firmware binaries
were not downloaded into this restricted shell environment. These are mutable
upstream builds; the printed hashes identify the exact tested inputs, but they
do not replace a pinned historical test set. No firmware binaries are checked
into the repository or kept in smoke evidence.
