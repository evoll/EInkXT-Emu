"""Wi-Fi DMA and frame bounds, without firmware or external network traffic."""
import importlib
import os
from pathlib import Path
import socket
import struct
import time
import unittest
from unittest.mock import patch

boot = importlib.import_module('eink-qemu.tests.test_x4pro_boot')
WIFI = 0x60033000
DESC, BUFFER = 0x3FC90000, 0x3FC91000


class WifiHarness(boot.StockBootHarness):
    extra_qemu_args = ['-nic', 'user,model=esp32_wifi', '-d', 'guest_errors']

    def post(self, packet):
        self.command(f'write {BUFFER:#x} {len(packet)} 0x{packet.hex()}')
        self.write(DESC, (1 << 31) | (len(packet) << 12) | len(packet))
        self.write(DESC + 4, BUFFER)
        self.write(DESC + 8, 0)
        self.write(WIFI + 0xd08, (1 << 31) | (DESC & 0xfffff))
        self.assertEqual(self.read(WIFI + 0xd14), 1)
        self.assertIsNone(self.proc.poll())

    def link_rx(self, desc):
        self.write(WIFI + 0x88, desc)
        self.write(WIFI + 0x84, 1 << 31)

    def errors(self):
        self.err.seek(0)
        return self.err.read().decode(errors='replace')


class WifiDMA(WifiHarness):
    def test_idf_wifi_mac_reset_before_cpu_restart(self):
        reset = 0x60026018  # SYSCON_WIFI_RST_EN_REG
        for _ in range(2):
            self.link_rx(DESC)
            self.post(bytes(4095))
            self.write(reset, 1 << 1)
            self.assertEqual(self.read(WIFI + 0x88), DESC)
            self.assertTrue(self.read(WIFI + 0xc3c) & 0x80)
            self.write(reset, self.read(reset) | (1 << 2))
            self.assertEqual(self.read(reset), 6)
            self.write(reset, 0)
            self.assertEqual(self.read(WIFI + 0x88), 0)
            self.assertEqual(self.read(WIFI + 0xc3c), 0)

    def test_reset_clears_pending_dma_interrupt(self):
        self.post(bytes(4095))
        self.assertTrue(self.read(WIFI + 0xc3c) & 0x80)
        self.write(0x60008000, 1 << 31)  # RTC_CNTL_OPTIONS0.SW_SYS_RESET
        self.qmp('query-status')
        self.assertEqual(self.read(WIFI + 0xc3c), 0)
        self.post(bytes(4095))
        self.assertTrue(self.read(WIFI + 0xc3c) & 0x80)
        self.qmp('system_reset')
        self.qmp('query-status')
        self.assertEqual(self.read(WIFI + 0xc3c), 0)
        self.post(bytes(4095))
        self.assertTrue(self.read(WIFI + 0xc3c) & 0x80)

    def test_oversized_tx_descriptor_is_dropped(self):
        self.post(bytes(4095))
        self.assertIn('Wi-Fi TX frame too long', self.errors())
        self.assertEqual(self.read(WIFI + 0xc3c) & 0x80, 0x80)

    def test_short_management_frame_is_dropped(self):
        self.post(b'\xb0' + bytes(23))  # authentication without fixed fields
        self.assertIn('Wi-Fi malformed frame', self.errors())

    def test_action_without_complete_fcs_is_dropped(self):
        self.post(b'\xd0' + bytes(23 + 3))
        self.assertIn('Wi-Fi malformed frame', self.errors())

    def test_truncated_ssid_is_dropped(self):
        self.post(b'\x80' + bytes(23 + 12) + b'\x00\x20x')
        self.assertIn('Wi-Fi malformed frame', self.errors())

    def test_short_dhcp_offer_is_dropped(self):
        self.post(b'\x10' + bytes(23 + 6 + 4))  # association response
        self.post(b'\x08' + bytes(23 + 8 + 4))
        self.assertIn('Wi-Fi short DHCP frame', self.errors())

    def test_oversized_ssid_is_dropped(self):
        packet = b'\x80' + bytes(23 + 12) + bytes([0, 255]) + b'x' * 255
        self.post(packet)
        self.assertIn('Wi-Fi malformed frame', self.errors())

    def test_action_at_frame_capacity_does_not_overrun_ethernet_buffer(self):
        self.post(b'\xd0\x00\x00\x00' + b'\xff' * 6 + bytes(2330))
        self.assertIn('Wi-Fi Ethernet payload too long', self.errors())

    def test_rx_descriptor_capacity_is_respected(self):
        rx_desc, rx_buffer = DESC + 0x100, BUFFER + 0x2000
        self.write(rx_desc, (1 << 31) | 16)
        self.write(rx_desc + 4, rx_buffer)
        self.write(rx_desc + 8, 0)
        sentinel = bytes([0xa5]) * 512
        self.command(f'write {rx_buffer:#x} 512 0x{sentinel.hex()}')
        self.link_rx(rx_desc)
        # A guest SoftAP beacon elicits a probe request from the fake station.
        self.post(b'\x80' + bytes(23 + 12) + b'\x00\x04test' + bytes(4))
        self.command('clock_step 10000000')
        actual = bytes.fromhex(self.command(f'read {rx_buffer:#x} 512')[0][2:])
        self.assertEqual(actual, sentinel)
        self.assertEqual(self.read(rx_desc), (1 << 31) | 16)
        self.assertIn('Wi-Fi RX buffer too small', self.errors())

    def test_valid_beacon_gets_a_bounded_probe_reply(self):
        rx_desc, rx_buffer = DESC + 0x100, BUFFER + 0x2000
        self.write(rx_desc, (1 << 31) | 512)
        self.write(rx_desc + 4, rx_buffer)
        self.write(rx_desc + 8, 0)
        self.write(rx_buffer + 512, 0xa5a5a5a5)
        self.link_rx(rx_desc)
        self.post(b'\x80' + bytes(23 + 12) + b'\x00\x20' + b'x' * 32 + bytes(4))
        self.command('clock_step 10000000')
        length = (self.read(rx_desc) >> 12) & 0xfff
        self.assertGreater(length, 32)
        self.assertLessEqual(length, 512)
        self.assertEqual(self.read(rx_buffer + 512), 0xa5a5a5a5)
        self.assertEqual(self.read(WIFI + 0xc3c) & 0x1004000, 0x1004000)
        self.assertNotIn('Wi-Fi malformed', self.errors())


class WifiActionFrames(WifiHarness):
    qemu = boot.QEMU

    def setUp(self):
        binary = patch.object(boot, 'QEMU', self.qemu)
        binary.start()
        self.addCleanup(binary.stop)
        with socket.socket() as listener:
            listener.settimeout(5)
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            self.extra_qemu_args = [
                '-netdev', f'stream,id=wifi,server=off,addr.type=inet,'
                           f'addr.host=127.0.0.1,addr.port={port}',
                '-net', 'nic,netdev=wifi,model=esp32_wifi',
                '-d', 'guest_errors',
            ]
            super().setUp()
            self.net, _ = listener.accept()
        self.net.settimeout(5)
        self.addCleanup(self.net.close)

    def recv_exact(self, size):
        data = b''
        while len(data) < size:
            chunk = self.net.recv(size - len(data))
            self.assertTrue(chunk, 'network connection closed')
            data += chunk
        return data

    def test_rx_frame_is_dropped_while_rx_is_disabled(self):
        rx_desc, rx_buffer = DESC + 0x100, BUFFER + 0x2000
        self.write(rx_desc, (1 << 31) | 512)
        self.write(rx_desc + 4, rx_buffer)
        self.write(rx_desc + 8, 0)
        sentinel = bytes([0xa5]) * 512
        self.command(f'write {rx_buffer:#x} 512 0x{sentinel.hex()}')
        self.write(WIFI + 0x88, rx_desc)
        self.post(b'\x80' + bytes(23 + 12) + b'\x00\x20' + b'x' * 32 + bytes(4))
        self.command('clock_step 10000000')
        self.assertEqual(self.read(rx_desc), (1 << 31) | 512)
        self.assertEqual(self.read(WIFI + 0xc3c) & 0x1004000, 0)
        self.assertEqual(bytes.fromhex(
            self.command(f'read {rx_buffer:#x} 512')[0][2:]), sentinel)

    def test_rx_descriptor_without_owner_is_left_alone(self):
        rx_desc, rx_buffer = DESC + 0x100, BUFFER + 0x2000
        self.write(rx_desc, 512)
        self.write(rx_desc + 4, rx_buffer)
        self.write(rx_desc + 8, 0)
        sentinel = bytes([0xa5]) * 512
        self.command(f'write {rx_buffer:#x} 512 0x{sentinel.hex()}')
        self.link_rx(rx_desc)
        self.post(b'\x80' + bytes(23 + 12) + b'\x00\x20' + b'x' * 32 + bytes(4))
        self.command('clock_step 10000000')
        self.assertEqual(self.read(rx_desc), 512)
        self.assertEqual(self.read(WIFI + 0x8c), rx_desc)
        self.assertEqual(self.read(WIFI + 0xc3c) & 0x1004000, 0)
        self.assertEqual(bytes.fromhex(
            self.command(f'read {rx_buffer:#x} 512')[0][2:]), sentinel)
        self.assertIn('not owned by the MAC', self.errors())

    def test_rx_delivery_returns_descriptor_to_driver_without_wrapping(self):
        rx_desc, rx_buffer = DESC + 0x100, BUFFER + 0x2000
        self.write(rx_desc, (1 << 31) | 512)
        self.write(rx_desc + 4, rx_buffer)
        self.write(rx_desc + 8, 0)
        self.link_rx(rx_desc)
        self.post(b'\x80' + bytes(23 + 12) + b'\x00\x20' + b'x' * 32 + bytes(4))
        self.command('clock_step 10000000')
        word = self.read(rx_desc)
        self.assertGreater((word >> 12) & 0xfff, 32)
        self.assertEqual(word & (1 << 31), 0)
        self.assertEqual(word & (1 << 30), 1 << 30)
        self.assertEqual(self.read(WIFI + 0x90), rx_desc)
        self.assertEqual(self.read(WIFI + 0x8c), 0)

    def test_receive_resumes_after_a_burst_fills_the_wifi_queue(self):
        # More than the 20-frame Wi-Fi queue can hold. Virtual time stays
        # stopped while the stream backend reads the burst and applies
        # backpressure. Each frame gets a separate DMA descriptor.
        count = 32
        descriptors, buffers = DESC + 0x100, BUFFER + 0x2000
        for index in range(count):
            desc = descriptors + index * 12
            self.write(desc, (1 << 31) | 256)
            self.write(desc + 4, buffers + index * 256)
            self.write(desc + 8, desc + 12 if index + 1 < count else 0)
        self.link_rx(descriptors)
        header = b'\xff' * 6 + bytes.fromhex('123456789abc') + b'\xa0\x0d'
        packets = [header + bytes([index]) * 32 + bytes(4)
                   for index in range(count)]
        self.net.sendall(b''.join(struct.pack('!I', len(p)) + p for p in packets))
        time.sleep(0.05)  # Let host I/O run without draining the virtual timer.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self.command('clock_step 1000000')
            if (self.read(descriptors + (count - 1) * 12) >> 12) & 0xfff:
                break
            time.sleep(0.005)
        lengths = [(self.read(descriptors + i * 12) >> 12) & 0xfff
                   for i in range(count)]
        self.assertEqual(lengths, [48 + 24 + 32 + 4] * count,
                         'stream receive stalled after Wi-Fi backpressure')
        for index, length in enumerate(lengths):
            data = bytes.fromhex(self.command(
                f'read {buffers + index * 256:#x} {length}')[0][2:])
            self.assertEqual(data[48 + 24:-4], bytes([index]) * 32)
        # A later packet must also arrive after the burst has fully drained.
        self.assertEqual(self.inject(header + b'after-burst' + bytes(4))[72:-4],
                         b'after-burst')

    def test_rx_stops_at_end_of_list_until_driver_relinks(self):
        desc, buf = DESC + 0x100, BUFFER + 0x2000
        self.write(desc, (1 << 31) | 256)
        self.write(desc + 4, buf)
        self.write(desc + 8, 0)
        self.link_rx(desc)
        header = b'\xff' * 6 + bytes.fromhex('123456789abc') + b'\xa0\x0d'
        packets = [header + bytes([index]) * 32 + bytes(4) for index in range(2)]
        self.net.sendall(b''.join(struct.pack('!I', len(p)) + p for p in packets))
        time.sleep(0.05)
        for _ in range(20):
            self.command('clock_step 1000000')
            time.sleep(0.005)
        self.assertEqual((self.read(desc) >> 12) & 0xfff, 108)
        self.assertIn('no descriptor left in the list', self.errors())
        self.assertEqual(self.read(WIFI + 0x8c), 0)
        self.assertEqual(self.read(WIFI + 0x90), desc)
        next_desc, next_buf = desc + 0x100, buf + 0x400
        self.write(next_desc, (1 << 31) | 256)
        self.write(next_desc + 4, next_buf)
        self.write(next_desc + 8, 0)
        self.write(WIFI + 0x88, next_desc)
        self.net.sendall(struct.pack('!I', len(packets[1])) + packets[1])
        time.sleep(0.05)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self.command('clock_step 1000000')
            if (self.read(next_desc) >> 12) & 0xfff:
                break
            time.sleep(0.005)
        else:
            self.fail('frame not delivered after the relink')
        data = bytes.fromhex(self.command(f'read {next_buf:#x} 256')[0][2:])
        self.assertEqual(data[72:104], bytes([1]) * 32)

    def test_rx_resumes_on_reload_request_once_tail_is_linked(self):
        desc, buf = DESC + 0x100, BUFFER + 0x2000
        self.write(desc, (1 << 31) | 256)
        self.write(desc + 4, buf)
        self.write(desc + 8, 0)
        self.link_rx(desc)
        header = b'\xff' * 6 + bytes.fromhex('123456789abc') + b'\xa0\x0d'
        packets = [header + bytes([index]) * 32 + bytes(4) for index in range(2)]
        self.net.sendall(struct.pack('!I', len(packets[0])) + packets[0])
        time.sleep(0.05)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self.command('clock_step 1000000')
            if (self.read(desc) >> 12) & 0xfff:
                break
            time.sleep(0.005)
        else:
            self.fail('first frame not delivered')
        self.assertEqual(self.read(WIFI + 0x8c), 0)
        self.write(WIFI + 0x84, (1 << 31) | 1)
        self.assertEqual(self.read(WIFI + 0x8c), 0)
        next_desc, next_buf = desc + 0x100, buf + 0x400
        self.write(next_desc, (1 << 31) | 256)
        self.write(next_desc + 4, next_buf)
        self.write(next_desc + 8, 0)
        self.write(desc + 8, next_desc)
        self.write(WIFI + 0x84, (1 << 31) | 1)
        self.assertEqual(self.read(WIFI + 0x8c), next_desc)
        self.net.sendall(struct.pack('!I', len(packets[1])) + packets[1])
        time.sleep(0.05)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self.command('clock_step 1000000')
            if (self.read(next_desc) >> 12) & 0xfff:
                break
            time.sleep(0.005)
        else:
            self.fail('frame not delivered after the reload request')
        data = bytes.fromhex(self.command(f'read {next_buf:#x} 256')[0][2:])
        self.assertEqual(data[72:104], bytes([1]) * 32)

    def test_station_data_preserves_ethernet_addresses(self):
        ap = bytes.fromhex('100100c40a56')
        station = bytes.fromhex('02446688aacc')
        self.write(0x6000e150, 12 << 20)  # simulated AP's channel 1
        self.post(b'\xb0\x00\x00\x00' + ap + station + ap + bytes(2) +
                  b'\x00\x00\x01\x00\x00\x00' + bytes(4))
        self.post(bytes(4) + ap + station + ap + bytes(2 + 4 + 4))
        for destination, ethertype in [
            (b'\xff' * 6, b'\x08\x00'),  # DHCP broadcast
            (bytes.fromhex('123456789abc'), b'\x08\x00'),
            (bytes.fromhex('123456789abc'), b'\x08\x06'),  # ARP reply
        ]:
            with self.subTest(destination=destination, ethertype=ethertype):
                payload = bytes(range(48))
                # ToDS: receiver/BSSID, transmitting station, final destination.
                frame = (b'\x08\x01\x00\x00' + ap + station + destination +
                         bytes(2) + b'\xaa\xaa\x03\x00\x00\x00' +
                         ethertype + payload + bytes(4))
                self.post(frame)
                size = struct.unpack('!I', self.recv_exact(4))[0]
                self.assertEqual(self.recv_exact(size),
                                 destination + station + ethertype + payload)

    def test_incoming_station_data_preserves_ethernet_addresses(self):
        ap = bytes.fromhex('100100c40a56')
        station = bytes.fromhex('525400123456')
        source = bytes.fromhex('123456789abc')
        self.write(0x6000e150, 12 << 20)
        self.post(b'\xb0\x00\x00\x00' + ap + station + ap + bytes(2) +
                  b'\x00\x00\x01\x00\x00\x00' + bytes(4))
        self.post(bytes(4) + ap + station + ap + bytes(2 + 4 + 4))
        # Consume the authentication and association responses first.
        self.inject(None)
        self.inject(None)
        # Slot 0 matches the AP; slot 1 matches only the remote Ethernet sender.
        for offset, address in [(0x40, ap), (0x48, source)]:
            self.command(f'write {WIFI + offset:#x} 6 0x{address.hex()}')
        for destination, ethertype in [
            (bytes.fromhex('525400123456'), b'\x08\x00'),
            (bytes.fromhex('525400123456'), b'\x08\x06'),  # unicast ARP
            (b'\xff' * 6, b'\x08\x06'),
            (bytes.fromhex('01005e0000fb'), b'\x08\x00'),
        ]:
            with self.subTest(destination=destination, ethertype=ethertype):
                payload = bytes(range(48))
                received = self.inject(destination + source + ethertype + payload)
                frame = received[48:]
                self.assertEqual(frame[:2], b'\x08\x02')
                self.assertEqual(frame[10:16], ap)
                self.assertEqual(frame[4:10], destination)
                self.assertEqual(frame[16:22], source)
                self.assertEqual(frame[24:-4],
                                 b'\xaa\xaa\x03\x00\x00\x00' + ethertype + payload)
                self.assertEqual(received[3] & 0xc0, 0x40)

    def test_network_data_waits_for_rx_descriptor_relink(self):
        # The guest can temporarily exhaust its DMA ring while receiving
        # a burst. Network data must survive until the driver rearms RX.
        desc, buf = DESC + 0x100, BUFFER + 0x2000
        self.write(desc, (1 << 31) | 2048)
        self.write(desc + 4, buf)
        self.write(desc + 8, 0)
        self.link_rx(desc)
        header = bytes.fromhex('52540012345652550a0002020800')
        packets = [header + bytes([i]) * 64 for i in range(2)]
        self.net.sendall(b''.join(struct.pack('!I', len(p)) + p for p in packets))
        time.sleep(0.05)
        for _ in range(5):
            self.command('clock_step 10000000')
        self.assertNotEqual((self.read(desc) >> 12) & 0xfff, 0)
        next_desc, next_buf = desc + 0x100, buf + 0x1000
        self.write(next_desc, (1 << 31) | 2048)
        self.write(next_desc + 4, next_buf)
        self.write(next_desc + 8, 0)
        self.write(WIFI + 0x88, next_desc)
        self.write(WIFI + 0x84, 1 << 31)
        for _ in range(10):
            self.command('clock_step 10000000')
            length = (self.read(next_desc) >> 12) & 0xfff
            if length:
                data = bytes.fromhex(self.command(f'read {next_buf:#x} {length}')[0][2:])
                self.assertEqual(data[48 + 24 + 8:-4], bytes([1]) * 64)
                return
            time.sleep(0.005)
        self.fail('network data was lost while the RX descriptor was unavailable')

    def inject(self, packet, *, error=None):
        desc, buf = DESC + 0x100, BUFFER + 0x2000
        self.write(desc, (1 << 31) | 2048)
        self.write(desc + 4, buf)
        self.write(desc + 8, 0)
        sentinel = bytes([0xa5]) * 2048
        self.command(f'write {buf:#x} 2048 0x{sentinel.hex()}')
        self.link_rx(desc)
        if packet is not None:
            self.net.sendall(struct.pack('!I', len(packet)) + packet)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self.command('clock_step 1000000')
            length = (self.read(desc) >> 12) & 0xfff
            if length or (error and error in self.errors()):
                break
            time.sleep(0.005)
        else:
            self.fail('network frame was not processed')
        data = bytes.fromhex(self.command(f'read {buf:#x} 2048')[0][2:])
        self.assertEqual(data[length:], sentinel[length:])
        if error:
            self.assertEqual(self.read(desc), (1 << 31) | 2048)
            self.assertIn(error, self.errors())
        return data[:length]

    def test_action_roundtrip_has_one_fcs(self):
        for size in (1, 32, 1500):
            for flags in (0, 0x40):
                with self.subTest(size=size, flags=flags):
                    payload = bytes(i % 251 for i in range(size))
                    fcs = b'\x12\x34\x56\x78'
                    frame = (bytes([0xd0, flags, 0, 0]) + b'\xff' * 6 +
                             bytes(14) + payload + fcs)
                    self.post(frame)
                    size_on_wire = struct.unpack('!I', self.recv_exact(4))[0]
                    ethernet = self.recv_exact(size_on_wire)
                    self.assertEqual(ethernet[14:], payload + fcs)
                    # Receive the broadcast as if sent by another station.
                    ethernet = (ethernet[:6] + b'\x12\x34\x56\x78\x9a\xbc' +
                                ethernet[12:])
                    received = self.inject(ethernet)
                    self.assertEqual(len(received), 48 + len(frame))
                    self.assertEqual(received[48:50], bytes([0xd0, flags]))
                    # RX metadata precedes the WLAN header; insertion replaces FCS.
                    self.assertEqual(received[48 + 24:], payload + bytes(4))

    def test_encapsulated_action_without_fcs_is_dropped(self):
        header = b'\xff' * 6 + b'\x12\x34\x56\x78\x9a\xbc' + b'\xa0\x0d'
        self.inject(header + bytes(3), error='Wi-Fi short encapsulated action frame')


class WifiActionFramesC3(WifiActionFrames):
    machine = 'x3'
    qemu = Path(os.environ.get('QEMU_RISCV32',
                              boot.ROOT / 'build/qemu-system-riscv32'))
    # StockBootHarness carries an Xtensa-only class skip. Override it using
    # the actual C3 binary so this inherited fixture runs in the RISC-V job.
    __unittest_skip__ = not qemu.exists()
    __unittest_skip_why__ = 'build qemu-system-riscv32 first'


if __name__ == '__main__':
    unittest.main()
