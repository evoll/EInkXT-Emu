"""Dependencies opened with dlopen() while staging the macOS QEMU bundle."""

import os


def dlopen_dependencies(base, resolved_path):
    """Return (source dylib, bundled name) pairs not visible to otool -L."""
    if (base == 'libSDL2-2.0.0.dylib'
            and '/Cellar/sdl2-compat/' in os.path.realpath(resolved_path)):
        # Homebrew's sdl2-compat opens SDL3 in its load-time initializer.
        # Native upstream SDL2 has the same install name but does not need it.
        return [('libSDL3.0.dylib', 'libSDL3.dylib')]
    return []
