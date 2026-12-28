# Copyright (C) 2026 Jaume Puig
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Run from the repository root with: python3 -m unittest discover tests"""

import unittest
from unittest import mock

import requests

from nmostesting.GenericTest import NMOSTestException
from nmostesting.IS04Utils import IS04ResourceCache
from nmostesting.TestResult import Test, TestStates
from nmostesting.suites.BCP0060101Test import BCP0060101Test
from nmostesting.suites.BCP00604Test import BCP00604Test
from nmostesting.suites.BCP0070301Test import BCP0070301Test
from nmostesting.suites.IS0502Test import IS0502Test
from nmostesting.suites.IS0802Test import IS0802Test
from nmostesting.suites.is08.testConfig import globalConfig

NODE_URL = "http://node.example/x-nmos/node/v1.3/"


def http_response(status_code, body):
    response = requests.Response()
    response.status_code = status_code
    response._content = body
    return True, response


class ResourceCacheTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("nmostesting.TestHelper.do_request")
        self.do_request = patcher.start()
        self.addCleanup(patcher.stop)
        self.cache = IS04ResourceCache(NODE_URL)

    def assert_not_cached(self, message):
        """The failure is reported, nothing is kept, and the next call sends a new request"""
        valid, result = self.cache.get_is04_resources("senders")
        self.assertFalse(valid)
        self.assertIn(message, result)
        self.assertEqual(self.cache.is04_resources["senders"], [])

        self.do_request.return_value = http_response(200, b'[{"id": "a"}]')
        self.assertEqual(self.cache.get_is04_resources("senders"), (True, ""))
        self.assertEqual(self.cache.is04_resources["senders"], [{"id": "a"}])

    def test_resources_are_requested_once(self):
        self.do_request.return_value = http_response(200, b'[{"id": "a"}, {"id": "b"}]')
        for _ in range(2):
            self.assertEqual(self.cache.get_is04_resources("devices"), (True, ""))
        self.assertEqual(self.cache.is04_resources["devices"], [{"id": "a"}, {"id": "b"}])
        self.do_request.assert_called_once_with("GET", NODE_URL + "devices")

    def test_empty_list_is_cached(self):
        self.do_request.return_value = http_response(200, b'[]')
        for _ in range(2):
            self.assertEqual(self.cache.get_is04_resources("flows"), (True, ""))
        self.do_request.assert_called_once()

    def test_refresh_replaces_resources(self):
        self.do_request.return_value = http_response(200, b'[{"id": "a"}]')
        self.cache.get_is04_resources("senders")
        self.do_request.return_value = http_response(200, b'[{"id": "b"}]')
        self.assertEqual(self.cache.refresh_is04_resources("senders"), (True, ""))
        self.assertEqual(self.cache.is04_resources["senders"], [{"id": "b"}])

    def test_failed_refresh_discards_old_resources(self):
        self.do_request.return_value = http_response(200, b'[{"id": "a"}]')
        self.cache.get_is04_resources("senders")
        self.do_request.return_value = http_response(500, b'[]')
        self.assertFalse(self.cache.refresh_is04_resources("senders")[0])
        self.assertEqual(self.cache.is04_resources["senders"], [])

    def test_connection_failure(self):
        self.do_request.return_value = (False, "Connection timeout")
        self.assert_not_cached("Connection timeout")

    def test_error_status(self):
        self.do_request.return_value = http_response(500, b'{"code": 500, "error": "x", "debug": null}')
        self.assert_not_cached("HTTP 500")

    def test_non_json_body(self):
        self.do_request.return_value = http_response(200, b'<html>')
        self.assert_not_cached("Non-JSON")

    def test_body_is_not_an_array(self):
        self.do_request.return_value = http_response(200, b'{"id": "a"}')
        self.assert_not_cached("not an array")


class SuitesTest(unittest.TestCase):
    def test_suites_set_up_the_cache(self):
        apis = {name: {"url": NODE_URL if name == "node" else "http://node.example/" + name, "version": None}
                for name in ("node", "connection", "channelmapping")}
        for suite in (IS0502Test, IS0802Test, BCP0060101Test, BCP0070301Test, BCP00604Test):
            with self.subTest(suite=suite.__name__), mock.patch("nmostesting.TestHelper.do_request") as do_request:
                do_request.return_value = http_response(200, b'[{"id": "a"}]')
                test_suite = suite(apis)
                self.assertEqual(test_suite.get_is04_resources("senders"), (True, ""))
                self.assertEqual(test_suite.is04_resources["senders"], [{"id": "a"}])
                do_request.assert_called_once_with("GET", NODE_URL + "senders")

    def test_is0802_fails_when_resources_are_unavailable(self):
        suite = object.__new__(IS0802Test)
        IS04ResourceCache.__init__(suite, NODE_URL)
        with mock.patch.object(globalConfig, "test", Test("Test", "test")), \
                mock.patch("nmostesting.TestHelper.do_request", return_value=(False, "Connection timeout")):
            for find in (suite.findSourceID, suite.findReceiverID):
                with self.subTest(find=find.__name__), self.assertRaises(NMOSTestException) as raised:
                    find("a")
                self.assertEqual(raised.exception.args[0].state, TestStates.FAIL)
                self.assertIn("Connection timeout", raised.exception.args[0].detail)

    def is0802_test_01(self, before, after):
        """Run IS-08-02 test_01 with the given Device versions, by id, before and after the activation"""
        devices = [[{"id": id, "version": version} for id, version in versions.items()] for versions in (before, after)]
        module = "nmostesting.suites.IS0802Test."
        suite = object.__new__(IS0802Test)
        with mock.patch.object(suite, "find_device_advertisement", side_effect=devices), \
                mock.patch.object(globalConfig, "test"), \
                mock.patch(module + "getOutputList", return_value=["output"]), \
                mock.patch(module + "Active"), mock.patch(module + "Activation"):
            return suite.test_01(Test("Test", "test")).state

    def test_is0802_compares_each_device_with_its_own_version(self):
        before = {"a": "1:0", "b": "2:0"}
        for after, expected in (({"a": "1:0", "b": "2:0"}, TestStates.FAIL),
                                ({"b": "2:0", "a": "1:0"}, TestStates.FAIL),
                                ({"a": "1:0", "b": "2:0", "c": "3:0"}, TestStates.FAIL),
                                ({"a": "1:0", "b": "2:1"}, TestStates.PASS)):
            with self.subTest(after=after):
                self.assertEqual(self.is0802_test_01(before, after), expected)

    def test_check_sampling(self):
        components = [{"name": "Y", "width": 1920, "height": 1080},
                      {"name": "Cb", "width": 960, "height": 1080},
                      {"name": "Cr", "width": 960, "height": 1080}]
        for suite in (IS0502Test, BCP0060101Test):
            for sampling, expected in (("YCbCr-4:2:2", True), ("YCbCr-4:2:0", False), ("YCbCr-4:1:0", False)):
                with self.subTest(suite=suite.__name__, sampling=sampling):
                    self.assertIs(suite.check_sampling(None, components, 1920, 1080, sampling), expected)


if __name__ == "__main__":
    unittest.main()
