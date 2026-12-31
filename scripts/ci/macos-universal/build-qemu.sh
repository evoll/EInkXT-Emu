#!/usr/bin/env bash
# Build both slices on ARM or a single native slice using isolated static libraries.
set -euo pipefail
root=$(cd "$(dirname "$0")/../../.." && pwd)
scripts="$root/scripts/ci/macos-universal"
work=${RUNNER_TEMP:-${TMPDIR:-/tmp}}/eink-universal
vcpkg="$work/vcpkg"
mkdir -p "$work"
host=$(uname -m)
mode=${1:-both}
case "$host:$mode" in
  arm64:both) pairs="arm64:arm64-eink x86_64:x64-eink"; host_triplet=arm64-osx ;;
  arm64:arm64) pairs="arm64:arm64-eink"; host_triplet=arm64-osx ;;
  x86_64:x86_64) pairs="x86_64:x64-eink"; host_triplet=x64-osx ;;
  *) echo "Unsupported macOS host/mode: $host/$mode" >&2; exit 1 ;;
esac

# Never let QEMU rediscover a broken provider pyenv shim after dependency installation.
python=${EINK_BUILD_PYTHON:-$(command -v python3)}
[[ "$python" == /* && -x "$python" ]] || { echo "Invalid build Python" >&2; exit 1; }
"$python" -I -c 'import ssl, sys; print(sys.executable, ssl.OPENSSL_VERSION)'

# Pin the ports and their build helpers together.
vcpkg_revision=4a8137c3f270e790e83bf168ca4e7ddd3833e27e
if [[ ! -x "$vcpkg/vcpkg" ]]; then
  git init "$vcpkg"
  git -C "$vcpkg" remote add origin https://github.com/microsoft/vcpkg.git
  git -C "$vcpkg" fetch --depth 1 origin "$vcpkg_revision"
  git -C "$vcpkg" checkout --detach FETCH_HEAD
  "$vcpkg/bootstrap-vcpkg.sh" -disableMetrics
fi
[[ $(git -C "$vcpkg" rev-parse HEAD) == "$vcpkg_revision" ]]
export VCPKG_MAX_CONCURRENCY=${VCPKG_MAX_CONCURRENCY:-3}
export VCPKG_DEFAULT_BINARY_CACHE="${VCPKG_DEFAULT_BINARY_CACHE:-$work/cache}"
mkdir -p "$VCPKG_DEFAULT_BINARY_CACHE"
"$python" "$scripts/prepare-gcrypt-port.py" "$vcpkg/ports/libgcrypt" "$work/overlay-ports/libgcrypt"
for pair in $pairs; do
  triplet=${pair#*:}
  "$vcpkg/vcpkg" install glib libgcrypt libpng libslirp pixman sdl2 \
    --triplet "$triplet" --host-triplet "$host_triplet" \
    --overlay-triplets="$scripts/triplets" --overlay-ports="$work/overlay-ports" \
    --x-install-root="$work/installed"
done

# Meson asks pkg-config for both public and private static link flags. Keep
# Homebrew libraries out of the target dependency search path.
pkg=$(command -v pkg-config)
cat > "$work/pkg-config-static" <<WRAPPER
#!/bin/sh
exec "$pkg" --static "\$@"
WRAPPER
chmod +x "$work/pkg-config-static"
export PKG_CONFIG="$work/pkg-config-static"
for pair in $pairs; do
  arch=${pair%%:*}
  triplet=${pair#*:}
  prefix="$work/installed/$triplet"
  export PKG_CONFIG_LIBDIR="$prefix/lib/pkgconfig:$prefix/share/pkgconfig"
  unset PKG_CONFIG_PATH
  export CFLAGS="-arch $arch -mmacosx-version-min=12.3 -I$prefix/include"
  export CXXFLAGS="$CFLAGS"
  export OBJCFLAGS="$CFLAGS"
  export LDFLAGS="-arch $arch -mmacosx-version-min=12.3 -L$prefix/lib"
  for dep in glib-2.0 libgcrypt libpng slirp pixman-1 sdl2; do
    "$PKG_CONFIG" --modversion "$dep"
  done
  mkdir -p "$work/build-$arch"
  (
    cd "$work/build-$arch"
    # macOS ships Bash 3.2, where expanding an empty array under
    # nounset fails. Positional arguments also handle the native slice.
    set --
    if [[ $arch != "$host" ]]; then
      set -- --cross-prefix= --cpu=x86_64 --host-cc=clang
    fi
    "$root/configure" "$@" --python="$python" --cc=clang --cxx=clang++ --objcc=clang \
      --bindir=bin --datadir=share/qemu --prefix="$work/qemu-$arch" \
      --target-list=xtensa-softmmu,riscv32-softmmu --with-suffix= \
      --with-pkgversion="${VERSION:-dev}" --without-default-features \
      --enable-fdt=internal --enable-gcrypt --enable-sdl --enable-pixman \
      --enable-plugins --enable-png --enable-slirp --enable-vmnet \
      --enable-stack-protector --disable-werror --disable-rust
    ninja -j "${BUILD_JOBS:-3}"
    ninja install
  )
done
echo "QEMU slices installed in $work"
