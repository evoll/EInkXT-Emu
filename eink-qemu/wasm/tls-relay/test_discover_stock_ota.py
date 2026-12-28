import unittest
from discover_stock_ota import parse_manifest, MODEL


class StockOtaDiscovery(unittest.TestCase):
    def manifest(self):
        return {'code': 0, 'data': {'version': 'V7.2.5',
                'download_url': f'https://fw.cdn-xteink.com/firmware/encrypted/{MODEL}/test-id/ota_type_0/test.xota',
                'size': 1000202, 'plain_size': 1000000, 'ota_type': 0,
                'ota_format': 'encrypted_v1', 'plain_sha256': 'a' * 64}}

    def test_valid(self):
        self.assertTrue(parse_manifest(self.manifest())['expected_baseline'])
        self.assertEqual(parse_manifest({'code': 0, 'data': None, 'message': 'No update available.'}), {'result': 'no update available'})

    def test_reject_external_and_invalid_manifest(self):
        for field, value in [('download_url', 'https://fw.cdn-xteink.com.evil.test/test.xota'), ('size', 1), ('ota_type', 1), ('plain_sha256', 'wrong')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                payload = self.manifest()
                payload['data'][field] = value
                parse_manifest(payload)


if __name__ == '__main__':
    unittest.main()
