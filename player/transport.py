"""Direct HTTP control and one-frame-at-a-time UDP transport for a trusted LAN."""

import ipaddress
import json
import socket
import struct
import time
import urllib.request

PORT = 56464
PRIVATE = tuple(
    map(ipaddress.ip_network, ('192.168.0.0/16', '10.0.0.0/8', '172.16.0.0/12'))
)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def resolve(addr):
    if addr == 'tj56654-clock.local':
        addr = socket.gethostbyname(addr)
    ip = ipaddress.IPv4Address(addr)
    if not any(ip in net for net in PRIVATE):
        raise ValueError('请填写时钟的局域网 IPv4 地址')
    return str(ip)


class Clock:
    def __init__(self):
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), NoRedirect()
        )
        self.sock = None
        self.addr = ''
        self.session = self.seq = self.protocol = 0
        self.camera = False

    def request(self, path, data=None):
        with self.opener.open('http://' + self.addr + path, data, timeout=3) as r:
            return r.read(8192)

    def connect(self, addr):
        self.stop()
        if self.sock:
            self.sock.close()
            self.sock = None
        self.addr = resolve(addr)
        info = json.loads(self.request('/api/status'))
        if 'playing' not in info['display'] or 'firmware_version' not in info['system']:
            raise ValueError('该固件不支持投送')
        found = json.loads(self.request('/api/i2c-scan'))['i2c_scan']['oled_test']
        self.protocol = int(info['display'].get('player_protocol', 1))
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.connect((self.addr, PORT))
        return dict(
            ip=self.addr, screen='FOUND' in found.values(), protocol=self.protocol
        )

    def send(self, data):
        if not self.sock:
            raise ValueError('请先连接时钟')
        if len(data) not in (0, 1024):
            raise ValueError('帧大小错误')
        if not self.session or self.seq >= 0x7FFFFFFF:
            self.session = int(self.request('/api/player', b'mode=mono1'))
            self.seq = 0
        self.seq += 1
        flags = 0x80000000 if data and self.camera and self.protocol >= 2 else 0
        head = struct.pack('<II', self.session, self.seq | flags)
        t = time.monotonic()
        self.sock.send(head + data)
        while True:
            remain = t + 0.48 - time.monotonic()
            if remain <= 0:
                raise TimeoutError()
            self.sock.settimeout(remain)
            if self.sock.recv(64) == head:
                return dict(ms=round(1000 * (time.monotonic() - t)), seq=self.seq)

    def stop(self):
        if self.session:
            try:
                self.send(b'')
            except (OSError, ValueError):
                pass
            finally:
                self.session = 0
