"""Pruebas de la capa pura del protocolo WEM (sin Home Assistant)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL_PATH = ROOT / "custom_components" / "wem" / "protocol.py"

spec = importlib.util.spec_from_file_location("wem_protocol", PROTOCOL_PATH)
assert spec is not None and spec.loader is not None
protocol = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = protocol
spec.loader.exec_module(protocol)

NOW = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


class HostIdTests(unittest.TestCase):
    def test_valid_host_ids(self):
        self.assertEqual(protocol.validate_host_id("workstation"), "workstation")
        self.assertEqual(protocol.validate_host_id("pc-01_a"), "pc-01_a")
        self.assertEqual(protocol.validate_host_id("  pc-01  "), "pc-01")
        self.assertEqual(protocol.validate_host_id("a" * 48), "a" * 48)
        self.assertEqual(protocol.validate_host_id("9box"), "9box")

    def test_invalid_host_ids(self):
        invalid = [
            None,
            123,
            "",
            "   ",
            "Workstation",
            "PC-01",
            "-pc",
            "_pc",
            "pc 01",
            "pc/01",
            "pc.01",
            "a" * 49,
            "pc\n01",
            "estación",
        ]
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(protocol.ProtocolError):
                    protocol.validate_host_id(value)


class MacTests(unittest.TestCase):
    def test_normalizes_valid_formats(self):
        expected = "AA:BB:CC:DD:EE:FF"
        variants = [
            "aa:bb:cc:dd:ee:ff",
            "AA:BB:CC:DD:EE:FF",
            "aa-bb-cc-dd-ee-ff",
            "aa.bb.cc.dd.ee.ff",
            "aabbccddeeff",
            "  aa:bb:cc:dd:ee:ff  ",
        ]
        for value in variants:
            with self.subTest(value=value):
                self.assertEqual(protocol.normalize_mac(value), expected)

    def test_rejects_invalid_macs(self):
        invalid = [
            None,
            123,
            "",
            "   ",
            "aa:bb:cc:dd:ee",
            "aa:bb:cc:dd:ee:ff:00",
            "gg:bb:cc:dd:ee:ff",
            "aa:bb-cc:dd:ee:ff",
            "aabbccddeef",
            "aabbccddeeff0",
        ]
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(protocol.ProtocolError):
                    protocol.normalize_mac(value)


class TopicsTests(unittest.TestCase):
    def test_topics_match_agent_contract(self):
        topics = protocol.build_topics("pc-01")
        self.assertEqual(topics.command, "wem/v1/pc-01/cmd/request")
        self.assertEqual(topics.response, "wem/v1/pc-01/cmd/response")
        self.assertEqual(topics.availability, "wem/v1/pc-01/availability")
        self.assertEqual(topics.state_summary, "wem/v1/pc-01/state/summary")
        self.assertEqual(topics.event, "wem/v1/pc-01/event")
        self.assertEqual(topics.discovery, "homeassistant/device/wem_pc-01/config")

    def test_custom_discovery_prefix_and_validation(self):
        topics = protocol.build_topics(" pc-01 ", "custom_prefix")
        self.assertEqual(topics.discovery, "custom_prefix/device/wem_pc-01/config")
        self.assertEqual(
            protocol.build_topics("pc", "").discovery,
            "homeassistant/device/wem_pc/config",
        )
        with self.assertRaises(protocol.ProtocolError):
            protocol.build_topics("pc", "bad/prefix")
        with self.assertRaises(protocol.ProtocolError):
            protocol.build_topics("BAD", "homeassistant")


class CommandEnvelopeTests(unittest.TestCase):
    def test_exact_payload_keys_and_timestamps(self):
        command = protocol.build_command(
            "request_suspend",
            {},
            now=NOW,
            ttl_seconds=30,
            request_id="ha-test-0001",
        )
        self.assertEqual(
            set(command),
            {"schema", "request_id", "issued_at", "expires_at", "action", "params"},
        )
        self.assertEqual(command["schema"], "wem.command.v1")
        self.assertEqual(command["request_id"], "ha-test-0001")
        self.assertEqual(command["issued_at"], "2026-01-02T03:04:05Z")
        self.assertEqual(command["expires_at"], "2026-01-02T03:04:35Z")
        self.assertEqual(command["action"], "request_suspend")
        self.assertEqual(command["params"], {})

    def test_ttl_is_configurable_and_bounded(self):
        command = protocol.build_command(
            "refresh_status",
            {},
            now=NOW,
            ttl_seconds=15,
            request_id="ha-ttl-0001",
        )
        self.assertEqual(command["expires_at"], "2026-01-02T03:04:20Z")
        for bad_ttl in (0, -1, 121, True, "30", 30.0, None):
            with self.subTest(ttl=bad_ttl):
                with self.assertRaises(protocol.ProtocolError):
                    protocol.build_command(
                        "refresh_status", {}, now=NOW, ttl_seconds=bad_ttl
                    )
        for good_ttl in (1, 30, 120):
            with self.subTest(ttl=good_ttl):
                built = protocol.build_command(
                    "refresh_status",
                    {},
                    now=NOW,
                    ttl_seconds=good_ttl,
                    request_id="ha-ttl-0002",
                )
                issued = datetime.fromisoformat(
                    built["issued_at"].replace("Z", "+00:00")
                )
                expires = datetime.fromisoformat(
                    built["expires_at"].replace("Z", "+00:00")
                )
                self.assertEqual((expires - issued).total_seconds(), good_ttl)

    def test_now_is_converted_to_utc_rfc3339(self):
        local_now = datetime(
            2026, 1, 2, 5, 4, 5, 123456, tzinfo=timezone(timedelta(hours=2))
        )
        command = protocol.build_command(
            "cancel_pending_suspend",
            {},
            now=local_now,
            request_id="ha-utc-0001",
        )
        self.assertEqual(command["issued_at"], "2026-01-02T03:04:05Z")
        self.assertEqual(command["expires_at"], "2026-01-02T03:04:35Z")

    def test_generated_request_ids_are_unique_and_valid(self):
        seen = set()
        for _ in range(100):
            command = protocol.build_command("refresh_status", {}, now=NOW)
            request_id = command["request_id"]
            self.assertRegex(request_id, re.compile(r"^[A-Za-z0-9._:-]{4,64}$"))
            self.assertTrue(request_id.startswith("ha-wem-"))
            self.assertNotIn(request_id, seen)
            seen.add(request_id)
            self.assertEqual(command["issued_at"], "2026-01-02T03:04:05Z")
            self.assertEqual(command["expires_at"], "2026-01-02T03:04:35Z")

    def test_request_id_validation_and_trimming(self):
        command = protocol.build_command(
            "refresh_status", {}, now=NOW, request_id="  ha-custom.1:2_3-4  "
        )
        self.assertEqual(command["request_id"], "ha-custom.1:2_3-4")
        for bad in ("", "abc", "a" * 65, "bad id", "bad/id", 123, None):
            if bad is None:
                continue
            with self.subTest(request_id=bad):
                with self.assertRaises(protocol.ProtocolError):
                    protocol.build_command(
                        "refresh_status", {}, now=NOW, request_id=bad
                    )

    def test_json_is_deterministic_and_compact(self):
        first = protocol.build_command(
            "set_profile",
            {"reason": "prueba", "profile": "balanced", "ttl_minutes": 60},
            now=NOW,
            request_id="ha-json-0001",
        )
        second = protocol.build_command(
            "set_profile",
            {"ttl_minutes": 60, "profile": "balanced", "reason": "prueba"},
            now=NOW,
            request_id="ha-json-0001",
        )
        encoded_first = protocol.encode_command(first)
        encoded_second = protocol.encode_command(second)
        self.assertEqual(encoded_first, encoded_second)
        self.assertNotIn(" ", encoded_first)
        self.assertIn(
            '"action":"set_profile","expires_at":"2026-01-02T03:04:35Z"',
            encoded_first,
        )
        self.assertEqual(json.loads(encoded_first), first)
        with self.assertRaises(protocol.ProtocolError):
            protocol.encode_command("not-a-mapping")  # type: ignore[arg-type]


class ParamsContractTests(unittest.TestCase):
    def test_unknown_action_and_unknown_param_are_rejected(self):
        with self.assertRaises(protocol.ProtocolError):
            protocol.validate_params("shutdown", {})
        with self.assertRaises(protocol.ProtocolError):
            protocol.validate_params("refresh_status", {"reason": ""})
        with self.assertRaises(protocol.ProtocolError):
            protocol.validate_params("request_suspend", {"invented": 1})
        with self.assertRaises(protocol.ProtocolError):
            protocol.validate_params("request_suspend", ["not", "a", "mapping"])

    def test_all_agent_actions_are_known(self):
        self.assertEqual(
            protocol.ALLOWED_ACTIONS,
            frozenset(
                {
                    "request_suspend",
                    "request_poweroff",
                    "schedule_suspend_when_idle",
                    "schedule_poweroff_when_idle",
                    "cancel_pending_suspend",
                    "keep_awake",
                    "release_own_lease",
                    "set_profile",
                    "set_mode",
                    "set_rule",
                    "refresh_status",
                    "request_diagnostics",
                }
            ),
        )

    def test_request_suspend_params(self):
        self.assertEqual(
            protocol.validate_params(
                "request_suspend", {"delay_seconds": 0, "reason": "x" * 200}
            ),
            {"delay_seconds": 0, "reason": "x" * 200},
        )
        self.assertEqual(
            protocol.validate_params("request_poweroff", {"delay_seconds": 3600}),
            {"delay_seconds": 3600},
        )
        invalid = [
            {"delay_seconds": -1},
            {"delay_seconds": 3601},
            {"delay_seconds": "10"},
            {"delay_seconds": True},
            {"reason": "x" * 201},
            {"reason": 5},
            {"warning_seconds": 10},
        ]
        for params in invalid:
            with self.subTest(params=params):
                with self.assertRaises(protocol.ProtocolError):
                    protocol.validate_params("request_suspend", params)

    def test_schedule_and_no_param_actions(self):
        for action in ("schedule_suspend_when_idle", "schedule_poweroff_when_idle"):
            with self.subTest(action=action):
                self.assertEqual(
                    protocol.validate_params(
                        action, {"warning_seconds": 3600, "reason": "r"}
                    ),
                    {"warning_seconds": 3600, "reason": "r"},
                )
                with self.assertRaises(protocol.ProtocolError):
                    protocol.validate_params(action, {"warning_seconds": 3601})
                with self.assertRaises(protocol.ProtocolError):
                    protocol.validate_params(action, {"delay_seconds": 0})
        for action in (
            "cancel_pending_suspend",
            "refresh_status",
            "request_diagnostics",
        ):
            with self.subTest(action=action):
                self.assertEqual(protocol.validate_params(action, None), {})
                self.assertEqual(protocol.validate_params(action, {}), {})
                for params in (
                    {"reason": "x"},
                    {"delay_seconds": 0},
                    {"duration_seconds": 0},
                ):
                    with self.assertRaises(protocol.ProtocolError):
                        protocol.validate_params(action, params)

    def test_keep_awake_params(self):
        self.assertEqual(
            protocol.validate_params(
                "keep_awake", {"duration_seconds": 0, "reason": "r"}
            ),
            {"duration_seconds": 0, "reason": "r"},
        )
        self.assertEqual(
            protocol.validate_params("keep_awake", {"duration_seconds": 86400}),
            {"duration_seconds": 86400},
        )
        for params in (
            {"duration_seconds": -1},
            {"duration_seconds": 86401},
            {"duration_seconds": 1.5},
            {"duration_seconds": True},
            {"reason": "x" * 201},
            {"profile": "balanced"},
        ):
            with self.assertRaises(protocol.ProtocolError):
                protocol.validate_params("keep_awake", params)

    def test_release_own_lease_only_accepts_lease_id(self):
        self.assertEqual(
            protocol.validate_params("release_own_lease", {"lease_id": "x" * 128}),
            {"lease_id": "x" * 128},
        )
        self.assertEqual(protocol.validate_params("release_own_lease", {}), {})
        for params in (
            {"reason": "no aceptado por el agente"},
            {"lease_id": "x" * 129},
            {"lease_id": 5},
        ):
            with self.assertRaises(protocol.ProtocolError):
                protocol.validate_params("release_own_lease", params)

    def test_set_profile_params(self):
        for profile in ("auto", "power-saver", "balanced", "performance"):
            with self.subTest(profile=profile):
                self.assertEqual(
                    protocol.validate_params("set_profile", {"profile": profile}),
                    {"profile": profile},
                )
        for ttl in (0, 30, 60, 120, 240):
            with self.subTest(ttl=ttl):
                self.assertEqual(
                    protocol.validate_params(
                        "set_profile", {"profile": "balanced", "ttl_minutes": ttl}
                    )["ttl_minutes"],
                    ttl,
                )
        invalid = [
            {},
            {"profile": ""},
            {"profile": "  "},
            {"profile": "turbo"},
            {"profile": "balanced", "ttl_minutes": 45},
            {"profile": "balanced", "ttl_minutes": True},
            {"profile": "balanced", "reason": "x" * 201},
            {"profile": "balanced", "warning_seconds": 10},
            {"profile": "balanced", "delay_seconds": 0},
        ]
        for params in invalid:
            with self.subTest(params=params):
                with self.assertRaises(protocol.ProtocolError):
                    protocol.validate_params("set_profile", params)

    def test_set_mode_only_allows_rollback_observe_only(self):
        self.assertEqual(
            protocol.validate_params("set_mode", {"observe_only": True}),
            {"observe_only": True},
        )
        for params in (
            {"observe_only": False},
            {},
            {"observe_only": "true"},
            {"observe_only": True, "reason": "x"},
        ):
            with self.assertRaises(protocol.ProtocolError):
                protocol.validate_params("set_mode", params)

    def test_set_rule_params(self):
        self.assertEqual(
            protocol.validate_params("set_rule", {"enabled": True}),
            {"enabled": True},
        )
        self.assertEqual(
            protocol.validate_params(
                "set_rule",
                {
                    "enabled": True,
                    "time": "23:30",
                    "action": "suspend",
                    "warning_seconds": 600,
                },
            ),
            {
                "enabled": True,
                "time": "23:30",
                "action": "suspend",
                "warning_seconds": 600,
            },
        )
        self.assertEqual(
            protocol.validate_params(
                "set_rule",
                {"enabled": True, "action": "suspend_force", "warning_seconds": 1800},
            )["warning_seconds"],
            1800,
        )
        invalid = [
            {},
            {"enabled": "true"},
            {"enabled": 1},
            {"enabled": True, "time": "7:00"},
            {"enabled": True, "time": "24:00"},
            {"enabled": True, "time": "23:60"},
            {"enabled": True, "time": "23:30:00"},
            {"enabled": True, "action": "reboot"},
            {"enabled": True, "warning_seconds": -1},
            {"enabled": True, "warning_seconds": 7201},
            {"enabled": True, "action": "suspend_force", "warning_seconds": 1799},
            {"enabled": True, "profile": "balanced"},
        ]
        for params in invalid:
            with self.subTest(params=params):
                with self.assertRaises(protocol.ProtocolError):
                    protocol.validate_params("set_rule", params)

    def test_build_command_rejects_unknown_action(self):
        with self.assertRaises(protocol.ProtocolError):
            protocol.build_command("activate_remote_actuation", {}, now=NOW)


class ServiceMappingTests(unittest.TestCase):
    def _build(self, service, data=None, **kwargs):
        command = protocol.build_service_command(
            service,
            data,
            now=NOW,
            request_id="ha-svc-0001",
            **kwargs,
        )
        self.assertEqual(command["schema"], "wem.command.v1")
        self.assertEqual(command["issued_at"], "2026-01-02T03:04:05Z")
        return command

    def test_mqtt_service_mapping(self):
        cases = [
            ("cancel_pending_suspend", {}, "cancel_pending_suspend", {}),
            ("request_suspend", {}, "request_suspend", {}),
            (
                "request_suspend",
                {"reason": "  trabajo  "},
                "request_suspend",
                {"reason": "trabajo"},
            ),
            ("release_own_lease", {}, "release_own_lease", {}),
            (
                "release_own_lease",
                {"lease_id": "lease-1"},
                "release_own_lease",
                {"lease_id": "lease-1"},
            ),
            (
                "set_profile",
                {"profile": "balanced", "ttl_minutes": 60, "reason": "tarea"},
                "set_profile",
                {"profile": "balanced", "ttl_minutes": 60, "reason": "tarea"},
            ),
            (
                "set_profile",
                {"profile": "auto"},
                "set_profile",
                {"profile": "auto"},
            ),
            (
                "set_rule",
                {
                    "enabled": True,
                    "time": "23:30",
                    "action": "suspend",
                    "warning_seconds": 600,
                },
                "set_rule",
                {
                    "enabled": True,
                    "time": "23:30",
                    "action": "suspend",
                    "warning_seconds": 600,
                },
            ),
            (
                "set_mode_observe_only",
                {},
                "set_mode",
                {"observe_only": True},
            ),
            ("refresh_status", {}, "refresh_status", {}),
            ("request_diagnostics", {}, "request_diagnostics", {}),
        ]
        for service, data, expected_action, expected_params in cases:
            with self.subTest(service=service, data=data):
                command = self._build(service, data)
                self.assertEqual(command["action"], expected_action)
                self.assertEqual(command["params"], expected_params)

    def test_config_entry_id_is_ignored_in_command(self):
        command = self._build("refresh_status", {"config_entry_id": "entry-123"})
        self.assertEqual(command["action"], "refresh_status")
        self.assertEqual(command["params"], {})

    def test_keep_awake_converts_minutes_and_defaults(self):
        self.assertEqual(
            self._build(
                "keep_awake", {"duration_minutes": 30, "reason": "compilación"}
            ),
            {
                "schema": "wem.command.v1",
                "request_id": "ha-svc-0001",
                "issued_at": "2026-01-02T03:04:05Z",
                "expires_at": "2026-01-02T03:04:35Z",
                "action": "keep_awake",
                "params": {"duration_seconds": 1800, "reason": "compilación"},
            },
        )
        self.assertEqual(
            self._build("keep_awake", {"duration_seconds": 45})["params"],
            {"duration_seconds": 45},
        )
        self.assertEqual(
            self._build("keep_awake", {})["params"],
            {"duration_seconds": 3600},
        )
        for data in (
            {"duration_minutes": 30, "duration_seconds": 1800},
            {"duration_minutes": 0},
            {"duration_minutes": 1441},
            {"duration_seconds": 0},
            {"duration_seconds": 86401},
            {"duration_minutes": True},
            {"duration_seconds": 1.5},
        ):
            with self.subTest(data=data):
                with self.assertRaises(protocol.ProtocolError):
                    self._build("keep_awake", data)

    def test_service_validation_rejects_unaccepted_fields(self):
        invalid_cases = [
            ("request_suspend", {"delay_seconds": 0}),
            ("request_suspend", {"unknown": "x"}),
            ("cancel_pending_suspend", {"reason": "x"}),
            ("release_own_lease", {"reason": "x"}),
            ("set_mode_observe_only", {"observe_only": False}),
            ("set_profile", {"profile": "turbo"}),
            ("set_profile", {"profile": "balanced", "ttl_minutes": 45}),
            (
                "set_rule",
                {"enabled": True, "action": "suspend_force", "warning_seconds": 600},
            ),
            ("set_rule", {"enabled": True, "time": "9:00"}),
            ("set_rule", {"enabled": True, "reason": "no expuesto"}),
            ("refresh_status", {"anything": 1}),
        ]
        for service, data in invalid_cases:
            with self.subTest(service=service, data=data):
                with self.assertRaises(protocol.ProtocolError):
                    self._build(service, data)

    def test_wake_on_lan_and_unknown_services_do_not_build_mqtt(self):
        for service in ("wake_on_lan", "request_poweroff", "unknown_service"):
            with self.subTest(service=service):
                with self.assertRaises(protocol.ProtocolError):
                    self._build(service, {})
        for service in ("request_poweroff", "schedule_suspend_when_idle"):
            self.assertNotIn(service, protocol.SERVICE_TO_ACTION)

    def test_service_mapping_covers_exposed_services_once(self):
        self.assertEqual(
            protocol.ALL_SERVICES,
            (
                "cancel_pending_suspend",
                "request_suspend",
                "keep_awake",
                "release_own_lease",
                "set_profile",
                "set_rule",
                "set_mode_observe_only",
                "refresh_status",
                "request_diagnostics",
                "wake_on_lan",
            ),
        )
        self.assertEqual(len(set(protocol.ALL_SERVICES)), len(protocol.ALL_SERVICES))
        self.assertEqual(
            set(protocol.SERVICE_TO_ACTION),
            set(protocol.MQTT_SERVICES),
        )

    def test_service_ttl_is_forwarded(self):
        command = self._build("refresh_status", {}, ttl_seconds=60)
        self.assertEqual(command["expires_at"], "2026-01-02T03:05:05Z")
        with self.assertRaises(protocol.ProtocolError):
            self._build("refresh_status", {}, ttl_seconds=121)


class EntrySettingsTests(unittest.TestCase):
    def test_options_override_and_normalization(self):
        settings = protocol.resolve_entry_settings(
            {"host_id": "pc-01"},
            {
                "name": "  Estación  ",
                "mac": "aa-bb-cc-dd-ee-ff",
                "command_ttl_seconds": 45,
            },
        )
        self.assertEqual(
            settings,
            {
                "host_id": "pc-01",
                "name": "Estación",
                "mac": "AA:BB:CC:DD:EE:FF",
                "command_ttl_seconds": 45,
            },
        )

    def test_defaults_and_fallbacks(self):
        self.assertEqual(
            protocol.resolve_entry_settings({"host_id": " pc-01 "}, {}),
            {
                "host_id": "pc-01",
                "name": "pc-01",
                "mac": "",
                "command_ttl_seconds": 30,
            },
        )
        self.assertEqual(
            protocol.resolve_entry_settings(
                {"host_id": "pc-01", "mac": "aabbccddeeff"},
                {"name": "   ", "mac": "", "command_ttl_seconds": 999},
            ),
            {
                "host_id": "pc-01",
                "name": "pc-01",
                "mac": "",
                "command_ttl_seconds": 30,
            },
        )

    def test_option_ttl_bounds(self):
        for value in (5, 30, 120):
            self.assertEqual(protocol.validate_option_ttl_seconds(value), value)
        for value in (4, 121, True, "30", 30.5, None):
            with self.assertRaises(protocol.ProtocolError):
                protocol.validate_option_ttl_seconds(value)


if __name__ == "__main__":
    unittest.main()
