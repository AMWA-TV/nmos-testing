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

    def run_locked(self, locked, deleted):
        """Run test_06 with the given responses to the second activation and to the deletion of the first"""
        activation = self.activate(http_response(202, {"id": {"activation": {}}}), locked, deleted,
                                   http_response(404, self.ERROR))
        with mock.patch.object(is0801, "getOutputList", return_value=["output"]), \
                mock.patch.object(is0801, "Active"), mock.patch.object(is0801, "Activation", return_value=activation), \
                mock.patch.object(activation, "addActions"), mock.patch.object(is0801.time, "sleep"), \
                mock.patch.object(activation, "delete", wraps=activation.delete) as delete:
            try:
                return self.suite.test_06(Test("Test", "test_06"))
            finally:
                delete.assert_called_once()

    def test_lock_failure_is_reported_after_deleting_the_activation(self):
        gone = http_response(204, b"")
        self.assertEqual(self.run_locked(http_response(423, self.ERROR), gone).state, TestStates.PASS)
        for locked, deleted, message in ((http_response(423, {}), gone, "schema"),
                                         (http_response(202, {}), gone, "code 202"),
                                         (http_response(202, {}), http_response(404, self.ERROR), "code 202")):
            with self.subTest(message=message), self.assertRaises(NMOSTestException) as raised:
                self.run_locked(locked, deleted)
            self.assertIn(message, raised.exception.args[0].detail)

    def test_only_a_400_response_refuses_a_forbidden_route(self):
        input = SimpleNamespace(id="i", getBlockSize=lambda: 2, getReordering=lambda: False,
                                getChannelList=lambda: [0] * 4, getRoutableOutputs=lambda: [output])
        output = SimpleNamespace(id="o", getChannelList=lambda: [0] * 4, getCaps=lambda: {"routable_inputs": ["i"]})
        accepted = "Was able|could be re-ordered"
        with mock.patch.object(is0801, "getInputList", return_value=[input]), \
                mock.patch.object(is0801, "getOutputList", return_value=[output]), \
                mock.patch.object(is0801, "Action", lambda *args: SimpleNamespace(
                    outputID=args[1], channelJSON=lambda: {})):
            for name in ("test_13", "test_14", "test_15"):
                for response, state, message in (
                        (http_response(400, self.ERROR), TestStates.PASS, "^$"),
                        (http_response(200, {"id": {"activation": {}}}), TestStates.FAIL, accepted),
                        (http_response(200, {}), TestStates.FAIL, accepted),
                        (http_response(202, {}), TestStates.FAIL, accepted),
                        (http_response(400, {}), TestStates.FAIL, "schema"),
                        (http_response(423, self.ERROR), TestStates.FAIL, "code 423"),
                        (http_response(500, self.ERROR), TestStates.FAIL, "code 500"),
                        ((False, "Connection timeout"), TestStates.FAIL, "Connection timeout")):
                    with self.subTest(test=name, response=response):
                        self.activate(response)
                        try:
                            result = getattr(self.suite, name)(Test("Test", name))
                        except NMOSTestException as e:
                            result = e.args[0]
                        self.assertEqual(result.state, state)
                        self.assertRegex(result.detail, message)

    def run_reordering(self, *inputs, statuses=None):
        """
        Run test_14 with Inputs of the given (block size, channels), which share an 8 channel Output.
        Returns the result state and, for each activation sent, its Inputs and the Input channel of each Output channel.
        """
        output = SimpleNamespace(id="o", getChannelList=lambda: [0] * 8)
        activations = []

        def request(method, url, json):
            routes = json["action"]["o"]
            activations.append(({route["input"] for route in routes.values()},
                                {int(channel): route["channel_index"] for channel, route in routes.items()}))
            status = statuses[len(activations) - 1] if statuses else 400
            return http_response(status, self.ERROR if status == 400 else {"id": {"activation": {}}})

        with mock.patch.object(is0801, "getInputList", return_value=[SimpleNamespace(
                id=str(i), getBlockSize=lambda size=size: size, getReordering=lambda: False,
                getChannelList=lambda channels=channels: [0] * channels, getRoutableOutputs=lambda: [output]
                ) for i, (size, channels) in enumerate(inputs)]), \
                mock.patch("nmostesting.suites.is08.calls.do_request", side_effect=request):
            return self.suite.test_14(Test("Test", "test_14")).state, activations

    def test_reordering_is_tested_for_each_input(self):
        """Each Input has its own activation and block size, even if the Output is the same"""
        state, activations = self.run_reordering((4, 8), (1, 8))
        self.assertEqual(state, TestStates.PASS)
        self.assertEqual(activations, [({"0"}, {0: 4, 1: 5, 2: 6, 3: 7, 4: 0, 5: 1, 6: 2, 7: 3}),
                                       ({"1"}, {0: 1, 1: 0})])

    def test_reordering_accepted_for_any_input_fails(self):
        for statuses, sent in (((200, 400), 1), ((400, 200), 2)):
            with self.subTest(statuses=statuses):
                state, activations = self.run_reordering((4, 8), (1, 8), statuses=statuses)
                self.assertEqual((state, len(activations)), (TestStates.FAIL, sent))

    def test_reordering_without_enough_channels_is_not_tested(self):
        self.assertEqual(self.run_reordering((8, 8)), (TestStates.UNCLEAR, []))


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
        audio = {"sample_rate": {"numerator": 48000}, "bit_depth": 24}
        for name, flow, on_422 in (("test_02_02_07_01", {}, TestStates.UNCLEAR),
                                   ("test_02_02_07_01", {"grain_rate": {"numerator": 25}}, TestStates.UNCLEAR),
                                   ("test_02_02_07_01", {"grain_rate": None}, TestStates.FAIL),
                                   ("test_02_02_07_02", audio, TestStates.UNCLEAR),
                                   ("test_02_03_05_01", {}, TestStates.UNCLEAR),
                                   ("test_02_03_05_02", {}, TestStates.UNCLEAR)):
            for status, expected in ((422, on_422), (400, TestStates.FAIL)):
                self.suite.do_request = lambda method, url, **kwargs: http_response(status, {}) \
                    if method == "PUT" else self.request(method, url, **kwargs)
                with self.subTest(test=name, flow=flow, status=status), mock.patch.dict(self.FLOW, flow):
                    self.assertEqual(getattr(self.suite, name)(Test("Test", name)).state, expected)

    def test_preference_is_checked_for_every_sender(self):
        """Senders are: good; bad (answers 400); fixed (answers 422)"""
        audio = {"sample_rate": {"numerator": 48000}, "bit_depth": 24}
        statuses = {"good": 200, "bad": 400, "fixed": 422}
        for name, flow in (("test_02_02_07_01", {}), ("test_02_02_07_02", audio)):
            for senders, expected in ((["good"], TestStates.PASS),
                                      (["fixed", "good"], TestStates.PASS),
                                      (["good", "fixed"], TestStates.PASS),
                                      (["fixed", "bad"], TestStates.FAIL),
                                      (["fixed"], TestStates.UNCLEAR)):
                def request(method, url, **kwargs):
                    if method == "PUT":
                        return http_response(next(statuses[s] for s in senders if "/{}/".format(s) in url), {})
                    if "/sources/" in url:
                        return http_response(200, {"channels": [{}, {}]})
                    return self.request(method, url, **kwargs)

                self.suite.do_request = request
                with self.subTest(test=name, senders=senders), mock.patch.dict(self.FLOW, flow), \
                        mock.patch.object(self.suite, "flow_format_video", senders), \
                        mock.patch.object(self.suite, "flow_format_audio", senders):
                    self.assertEqual(getattr(self.suite, name)(Test("Test", name)).state, expected)

    def test_constrained_rate_may_leave_out_the_denominator(self):
        for name, kind, current, results in (
                ("test_02_03_05_01", "grain_rate", {"numerator": 25},
                 (({"numerator": 50}, TestStates.PASS), ({"numerator": 50, "denominator": 1}, TestStates.PASS),
                  ({"numerator": 50, "denominator": 1001}, TestStates.FAIL), ({"numerator": 25}, TestStates.FAIL))),
                ("test_02_03_05_02", "sample_rate", {"numerator": 48000},
                 (({"numerator": 44100}, TestStates.PASS), ({"numerator": 44100, "denominator": 1}, TestStates.PASS),
                  ({"numerator": 48000}, TestStates.FAIL)))):
            for rate, expected in results:
                constrained = []

                def request(method, url, **kwargs):
                    if method == "PUT":
                        constrained.append(url)
                    if method == "GET" and url.startswith(self.suite.node_url):
                        return http_response(200, {"version": "0:{}".format(len(constrained)), "flow_id": "flow",
                                                   kind: rate})
                    if "/status" in url:
                        return http_response(200, {"state": "constrained"})
                    return self.request(method, url, **kwargs)

                self.suite.do_request = request
                with self.subTest(test=name, rate=rate), \
                        mock.patch.object(self.suite, "flow_" + kind, {"sender": current}):
                    self.assertEqual(getattr(self.suite, name)(Test("Test", name)).state, expected)

    def test_every_sender_is_checked(self):
        """
        Senders are: good; bad (keeps its rate); fixed (answers 422); violating (accepts the constraint, but cannot
        meet it); unconnected (has no Input).
        """
        for name, kind, old, new in (
                ("test_02_03_05_01", "grain_rate", {"numerator": 25}, {"numerator": 50}),
                ("test_02_03_05_02", "sample_rate", {"numerator": 48000}, {"numerator": 44100})):
            for senders, expected in ((("good", "good2"), TestStates.PASS),
                                      (("good", "bad"), TestStates.FAIL),
                                      (("bad", "good"), TestStates.FAIL),
                                      (("fixed", "good"), TestStates.PASS),
                                      (("violating", "unconnected", "good"), TestStates.PASS),
                                      (("fixed", "unconnected", "bad"), TestStates.FAIL),
                                      (("fixed", "violating"), TestStates.UNCLEAR),
                                      (("unconnected",), TestStates.UNCLEAR)):
                constrained = {sender: 0 for sender in senders}
                active = set()

                def request(method, url, **kwargs):
                    sender = next((s for s in senders if "/{}/".format(s) in url + "/"), None)
                    if url.endswith("/inputs/"):
                        return http_response(200, [] if sender == "unconnected" else ["input"])
                    if method == "PUT":
                        if sender == "fixed":
                            return http_response(422, {})
                        constrained[sender] += 1
                        active.add(sender)
                    if method == "DELETE":
                        active.discard(sender)
                    if "/status" in url:
                        return http_response(200, {"state": "active_constraints_violation" if sender == "violating"
                                                   else "constrained"})
                    if "/flows/" in url:
                        return http_response(200, {kind: old if sender == "bad" else new})
                    if sender:
                        return http_response(200, {"version": "0:{}".format(constrained[sender]), "flow_id": sender})
                    return self.request(method, url, **kwargs)

                self.suite.do_request = request
                with self.subTest(test=name, senders=senders), \
                        mock.patch.object(self.suite, "flow_format_video", senders), \
                        mock.patch.object(self.suite, "flow_format_audio", senders), \
                        mock.patch.object(self.suite, "flow_" + kind, {sender: old for sender in senders}):
                    self.assertEqual(getattr(self.suite, name)(Test("Test", name)).state, expected)
                    if expected != TestStates.FAIL:
                        self.assertEqual(active, set())

    def test_senders_that_share_an_input_are_given_time_to_settle(self):
        """The Node applies the changes made since the last delay as one update of the Input and Sender versions"""
        for name, kind, old, new in (
                ("test_02_03_05_01", "grain_rate", {"numerator": 25}, {"numerator": 50}),
                ("test_02_03_05_02", "sample_rate", {"numerator": 48000}, {"numerator": 44100})):
            for first_state in ("constrained", "active_constraints_violation"):
                node = {"version": 0, "active": frozenset(), "applied": frozenset()}

                def settle(delay):
                    if node["active"] != node["applied"]:
                        node.update(version=node["version"] + 1, applied=node["active"])

                def request(method, url, **kwargs):
                    sender = next((s for s in ("first", "second") if "/{}/".format(s) in url + "/"), None)
                    if method == "PUT":
                        # the constraints that matter to the shared Input are the same for either Sender
                        node["active"] = frozenset(["constrained"])
                    if method == "DELETE":
                        node["active"] = frozenset()
                    if "/status" in url:
                        return http_response(200, {"state": first_state if sender == "first" else "constrained"})
                    if "/flows/" in url:
                        return http_response(200, {kind: new})
                    if url.endswith("/properties/") or (sender and url.startswith(self.suite.node_url)):
                        return http_response(200, {"version": "0:{}".format(node["version"]), "flow_id": "flow"})
                    return self.request(method, url, **kwargs)

                self.suite.do_request = request
                senders = ["first", "second"]
                with self.subTest(test=name, first_state=first_state), \
                        mock.patch.object(is1101.time, "sleep", side_effect=settle), \
                        mock.patch.object(self.suite, "flow_format_video", senders), \
                        mock.patch.object(self.suite, "flow_format_audio", senders), \
                        mock.patch.object(self.suite, "flow_" + kind, {sender: old for sender in senders}):
                    result = getattr(self.suite, name)(Test("Test", name))
                    self.assertEqual((result.state, result.detail), (TestStates.PASS, ""))

    def test_input_version_only_changes_with_the_effective_edid(self):
        """A Sender that converts the rate by itself changes neither the Effective EDID nor the Input"""
        for name, kind, old, new in (
                ("test_02_03_05_01", "grain_rate", {"numerator": 25}, {"numerator": 50}),
                ("test_02_03_05_02", "sample_rate", {"numerator": 48000}, {"numerator": 44100})):
            for edid_changes, version_changes, expected in ((False, False, TestStates.PASS),
                                                            (False, True, TestStates.PASS),
                                                            (True, True, TestStates.PASS),
                                                            (True, False, TestStates.FAIL)):
                constrained = []

                def request(method, url, **kwargs):
                    if method == "PUT":
                        constrained.append(url)
                    if "/edid/" in url:
                        body = b"new" if constrained and edid_changes else b"old"
                        return http_response(200, body, "application/octet-stream")
                    if url.endswith("/properties/"):
                        return http_response(200, {"version": "1:{}".format(len(constrained) * version_changes)})
                    if "/status" in url:
                        return http_response(200, {"state": "constrained"})
                    if method == "GET" and url.startswith(self.suite.node_url):
                        return http_response(200, {"version": "0:{}".format(len(constrained)), "flow_id": "flow",
                                                   kind: new})
                    return self.request(method, url, **kwargs)

                self.suite.do_request = request
                with self.subTest(test=name, edid_changes=edid_changes, version_changes=version_changes), \
                        mock.patch.object(self.suite, "flow_" + kind, {"sender": old}):
                    self.assertEqual(getattr(self.suite, name)(Test("Test", name)).state, expected)

    def test_base_edid_changes_are_given_time_to_settle(self):
        """The Node applies the changes made since the last delay as one update of the Input and Sender versions"""
        node = {"version": 0, "base": None, "applied": None}

        def settle(delay):
            if node["base"] != node["applied"]:
                node.update(version=node["version"] + 1, applied=node["base"])

        def request(method, url, **kwargs):
            if url.rstrip("/").endswith("/edid/base"):
                node["base"] = "edid" if method == "PUT" else None
            elif not url.endswith("/inputs/"):
                return http_response(200, {"version": "0:{}".format(node["version"])})
            return self.request(method, url, **kwargs)

        self.suite.do_request = request
        self.suite.input_senders = ["first", "second"]
        with mock.patch.object(is1101.time, "sleep", side_effect=settle):
            result = self.suite.test_02_03_04(Test("Test", "test_02_03_04"))
        self.assertEqual((result.state, result.detail), (TestStates.PASS, ""))

    def test_alternative_rates_are_valid_and_different(self):
        grain_rates = [{"numerator": n, "denominator": 1} for n in (15, 24, 25, 30, 50, 60, 120)] + \
            [{"numerator": n, "denominator": 1001} for n in (24000, 30000, 60000, 120000)]
        sample_rates = [{"numerator": n} for n in (0, 32000, 44100, 48000, 88200, 96000, 192000)]
        for rates, alternative in ((grain_rates, self.suite.get_another_grain_rate),
                                   (sample_rates, self.suite.get_another_sample_rate)):
            for rate in rates:
                with self.subTest(rate=rate):
                    self.assertNotEqual(alternative(rate), rate)
                    self.assertEqual(alternative(rate).keys(), rate.keys())
                    self.assertTrue(all(type(value) is int for value in alternative(rate).values()))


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
