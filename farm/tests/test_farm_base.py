"""farm_base: явный адрес, auto и определение локального IPv4."""

from __future__ import annotations

import unittest
from unittest import mock

from farm import config


class BaseUrlTest(unittest.TestCase):
    def test_explicit_url_is_kept(self):
        self.assertEqual(config._base_url("http://10.0.0.5/opkg"), "http://10.0.0.5/opkg")

    def test_explicit_url_gets_no_trailing_slash(self):
        self.assertEqual(config._base_url("http://10.0.0.5/opkg/"), "http://10.0.0.5/opkg")

    def test_auto_resolves(self):
        with mock.patch.object(config, "detect_base_url", return_value="http://192.168.1.10/opkg"):
            self.assertEqual(config._base_url("auto"), "http://192.168.1.10/opkg")

    def test_empty_resolves(self):
        with mock.patch.object(config, "detect_base_url", return_value="http://192.168.1.10/opkg"):
            self.assertEqual(config._base_url(""), "http://192.168.1.10/opkg")
            self.assertEqual(config._base_url(None), "http://192.168.1.10/opkg")

    def test_usable_ip(self):
        self.assertTrue(config._usable_ip("192.168.246.153"))
        self.assertTrue(config._usable_ip("10.1.2.3"))
        self.assertFalse(config._usable_ip("127.0.0.1"))
        self.assertFalse(config._usable_ip("0.0.0.0"))
        self.assertFalse(config._usable_ip("169.254.1.2"))
        self.assertFalse(config._usable_ip("172.17.0.1"))


class DetectTest(unittest.TestCase):
    def test_env_host_wins(self):
        with mock.patch.dict(config.os.environ, {"FARM_HOST": "10.20.30.40"}, clear=False):
            self.assertEqual(config.detect_base_url(), "http://10.20.30.40/opkg")

    def test_custom_port(self):
        env = {"FARM_HOST": "10.20.30.40", "FARM_BASE_PORT": "8080"}
        with mock.patch.dict(config.os.environ, env, clear=False):
            self.assertEqual(config.detect_base_url(), "http://10.20.30.40:8080/opkg")

    def test_port_80_is_omitted(self):
        env = {"FARM_HOST": "10.20.30.40", "FARM_BASE_PORT": "80"}
        with mock.patch.dict(config.os.environ, env, clear=False):
            self.assertEqual(config.detect_base_url(), "http://10.20.30.40/opkg")

    def test_skips_loopback_and_docker(self):
        def fake_addrinfo(*_args, **_kwargs):
            return [
                (None, None, None, None, ("127.0.1.1", 0)),
                (None, None, None, None, ("172.17.0.1", 0)),
                (None, None, None, None, ("192.168.246.153", 0)),
            ]

        env = {"FARM_HOST": ""}
        with mock.patch.dict(config.os.environ, env, clear=False), \
             mock.patch.object(config.socket, "socket", side_effect=OSError("нет маршрута")), \
             mock.patch.object(config.socket, "getaddrinfo", side_effect=fake_addrinfo):
            self.assertEqual(config.detect_host(), "192.168.246.153")


if __name__ == "__main__":
    unittest.main()
