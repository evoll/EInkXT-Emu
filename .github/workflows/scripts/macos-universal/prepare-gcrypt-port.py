#!/usr/bin/env python3
"""Prepare the pinned libgcrypt port with portable MPI on the x86_64 slice."""
import pathlib
import shutil
import sys


def prepare(source: pathlib.Path, destination: pathlib.Path) -> None:
    shutil.copytree(source, destination, dirs_exist_ok=True)
    port = destination / "portfile.cmake"
    text = port.read_text(encoding="utf-8")
    anchor = "vcpkg_make_configure("
    if text.count(anchor) != 1 or text.count("        --disable-doc") != 1:
        raise RuntimeError("Pinned libgcrypt port changed; review the portable build options")
    text = text.replace(anchor, """# The x86_64 slice is cross-built on Apple Silicon. Its assembly objects
# failed to provide the MPI symbols required by the static archive.
set(eink_gcrypt_options)
if(VCPKG_TARGET_ARCHITECTURE STREQUAL "x64")
    list(APPEND eink_gcrypt_options --disable-asm)
endif()

vcpkg_make_configure(""")
    text = text.replace("        --disable-doc", "        --disable-doc\n        ${eink_gcrypt_options}")
    port.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    prepare(pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]))
