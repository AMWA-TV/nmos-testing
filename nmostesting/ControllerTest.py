# Copyright (C) 2021 Advanced Media Workflow Association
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

import time
import json
import uuid
import textwrap
from copy import deepcopy
from urllib.parse import urlparse
from dnslib import QTYPE

from .GenericTest import GenericTest, NMOSTestException, NMOSInitException
from . import Config as CONFIG
from .TestHelper import get_default_ip, get_mocks_hostname
from .TestResult import Test
from .NMOSUtils import NMOSUtils
from .TestingFacadeUtils import TestingFacadeUtils, TestingFacadeException

TESTING_FACADE_API_KEY = "testquestion"
QUERY_API_KEY = "query"
CONN_API_KEY = "connection"
REG_API_KEY = "registration"

RTP_RESOURCE_DATA_DIR = "test_data/controller"
MXL_RESOURCE_DATA_DIR = "test_data/controller/mxl"
MXL_TRANSPORT = "urn:x-nmos:transport:mxl"
MXL_CONNECTION_API_VERSION = "v1.2"


class ControllerTest(GenericTest):
    """
    Testing initial set up of new test suite for controller testing
    """

    def __init__(self, apis, registries, node, dns_server, auths, **kwargs):
        # Remove the Testing Facade spec_path as there are no corresponding GitHub repos for the Testing Facade API
        apis[TESTING_FACADE_API_KEY].pop("spec_path", None)
        # Ensure registration scope is added to JWT to allow authenticated
        # registration of mock resources with secure mock registry
        if CONFIG.ENABLE_AUTH:
            apis[REG_API_KEY] = {}
        GenericTest.__init__(self, apis, auths=auths, **kwargs)
        self.testing_facade_utils = TestingFacadeUtils(apis)
        self.primary_registry = registries[1] if registries else None
        self.node = node
        self.dns_server = dns_server
        self.mock_registry_base_url = ''
        self.mock_node_base_url = ''
        self.rtp_test_data = self._load_resource_templates(RTP_RESOURCE_DATA_DIR)
        self.rtp_test_data['node']['id'] = self.node.id
        self.mxl_test_data = self._load_resource_templates(MXL_RESOURCE_DATA_DIR)
        self.senders = []
        self.sender_ip_addresses = {}
        self.receivers = []
        # receiver list containing: {'label': '', 'description': '', 'id': '',
        #   'registered': True/False, 'connectable': True/False, 'display_answer': ''}
        self.senders_ip_base = '239.3.14.'  # Random multicast IP to assign to senders
        self.query_api_version = self.apis[QUERY_API_KEY]["version"] \
            if QUERY_API_KEY in apis and "version" in self.apis[QUERY_API_KEY] else "v1.3"
        self.connection_api_version = self.apis[CONN_API_KEY]["version"] \
            if CONN_API_KEY in apis and "version" in self.apis[CONN_API_KEY] else "v1.1"

    def set_up_tests(self):
        test = Test("Test setup", "set_up_tests")

        if self.dns_server:
            self.dns_server.load_zone(self.apis[QUERY_API_KEY]["version"], self.protocol, self.authorization,
                                      "test_data/controller/dns_records.zone", CONFIG.PORT_BASE+100)
            self.dns_server.set_expected_query(
                QTYPE.PTR,
                [
                    "_nmos-query._tcp.{}.".format(CONFIG.DNS_DOMAIN)
                ]
            )
        if self.primary_registry:
            # Reset registry to clear previous heartbeats, etc.
            self.primary_registry.reset()
            self.primary_registry.enable()

            host = get_mocks_hostname() if CONFIG.ENABLE_HTTPS else get_default_ip()
            self.mock_registry_base_url = self.protocol + '://' + host + ':'\
                + str(self.primary_registry.get_data().port) + '/'
            self.mock_node_base_url = self.protocol + '://' + host + ':' + str(self.node.port) + '/'

            # Populate mock registry with senders and receivers and store the results
            try:
                self._populate_registry(test)
            except NMOSTestException as e:
                raise NMOSInitException(e.args[0].detail)

            # Set up mock node
            self.node.registry_url = self.mock_registry_base_url
            self.node.registry_version = self.query_api_version

    def tear_down_tests(self):
        if self.primary_registry:
            self.primary_registry.disable()

        self.testing_facade_utils.reset()

        if self.dns_server:
            self.dns_server.reset()

        self.mock_registry_base_url = ''

    def assert_valid_staged_patch_schema(self, test, patch_request):
        """
        Raise NMOSTestException if the mock Node recorded that a /staged PATCH
        body does not comply with the IS-05 request schema.
        """
        if patch_request.get('schema_valid') is False:
            schema_error = patch_request.get('schema_error') or 'unknown validation error'
            raise NMOSTestException(test.FAIL(
                "PATCH /staged request body does not comply with the IS-05 schema: {}"
                .format(schema_error)
            ))

    def assert_valid_staged_patch_url(self, test, patch_request):
        """
        Raise NMOSTestException if the mock Node recorded that a /staged PATCH
        URL has a trailing slash.
        """
        if patch_request['path'].endswith('/'):
            raise NMOSTestException(test.FAIL(
                "PATCH /staged request URL has a trailing slash: {}"
                .format(patch_request['path'])
            ))

    def execute_tests(self, test_names):
        """Perform tests defined within this class"""

        if self.primary_registry:
            self.primary_registry.query_api_called = False

        self.pre_tests_message()

        super().execute_tests(test_names)

        self.post_tests_message()

    def generate_random_indices(self, index_range, min_index_count=2, max_index_count=4):
        """
        index_range: number of possible indices
        min_index_count, max_index_count: Minimum, maximum number of indices to be returned.
        """
        indices = list(range(index_range))
        index_count = NMOSUtils.RANDOM.randint(min_index_count, max_index_count)

        return NMOSUtils.RANDOM.sample(indices, index_count)

    def _format_device_metadata(self, label, description, id):
        """ Used to format answers based on device metadata """
        return label + ' (' + description + ', ' + id + ')'

    def _sender_transport(self, sender):
        return sender.get("transport", self.rtp_test_data["sender"]["transport"])

    def _receiver_transport(self, receiver):
        return receiver.get("transport", self.rtp_test_data["receiver"]["transport"])

    def _uses_mxl_transport(self, transport):
        return transport == MXL_TRANSPORT

    def _connection_api_version_for_transport(self, transport):
        if self._uses_mxl_transport(transport):
            return MXL_CONNECTION_API_VERSION
        return self.connection_api_version

    def _device_controls(self, transport, trailing_slash):
        connection_api_version = self._connection_api_version_for_transport(transport)
        return {
            "href": self.mock_node_base_url + "x-nmos/connection/" + connection_api_version
            + ("/" if trailing_slash else ""),
            "type": "urn:x-nmos:control:sr-ctrl/" + connection_api_version
        }

    def _sender_uses_rtp_transport(self, sender):
        return self._sender_transport(sender).startswith("urn:x-nmos:transport:rtp")

    def _sender_uses_mxl_transport(self, sender):
        return self._uses_mxl_transport(self._sender_transport(sender))

    def _receiver_uses_rtp_transport(self, receiver):
        return self._receiver_transport(receiver).startswith("urn:x-nmos:transport:rtp")

    def _receiver_uses_mxl_transport(self, receiver):
        return self._uses_mxl_transport(self._receiver_transport(receiver))

    def _resource_templates_for_sender(self, sender):
        if self._sender_uses_mxl_transport(sender):
            return self.mxl_test_data
        return self.rtp_test_data

    def _resource_templates_for_receiver(self, receiver):
        if self._receiver_uses_mxl_transport(receiver):
            return self.mxl_test_data
        return self.rtp_test_data

    def _populate_registry(self, test):
        """Populate registry and mock node with mock senders and receivers"""
        self.node.reset()  # Ensure previously added senders and receivers are removed
        if self.primary_registry:
            self.primary_registry.common.reset()  # Ensure any previously registered senders and receivers are removed
        sender_ip_final_octet = 159
        mxl_domain_id = str(uuid.uuid4())
        # Controllers MUST support device control hrefs both with and without a trailing slash,
        # so alternate between the two for the hrefs registered here, starting from a seeded choice
        trailing_slash = NMOSUtils.RANDOM.random() < 0.5

        # Register node
        self._register_node(test, self.node.id, "AMWA Test Suite Node", "AMWA Test Suite Node")

        # self.senders should be initialized in the set_up_tests() override of derived test
        # each mock sender defined as: {'label': <unique label>, 'description': '',
        #   'registered': <is registered with mock Registry>,
        #   'transport': <optional; defaults to RTP template transport>}
        for sender in self.senders:
            sender["id"] = str(uuid.uuid4())
            sender["device_id"] = str(uuid.uuid4())
            sender["flow_id"] = str(uuid.uuid4())
            sender["source_id"] = str(uuid.uuid4())
            sender_controls = self._device_controls(self._sender_transport(sender), trailing_slash)
            sender["controls_href"] = sender_controls["href"]
            sender["controls_type"] = sender_controls["type"]
            if sender["registered"]:
                trailing_slash = not trailing_slash
            if self._sender_uses_rtp_transport(sender):
                sender["manifest_href"] = self.mock_node_base_url + "x-nmos/connection/" \
                    + self.connection_api_version + "/single/senders/" + sender["id"] + "/transportfile"
            sender["version"] = NMOSUtils.get_TAI_time()
            sender["display_answer"] = self._format_device_metadata(sender['label'], sender['description'],
                                                                    sender['id'])
            # Introduce a short delay to ensure unique version numbers.
            # Version number is used by pagination in lieu of creation or update time
            time.sleep(0.1)
            if sender["registered"]:
                self._register_sender(test, sender)
                # Add RTP senders to mock node (IS-05 Connection API)
                if self._sender_uses_rtp_transport(sender):
                    sender_json = self._create_sender_json(sender)
                    sender_ip_address = self.senders_ip_base + str(sender_ip_final_octet)
                    self.node.add_sender(sender_json, sender_ip_address, sender.get("sdp_params", {}))
                    self.sender_ip_addresses[sender["id"]] = sender_ip_address
                    sender_ip_final_octet += 1
                elif self._sender_uses_mxl_transport(sender):
                    self.node.add_mxl_sender(self._create_sender_json(sender), mxl_domain_id)

        # self.receivers should be initialized in the set_up_tests() override of derived test
        # each mock receiver defined as: {'label': <unique label>, 'description': '',
        #   'connectable': <has IS-05 connection API>, 'registered': <is registered with mock Registry>,
        #   'transport': <optional; defaults to RTP template transport>}
        for receiver in self.receivers:
            receiver["id"] = str(uuid.uuid4())
            receiver["device_id"] = str(uuid.uuid4())
            receiver_controls = self._device_controls(self._receiver_transport(receiver), trailing_slash)
            receiver["controls_href"] = receiver_controls["href"]
            receiver["controls_type"] = receiver_controls["type"]
            if receiver["registered"] and receiver["connectable"]:
                trailing_slash = not trailing_slash
            receiver["version"] = NMOSUtils.get_TAI_time()
            receiver["display_answer"] = self._format_device_metadata(
                    receiver['label'], receiver['description'], receiver['id'])
            # Introduce a short delay to ensure unique version numbers.
            # Version number is used by pagination in lieu of creation or update time
            time.sleep(0.1)
            if receiver["registered"]:
                self._register_receiver(test, receiver)
                # Add receiver to mock node
                # Note: mock node is currently only a mock Connection API
                # so only add 'connectable' receivers
                if receiver["connectable"] and self._receiver_uses_rtp_transport(receiver):
                    receiver_json = self._create_receiver_json(receiver)
                    self.node.add_receiver(receiver_json)
                elif receiver["connectable"] and self._receiver_uses_mxl_transport(receiver):
                    self.node.add_mxl_receiver(self._create_receiver_json(receiver), mxl_domain_id)

    def _load_resource_templates(self, directory):
        """Loads IS-04 resource templates from a controller test data directory."""
        templates = {}
        resources = ["node", "device", "source", "flow", "sender", "receiver"]
        for resource in resources:
            with open("{}/v1.3_{}.json".format(directory, resource)) as resource_data:
                templates[resource] = json.load(resource_data)
        return templates

    def post_resource(self, test, type, data=None, reg_url=None, codes=None, fail=Test.FAIL, headers=None):
        """
        Perform a POST request on the Registration API to create or update a resource registration.
        Raises an NMOSTestException when the response is not as expected.
        Otherwise, on success, returns values of the Location header and X-Paging-Timestamp debugging header.
        """
        if not data:
            data = self.rtp_test_data[type]

        if not reg_url:
            reg_url = self.mock_registry_base_url + 'x-nmos/registration/v1.3/'

        if not codes:
            codes = [200, 201]

        valid, r = self.do_request("POST", reg_url + "resource", json={"type": type, "data": data}, headers=headers)
        if not valid:
            # Hmm - do we need these exceptions as the registry is our own mock registry?
            raise NMOSTestException(fail(test, "Registration API returned an unexpected response: {}".format(r)))

        location = None
        timestamp = None

        wrong_codes = [_ for _ in [200, 201] if _ not in codes]

        if r.status_code in wrong_codes:
            raise NMOSTestException(fail(test, "Registration API returned wrong HTTP code: {}".format(r.status_code)))
        elif r.status_code not in codes:
            raise NMOSTestException(fail(test, "Registration API returned an unexpected response: "
                                               "{} {}".format(r.status_code, r.text)))
        elif r.status_code in [200, 201]:
            # X-Paging-Timestamp is a response header that implementations may include to aid debugging
            if "X-Paging-Timestamp" in r.headers:
                timestamp = r.headers["X-Paging-Timestamp"]
            if "Location" not in r.headers:
                raise NMOSTestException(fail(test, "Registration API failed to return a 'Location' response header"))
            path = "{}resource/{}s/{}".format(urlparse(reg_url).path, type, data["id"])
            location = r.headers["Location"]
            if path not in location:
                raise NMOSTestException(fail(test, "Registration API 'Location' response header is incorrect: "
                                             "Location: {}".format(location)))
            if not location.startswith("/") and not location.startswith(self.protocol + "://"):
                raise NMOSTestException(fail(test, "Registration API 'Location' response header is invalid for the "
                                             "current protocol: Location: {}".format(location)))

        return location, timestamp

    def _register_node(self, test, node_id, label, description):
        """
        Perform POST requests on the Registration API to create node registration
        """
        node_data = deepcopy(self.rtp_test_data["node"])
        node_data["id"] = node_id
        node_data["label"] = label
        node_data["description"] = description
        node_data["version"] = NMOSUtils.get_TAI_time()
        self.post_resource(test, "node", node_data, codes=[201])

    def _create_sender_json(self, sender):
        templates = self._resource_templates_for_sender(sender)
        sender_data = deepcopy(templates["sender"])

        if "sdp_params" in sender:
            # Mapping sdp_params names to sender names
            # For JPEG XS Senders, 'bit_rate' and 'st2110_21_sender_type' MUST be included
            param_mapping = {'bit_rate': 'bit_rate', 'TP': 'st2110_21_sender_type'}

            for sdp_param, sender_param in param_mapping.items():
                if sdp_param in sender["sdp_params"]:
                    sender_data[sender_param] = sender["sdp_params"][sdp_param]

        overridden_properties = ["id",
                                 "label",
                                 "description",
                                 "device_id",
                                 "flow_id",
                                 "manifest_href",
                                 "transport",
                                 "version"]

        for property in overridden_properties:
            if property in sender:
                sender_data[property] = sender[property]

        return sender_data

    def _register_sender(self, test, sender, codes=[201], fail=Test.FAIL):
        """
        Perform POST requests on the Registration API to create sender registration
        Assume that Node has already been registered
        Use to create sender [code=201] or to update existing sender [code=200]
        """
        # use the test data as a template for creating new resources
        templates = self._resource_templates_for_sender(sender)

        # Register device
        device_data = deepcopy(templates["device"])
        device_data["id"] = sender["device_id"]
        device_data["label"] = "AMWA Test Device"
        device_data["description"] = "AMWA Test Device"
        device_data["node_id"] = self.node.id
        device_data["controls"][0]["href"] = sender["controls_href"]
        device_data["controls"][0]["type"] = sender["controls_type"]
        device_data["senders"] = [sender["id"]]
        device_data["receivers"] = []
        device_data["version"] = sender["version"]
        self.post_resource(test, "device", device_data, codes=codes, fail=fail)

        # Register source
        source_data = deepcopy(templates["source"])
        source_data["id"] = sender["source_id"]
        source_data["label"] = "AMWA Test Source"
        source_data["description"] = "AMWA Test Source"
        source_data["device_id"] = sender["device_id"]
        source_data["version"] = sender["version"]
        self.post_resource(test, "source", source_data, codes=codes, fail=fail)

        # Register flow
        flow_data = deepcopy(templates["flow"])
        flow_data["id"] = sender["flow_id"]
        flow_data["label"] = "AMWA Test Flow"
        flow_data["description"] = "AMWA Test Flow"
        flow_data["device_id"] = sender["device_id"]
        flow_data["source_id"] = sender["source_id"]
        flow_data["version"] = sender["version"]

        # Explicit override of flow parameters - used in JPEG XS testing
        if "flow_params" in sender:
            for param in sender["flow_params"]:
                flow_data[param] = sender["flow_params"][param]

        self.post_resource(test, "flow", flow_data, codes=codes, fail=fail)

        # Register sender
        sender_data = self._create_sender_json(sender)
        self.post_resource(test, "sender", sender_data, codes=codes, fail=fail)

    def delete_sender(self, test, sender):
        del_url = self.mock_registry_base_url + 'x-nmos/registration/v1.3/resource/senders/' + sender['id']

        valid, r = self.do_request("DELETE", del_url)
        if not valid:
            # Hmm - do we need these exceptions as the registry is our own mock registry?
            raise NMOSTestException(test.FAIL("Registration API returned an unexpected response: {}".format(r)))

    def _create_receiver_json(self, receiver):
        templates = self._resource_templates_for_receiver(receiver)
        receiver_data = deepcopy(templates["receiver"])

        overriden_properties = ["id", "label", "description", "device_id", "transport", "version", "caps"]

        for property in overriden_properties:
            if property in receiver:
                receiver_data[property] = receiver[property]

        return receiver_data

    def _register_receiver(self, test, receiver, codes=[201], fail=Test.FAIL):
        """
        Perform POST requests on the Registration API to create receiver registration
        Assume that Node has already been registered
        Use to create receiver [code=201] or to update existing receiver [code=200]
        """
        # use the test data as a template for creating new resources
        templates = self._resource_templates_for_receiver(receiver)

        # Register device
        device_data = deepcopy(templates["device"])
        device_data["id"] = receiver["device_id"]
        device_data["label"] = "AMWA Test Device"
        device_data["description"] = "AMWA Test Device"
        device_data["node_id"] = self.node.id
        if receiver["connectable"]:
            # Update the controls data with the URL of the mock node
            device_data["controls"][0]["href"] = receiver['controls_href']
            device_data["controls"][0]["type"] = receiver['controls_type']
        else:
            # Remove controls data
            device_data["controls"] = []
        device_data["version"] = receiver["version"]
        device_data["senders"] = []
        device_data["receivers"] = [receiver["id"]]
        self.post_resource(test, "device", device_data, codes=codes, fail=fail)

        # Register receiver
        receiver_data = self._create_receiver_json(receiver)

        self.post_resource(test, "receiver", receiver_data, codes=codes, fail=fail)

    def _delete_receiver(self, test, receiver):

        del_url = self.mock_registry_base_url + 'x-nmos/registration/v1.3/resource/receivers/' + receiver['id']

        valid, r = self.do_request("DELETE", del_url)
        if not valid:
            # Hmm - do we need these exceptions as the registry is our own mock registry?
            raise NMOSTestException(test.FAIL("Registration API returned an unexpected response: {}".format(r)))

        del_url = self.mock_registry_base_url + 'x-nmos/registration/v1.3/resource/devices/' + receiver['device_id']

        valid, r = self.do_request("DELETE", del_url)
        if not valid:
            # Hmm - do we need these exceptions as the registry is our own mock registry?
            raise NMOSTestException(test.FAIL("Registration API returned an unexpected response: {}".format(r)))

    def pre_tests_message(self):
        """
        Introduction to Controller Test Suite
        """
        # In order to give the tests some context, a pre tests message is displayed
        # on the Testing Façade prior to the tests starting. This communicates any
        # pre-requisites or setup required by the Test User. The pre tests message
        # will vary depending on whether or not unicast DNS-SD is being used to discover the mock Registry.

        if CONFIG.ENABLE_DNS_SD and CONFIG.DNS_SD_MODE == "unicast":
            registry_text = "A Test AMWA IS-04 reference Registry is available on the network " \
                            "and is being advertised via unicast DNS-SD."

            config_text = textwrap.dedent(f"""\
                          Please ensure that the following configuration has been set on the NCuT machine.

                          * Ensure that the primary DNS of the NCuT machine has been set to \"{get_default_ip()}\".
                          * Ensure that the NCuT unicast search domain is set to \"{CONFIG.DNS_DOMAIN}\".

                          Alternatively it\
                          """)
        else:
            registry_text = "A Test AMWA IS-04 reference Registry is available on the network."

            config_text = "It"

        query_api_url = f"{self.mock_registry_base_url}x-nmos/query/{self.query_api_version}"
        metadata = {'test_class': self.__class__.__name__, 'query_api_url': query_api_url}
        auth_text = ""
        ensure_text = "Please ensure the NCuT has located the test AMWA IS-04 Registry"
        if self.authorization:
            auth_server_url = self.primary_auth.make_issuer() + "/.well-known/oauth-authorization-server"
            metadata['auth_server_url'] = auth_server_url
            auth_text = textwrap.dedent(f"""
                        A Test AMWA IS-10 Authorization Server is available via the following URL:

                        {auth_server_url}
                        """)
            ensure_text += " and obtained an access token from the test AMWA IS-10 Authorization Server"

        question = textwrap.dedent(f"""\
                   These tests validate an NMOS Controller under Test (NCuT).

                   {registry_text}

                   {config_text} is possible to reach the Registry via the following URL:

                   {query_api_url}
                   """) + auth_text + f"\n{ensure_text} before clicking the 'Next' button.\n"

        try:
            self.testing_facade_utils.invoke_testing_facade(
                question, [], test_type="action", metadata=metadata)

        except TestingFacadeException:
            # pre_test_introducton timed out
            pass

    def post_tests_message(self):
        """
        Controller Test Suite complete!
        """
        # Once the tests are complete this post tests message is displayed.

        question = """\
                   NMOS Controller Test Suite complete!

                   Please press the 'Next' button to exit the tests.
                   """

        try:
            self.testing_facade_utils.invoke_testing_facade(question, [], test_type="action")

        except TestingFacadeException:
            # post_test_introducton timed out
            pass
