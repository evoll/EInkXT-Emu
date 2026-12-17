# Stage 34.31 — Factory firmware compatibility across device profiles

Date: 2026-12-17
Repository: https://github.com/evoll/eink-qemu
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
Both scripts copy flash and SD images into a temporary directory before
launching QEMU. Screenshots, OCR text, and logs stay in the local evidence
folder; stock/vendor images and cards are not committed or included in releases.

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
