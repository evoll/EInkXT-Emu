# HTTP download compatibility investigation

Native QEMU passes HTTPS bytes through libslirp. It cannot change HTTP headers
inside TLS without terminating the guest's TLS connection. Browser Wi-Fi uses
Fetch and constructs a new HTTP response, so the two paths expose different
headers to firmware.

The native regression test exercises a local HTTP redirect, a long response
header and a 5,522,000-byte TLS response through the actual emulated Wi-Fi DMA
and libslirp. Run it after building QEMU:

```sh
QEMU_XTENSA="$PWD/build/qemu-system-xtensa" \
  python3 -m unittest eink-qemu.tests.test_native_network.NativeNetwork.test_redirect_to_tls_stream -v
```

The test uses a synthetic TCP station and a local test certificate. It does
not verify a real firmware's TLS implementation or Windows networking.

## Optional FreeInk SDK source patch

The CrossPoint 2.0.0 source pins FreeInk SDK at
`5e94fe7480f019c89fbf691aef87523eb1b46704`. Its HTTP parser rejects
lines longer than 4096 bytes. A GitHub release response observed through the
investigation environment's HTTPS proxy contained a 4204-byte CSP header.
Whether the Windows user's response contains that same header has not been
verified. The SDK host regression reproduces status -1 with a long optional
header and succeeds with the patch. Redirect and framing headers remain
bounded and are never accepted in truncated form.

The patch is for building compatible firmware from source. It does not modify
existing firmware binaries and is never applied to network traffic. It cannot
repair other firmware's HTTP parsers. Apply it in the firmware's
`freeink-sdk` checkout at the pinned revision:

```sh
git -C freeink-sdk apply /path/to/freeink-secure-http-headers.patch
```

To run the regression against that SDK checkout:

```sh
sdk="$PWD/freeink-sdk/libs/network/SecureNet"
c++ -std=c++17 -Wall -Wextra -Werror -I"$sdk/test/host/stubs" -I"$sdk/include" \
  /path/to/test_freeink_headers.cpp -o /tmp/test-freeink-headers
/tmp/test-freeink-headers
```

The unpatched SDK fails this test. Rebuild and install the firmware to use
the source patch. Other failures require the firmware's detailed transport
logs and a packet capture where available.
