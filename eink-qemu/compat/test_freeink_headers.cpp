// Host regression for the optional FreeInk SDK compatibility patch.
// Uses the SDK's own scripted WiFiClient. No network or TLS interception.
#include <ResumableFetch.h>
#include <cassert>
#include <cstdio>
namespace freeink {
SecureClient::~SecureClient() = default;
void SecureClient::setCACert(const char*) {}
void SecureClient::setInsecure() {}
int SecureClient::connect(IPAddress, uint16_t) { return 0; }
int SecureClient::connect(const char*, uint16_t) { return 0; }
size_t SecureClient::write(uint8_t) { return 0; }
size_t SecureClient::write(const uint8_t*, size_t) { return 0; }
int SecureClient::available() { return 0; }
int SecureClient::read() { return -1; }
int SecureClient::read(uint8_t*, size_t) { return -1; }
int SecureClient::peek() { return -1; }
void SecureClient::flush() {}
void SecureClient::stop() {}
uint8_t SecureClient::connected() { return 0; }
bool SecureClient::tls13Available() { return false; }
bool hostResolves(const char*) { return true; }
}
int main() {
  const std::string policy(4204, 'x');
  FakeNet::replies() = {
    "HTTP/1.1 302 Found\r\nContent-Security-Policy: " + policy +
    "\r\nLocation: http://second/firmware\r\nContent-Length: 0\r\n\r\n",
    "HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nabc"
  };
  std::string body;
  freeink::FetchSink sink;
  sink.write = [&](const uint8_t* data, size_t n) {
    body.append(reinterpret_cast<const char*>(data), n);
    return true;
  };
  auto result = freeink::fetchResumable("http://first/release", {}, nullptr, sink);
  if (!result.complete || body != "abc") {
    std::fprintf(stderr, "long optional header failed: status=%d bytes=%zu\n",
                 result.status, body.size());
    return 1;
  }
  // Truncated redirect targets must never be followed.
  FakeNet::replies() = {"HTTP/1.1 302 Found\r\nLocation: http://second/" +
                        policy + "\r\nContent-Length: 0\r\n\r\n"};
  freeink::SecureHttpClient http;
  assert(http.begin("http://first/release"));
  assert(http.GET() < 0);
  std::puts("long optional headers and oversized redirects checked");
}
