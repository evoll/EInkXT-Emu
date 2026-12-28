"""Discover the public XTOS X4 Classic OTA fixture for the upgrade smoke test.

This queries the official API, without a device identifier, and reports only
validated public package metadata. It neither downloads nor publishes firmware.
"""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

MODEL = 'ESP32S3_X4_CLA_SSD1677'
CDNS = {'fw.cdn-xteink.com', 'overseas-cdn-file.xteink.com',
        'overseas-static-file.oss-ap-southeast-1.aliyuncs.com'}
MAX_BODY = 128 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def parse_manifest(payload):
    if not isinstance(payload, dict) or payload.get('code') != 0:
        raise ValueError('Unexpected official update response')
    data = payload.get('data')
    if data is None and str(payload.get('message', '')).lower().rstrip('.') == 'no update available':
        return {'result': 'no update available'}
    if not isinstance(data, dict):
        raise ValueError('Missing firmware manifest')
    version, url = data.get('version'), data.get('download_url')
    if not isinstance(version, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,47}', version):
        raise ValueError('Invalid firmware version')
    if not isinstance(url, str) or len(url) > 4096:
        raise ValueError('Invalid download URL')
    u = urlsplit(url)
    if (u.scheme != 'https' or u.hostname not in CDNS or u.port not in (443, None)
            or u.username or u.password or u.fragment or u.query
            or not re.fullmatch(r'/firmware/encrypted/' + MODEL + r'/[A-Za-z0-9-]+/ota_type_0/[A-Za-z0-9._-]+\.xota', u.path)):
        raise ValueError('Unexpected public OTA source')
    size, plain = data.get('size'), data.get('plain_size')
    sha = data.get('plain_sha256')
    if (type(size) is not int or type(plain) is not int or not 256 <= plain <= 0x7e0000
            or size != plain + 202 or data.get('ota_type') != 0
            or data.get('ota_format') != 'encrypted_v1'
            or not isinstance(sha, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', sha)):
        raise ValueError('Invalid OTA size, format, or digest')
    return {'result': 'candidate', 'version': version, 'url': url, 'bytes': size,
            'plain_sha256': sha.lower(), 'expected_baseline': version.lower() in ('v7.2.5', '7.2.5')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    query = urlencode(dict(device_type=MODEL, current_version='V0.0.0',
                           device_id='', ota_type=0, lng='en'))
    req = Request('https://api-prod.xteink.cc/api/v1/check-update?' + query,
                  headers={'Accept': 'application/json'})
    with build_opener(NoRedirect()).open(req, timeout=20) as response:
        body = response.read(MAX_BODY + 1)
    if len(body) > MAX_BODY:
        raise ValueError('API response exceeds size limit')
    result = parse_manifest(json.loads(body))
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
