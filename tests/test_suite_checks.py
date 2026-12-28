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

"""
Check that test suites report the problems they look for, using stubs in place of a device.
Run from the repository root with: python3 -m unittest discover tests
"""

import json
import unittest
from types import SimpleNamespace
from unittest import mock

import requests

from nmostesting.GenericTest import NMOSTestException
from nmostesting.MS05Utils import NcBlock, NcBlockProperties
from nmostesting.TestResult import Test, TestStates
from nmostesting.suites import IS0501Test as is0501
from nmostesting.suites import IS0801Test as is0801
from nmostesting.suites import IS1101Test as is1101
from nmostesting.suites.IS0702Test import IS0702Test
from nmostesting.suites.IS1401Test import IS1401Test
from nmostesting.suites.is08.activation import Activation
from nmostesting.suites.is08.testConfig import globalConfig


def http_response(status_code, body, content_type="application/json"):
    response = requests.Response()
    response.status_code = status_code
    response._content = body if isinstance(body, bytes) else json.dumps(body).encode()
    response.headers["Content-Type"] = content_type
    response.headers["Access-Control-Allow-Origin"] = "*"
    return True, response


class IS0501StagedTest(unittest.TestCase):
    def setUp(self):
        self.suite = object.__new__(is0501.IS0501Test)
        self.suite.senders = self.suite.receivers = ["a"]
        self.suite.transport_types = {"a": "urn:x-nmos:transport:rtp"}
        self.suite.apis = {is0501.CONN_API_KEY: {"spec_path": "unused"}}
        self.suite.is05_utils = mock.Mock()

    def check_constraints(self, params, constraints):
        self.suite.is05_utils.checkCleanRequestJSON.side_effect = [
            (True, {"transport_params": params}), (True, constraints)]
        with mock.patch.object(is0501, "load_resolved_schema", return_value={"type": "object"}):
            return self.suite.check_staged_complies_with_constraints("sender", ["a"])

    def test_staged_parameters_within_constraints(self):
        constraints = [{"destination_port": {"minimum": 5000}, "source_ip": {"enum": ["192.0.2.1"]}, "rtp_enabled": {}}]
        for params in ({"destination_port": 5004, "source_ip": "192.0.2.1", "rtp_enabled": True},
                       {"destination_port": "auto", "source_ip": "auto"},
                       {"source_ip": None},
                       {"ext_unconstrained": 1}):
            with self.subTest(params=params):
                self.assertEqual(self.check_constraints([params], constraints), (True, ""))

    def test_staged_parameters_outside_constraints(self):
        port = {"destination_port": {"minimum": 5000}}
        for params, constraints, leg in (([{"destination_port": 4000}], [port], 0),
                                         ([{"source_ip": "192.0.2.2"}], [{"source_ip": {"enum": ["192.0.2.1"]}}], 0),
                                         ([{"destination_port": 4000}, {"destination_port": 4000}], [{}, port], 1)):
            with self.subTest(params=params):
                valid, message = self.check_constraints(params, constraints)
                self.assertFalse(valid)
                self.assertIn("does not comply with constraints in leg {}".format(leg), message)

    def test_change_is_read_back(self):
        """The PATCH response echoes the new value, and the resource either does or does not keep it"""
        for method, attribute in (("test_21", "sender_id"), ("test_22", "receiver_id")):
            for kept, expected in ((True, TestStates.PASS), (False, TestStates.FAIL)):
                staged = {}

                def request(method, url, data=None):
                    if method == "PATCH":
                        staged.update(data)
                        return True, dict(data)
                    return True, dict(staged) if kept else {attribute: "old"}

                self.suite.is05_utils.checkCleanRequestJSON.side_effect = request
                with self.subTest(test=method, kept=kept):
                    self.assertEqual(getattr(self.suite, method)(Test("Test", method)).state, expected)


class IS0702WebSocketTest(unittest.TestCase):
    def run_messages(self, sources_by_connection):
        """Send one state message for each of the given sources on each connection"""
        suite = object.__new__(IS0702Test)
        suite.is04_utils = mock.Mock(**{"get_TAI_time.return_value": "0:0"})
        suite.is04_flows = {"flow-" + s: {"source_id": s} for s in ("a", "b")}
        suite.is07_sources = {s: {"type": {"type": "boolean"}} for s in ("a", "b")}
        suite.base_event_types = ["boolean"]
        connection_sources = {"ws://" + s: [{"id": s, "event_type": "boolean"}] for s in ("a", "b")}
        websockets = {}
        for uri, sources in sources_by_connection.items():
            messages = [json.dumps({"message_type": "health"})] + [json.dumps({
                "message_type": "state", "identity": {"source_id": s, "flow_id": "flow-" + s},
                "event_type": "boolean", "payload": {"value": True}, "timing": {"creation_timestamp": "0:0"}
            }) for s in sources]
            websockets[uri] = mock.Mock(**{"get_messages.return_value": messages})
        suite.websocket_state_messages_test_run(Test("Test", "test_05"), websockets, connection_sources, 0, 1)

    def test_each_connection_carries_its_own_source(self):
        self.run_messages({"ws://a": ["a"], "ws://b": ["b"]})

    def test_missing_state_is_reported(self):
        with self.assertRaises(NMOSTestException) as raised:
            self.run_messages({"ws://a": ["a"], "ws://b": []})
        self.assertIn("source b did not have a matching state", raised.exception.args[0].detail)


class IS08ResponseTest(unittest.TestCase):
    ERROR = {"code": 423, "error": "locked", "debug": None}

    def setUp(self):
        self.suite = object.__new__(is0801.IS0801Test)
        activation_schema = {"type": "object", "maxProperties": 1, "additionalProperties": {"required": ["activation"]}}
        error_schema = {"type": "object", "required": ["code", "error", "debug"]}
        self.suite.get_schema = lambda api, method, path, code: activation_schema if code == 200 else error_schema
        for name, value in (("test", Test("Test", "test")), ("testSuite", self.suite),
                            ("apiUrl", "http://node.example/"), ("apiKey", "channelmapping")):
            patcher = mock.patch.object(globalConfig, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def activate(self, *responses):
        patcher = mock.patch("nmostesting.suites.is08.calls.do_request", side_effect=responses)
        patcher.start()
        self.addCleanup(patcher.stop)
        return Activation()

    def test_valid_activation(self):
        self.assertEqual(self.activate(http_response(200, {"id": {"activation": {}}})).fireActivation(), "id")

    def test_invalid_activation_is_reported(self):
        with self.assertRaises(NMOSTestException) as raised:
            self.activate(http_response(200, {"id": {}})).fireActivation()
        self.assertEqual(raised.exception.args[0].state, TestStates.FAIL)
        self.assertIn("schema", raised.exception.args[0].detail)

    def test_lock_after_activation_expects_an_error_body(self):
        activation = self.activate(http_response(200, {"id": {"activation": {}}}), http_response(423, self.ERROR))
        activation.fireActivation()
        activation.checkLock()

    def test_lock_is_released_when_the_error_body_is_invalid(self):
        activation = self.activate(http_response(202, {"id": {"activation": {}}}), http_response(423, {}),
                                   http_response(204, b""), http_response(404, self.ERROR))
        with mock.patch.object(is0801, "getOutputList", return_value=["output"]), \
                mock.patch.object(is0801, "Active"), mock.patch.object(is0801, "Activation", return_value=activation), \
                mock.patch.object(activation, "addActions"), \
                mock.patch.object(activation, "delete", wraps=activation.delete) as delete, \
                self.assertRaises(NMOSTestException) as raised:
            self.suite.test_06(Test("Test", "test_06"))
        self.assertIn("schema", raised.exception.args[0].detail)
        delete.assert_called_once()

    def test_accepted_forbidden_route_with_invalid_body_does_not_pass(self):
        """test_15 passes when the route is refused, and must not take any other failure for a refusal"""
        route = SimpleNamespace(id="i", getBlockSize=lambda: 2, getRoutableOutputs=lambda: [SimpleNamespace(id="o")])
        with mock.patch.object(is0801, "getInputList", return_value=[route]), \
                mock.patch.object(is0801, "Action", lambda *args: SimpleNamespace(
                    outputID=args[1], channelJSON=lambda: {})):
            self.activate(http_response(400, self.ERROR))
            self.assertEqual(self.suite.test_15(Test("Test", "test_15")).state, TestStates.PASS)
            for response in (http_response(200, {"id": {}}), http_response(200, {}), (False, "Connection timeout")):
                with self.subTest(response=response), self.assertRaises(NMOSTestException) as raised:
                    self.activate(response)
                    self.suite.test_15(Test("Test", "test_15"))
                self.assertEqual(raised.exception.args[0].state, TestStates.FAIL)


class IS1101Test(unittest.TestCase):
    FLOW = {"media_type": "video/raw", "grain_rate": {"numerator": 60, "denominator": 1}, "frame_width": 1920,
            "frame_height": 1080, "interlace_mode": "progressive", "source_id": "source",
            "components": [{"name": n, "width": 1920, "height": 1080, "bit_depth": 10} for n in "RGB"]}

    def setUp(self):
        self.suite = object.__new__(is1101.IS1101Test)
        self.suite.compat_url = "http://node.example/compat/"
        self.suite.node_url = "http://node.example/node/"
        self.suite.version = {}
        self.suite.constraints = {}
        self.suite.another_grain_rate_constraints = {}
        self.suite.another_sample_rate_constraints = {}
        self.suite.flow_format_video = self.suite.flow_format_audio = self.suite.input_senders = ["sender"]
        self.suite.edid_connected_inputs = self.suite.base_edid_inputs = ["input"]
        self.suite.flow_grain_rate = {"sender": {"numerator": 60, "denominator": 1}}
        self.suite.flow_sample_rate = {"sender": {"numerator": 48000}}
        self.suite.valid_edid = b"edid"
        self.suite.is11_utils = mock.Mock(**{"get_flows.side_effect": lambda *args: dict(self.FLOW)})
        self.requests = []
        self.input_version = 0
        patcher = mock.patch.object(is1101.time, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)

    def request(self, method, url, **kwargs):
        """A Node where the Input version always changes and the Sender version never does"""
        self.requests.append((method, url, kwargs))
        if "/edid/" in url:
            return http_response(200 if method == "GET" else 204, b"edid", "application/octet-stream")
        if url.endswith("/properties/"):
            self.input_version += 1
            return http_response(200, {"version": "1:{}".format(self.input_version)})
        if url.endswith("/inputs/"):
            return http_response(200, ["input"])
        if "/status" in url:
            return http_response(200, {"state": "unconstrained"})
        return http_response(200, {"version": "0:0", "flow_id": "flow"})

    def test_unchanged_sender_version_is_reported(self):
        self.suite.do_request = self.request
        for name in ("test_02_03_04", "test_02_03_05_01", "test_02_03_05_02"):
            with self.subTest(test=name):
                result = getattr(self.suite, name)(Test("Test", name))
                self.assertEqual((result.state, result.detail), (TestStates.FAIL, "Version should change"))

    def test_preference_is_tested_with_two_different_constraint_sets(self):
        self.suite.do_request = self.request
        self.suite.test_02_02_07_01(Test("Test", "test_02_02_07_01"))
        first, second = [r[2]["json"] for r in self.requests if r[0] == "PUT"][0]["constraint_sets"]
        rate = "urn:x-nmos:cap:format:grain_rate"
        self.assertEqual(first[rate], {"enum": [{"numerator": 60, "denominator": 1}]})
        self.assertEqual(second[rate], {"enum": [{"numerator": 30, "denominator": 1}]})
        self.assertIsInstance(second[rate]["enum"][0]["numerator"], int)
        self.assertEqual(second["urn:x-nmos:cap:meta:preference"], -100)

    def test_unsupported_alternative_rate_is_not_a_failure(self):
        """A Sender may answer 422 to valid Constraints that it is not capable of adhering to"""
        self.suite.get_another_sample_rate = lambda rate: {"numerator": 96000}
        audio = {"sample_rate": {"numerator": 48000}, "bit_depth": 24}
        no_alternative = {"grain_rate": {"numerator": 24000, "denominator": 1001}}
        for name, flow, on_422 in (("test_02_02_07_01", {}, TestStates.UNCLEAR),
                                   ("test_02_02_07_01", no_alternative, TestStates.FAIL),
                                   ("test_02_02_07_02", audio, TestStates.UNCLEAR)):
            for status, expected in ((422, on_422), (400, TestStates.FAIL)):
                self.suite.do_request = lambda method, url, **kwargs: http_response(status, {}) \
                    if method == "PUT" else self.request(method, url, **kwargs)
                with self.subTest(test=name, status=status), mock.patch.dict(self.FLOW, flow):
                    self.assertEqual(getattr(self.suite, name)(Test("Test", name)).state, expected)

    def test_grain_rate_without_alternative_is_left_out(self):
        self.suite.do_request = self.request
        with mock.patch.dict(self.FLOW, grain_rate={"numerator": 24000, "denominator": 1001}):
            self.suite.test_02_02_07_01(Test("Test", "test_02_02_07_01"))
        second = [r[2]["json"] for r in self.requests if r[0] == "PUT"][0]["constraint_sets"][1]
        self.assertNotIn("urn:x-nmos:cap:format:grain_rate", second)


class IS1401RebuildTest(unittest.TestCase):
    def test_members_that_are_not_a_list_are_reported(self):
        block = mock.Mock(spec=NcBlock, role_path=["root", "block"])
        members = SimpleNamespace(id=NcBlockProperties.MEMBERS.value, value="not a list")
        holder = SimpleNamespace(values=[
            SimpleNamespace(path=["root", "block"], isRebuildable=True, values=[members]),
            SimpleNamespace(path=["root", "block", "child"], isRebuildable=False, values=[])])
        suite = object.__new__(IS1401Test)
        suite.configuration_url = "http://node.example/"
        suite.is14_utils = mock.Mock()
        suite.is14_utils.query_device_model.return_value.find_object_by_path.return_value = block
        with mock.patch.object(suite, "_get_bulk_properties_holder", return_value=holder), \
                mock.patch.object(suite, "_restore_bulk_properties_holder") as restore, \
                mock.patch.object(suite, "reset_device_model"), \
                mock.patch("nmostesting.suites.IS1401Test.MS05_INVASIVE_TESTING", True):
            for name in ("test_24", "test_25"):
                with self.subTest(test=name):
                    result = getattr(suite, name)(Test("Test", name))
                    self.assertEqual(result.state, TestStates.FAIL)
                    self.assertIn("not a list", result.detail)
            self.assertEqual(restore.call_count, 2)


if __name__ == "__main__":
    unittest.main()
