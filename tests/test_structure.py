"""Validación de estructura HACS, traducciones, servicios e higiene del repo."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "wem"

spec = importlib.util.spec_from_file_location(
    "wem_protocol_structure", COMPONENT / "protocol.py"
)
assert spec is not None and spec.loader is not None
protocol = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = protocol
spec.loader.exec_module(protocol)


def load_json(path: Path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def flatten_keys(value, prefix=""):
    keys = set()
    if isinstance(value, dict):
        for key, item in value.items():
            child = f"{prefix}.{key}" if prefix else key
            keys.add(child)
            keys.update(flatten_keys(item, child))
    return keys


def parse_services_yaml(text: str):
    services: dict[str, dict] = {}
    current_service = None
    section = None
    current_field = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if "\t" in raw:
            raise AssertionError(f"tab encontrado en services.yaml:{lineno}")
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = raw.strip()
        if indent == 0:
            if not stripped.endswith(":"):
                raise AssertionError(f"servicio inválido en línea {lineno}: {raw}")
            current_service = stripped[:-1].strip()
            services[current_service] = {"props": {}, "fields": {}}
            section = None
            current_field = None
        elif indent == 2 and current_service:
            if stripped == "fields:":
                section = "fields"
                current_field = None
            else:
                key, _, value = stripped.partition(":")
                services[current_service]["props"][key.strip()] = value.strip()
                section = "props"
        elif indent == 4 and current_service and section == "fields":
            if not stripped.endswith(":"):
                raise AssertionError(f"campo inválido en línea {lineno}: {raw}")
            current_field = stripped[:-1].strip()
            services[current_service]["fields"][current_field] = {}
        elif indent >= 6 and current_service and section == "fields" and current_field:
            key, _, value = stripped.partition(":")
            services[current_service]["fields"][current_field][key.strip()] = (
                value.strip()
            )
        else:
            raise AssertionError(f"estructura YAML inesperada en línea {lineno}: {raw}")
    return services


class RepositoryStructureTests(unittest.TestCase):
    def test_required_files_exist(self):
        required = [
            ROOT / "hacs.json",
            ROOT / "README.md",
            ROOT / "LICENSE",
            ROOT / ".gitignore",
            COMPONENT / "manifest.json",
            COMPONENT / "__init__.py",
            COMPONENT / "const.py",
            COMPONENT / "config_flow.py",
            COMPONENT / "protocol.py",
            COMPONENT / "services.yaml",
            COMPONENT / "strings.json",
            COMPONENT / "translations" / "es.json",
            COMPONENT / "translations" / "en.json",
        ]
        for path in required:
            with self.subTest(path=path):
                self.assertTrue(path.is_file(), f"falta {path}")

    def test_manifest_matches_contract(self):
        manifest = load_json(COMPONENT / "manifest.json")
        self.assertEqual(
            set(manifest),
            {
                "domain",
                "name",
                "version",
                "config_flow",
                "dependencies",
                "requirements",
                "iot_class",
                "codeowners",
                "documentation",
                "issue_tracker",
            },
        )
        self.assertEqual(manifest["domain"], "wem")
        self.assertEqual(manifest["name"], "Workstation Energy Manager")
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        self.assertIs(manifest["config_flow"], True)
        self.assertEqual(
            manifest["dependencies"],
            ["frontend", "mqtt", "panel_custom", "wake_on_lan"],
        )
        self.assertEqual(manifest["requirements"], [])
        self.assertEqual(manifest["iot_class"], "local_push")
        self.assertEqual(manifest["codeowners"], ["@ymiranda-web"])
        self.assertEqual(
            manifest["documentation"],
            "https://github.com/ymiranda-web/wem-home-assistant",
        )
        self.assertEqual(
            manifest["issue_tracker"],
            "https://github.com/ymiranda-web/wem-home-assistant/issues",
        )

    def test_hacs_manifest(self):
        hacs = load_json(ROOT / "hacs.json")
        self.assertEqual(set(hacs), {"name", "render_readme", "homeassistant"})
        self.assertEqual(hacs["name"], "Workstation Energy Manager")
        self.assertIs(hacs["render_readme"], True)
        self.assertEqual(hacs["homeassistant"], "2026.12.0")

    def test_translations_have_identical_keysets(self):
        strings = load_json(COMPONENT / "strings.json")
        english = load_json(COMPONENT / "translations" / "en.json")
        spanish = load_json(COMPONENT / "translations" / "es.json")
        self.assertEqual(strings, english)
        strings_keys = flatten_keys(strings)
        self.assertEqual(strings_keys, flatten_keys(spanish))

        config = strings["config"]
        self.assertEqual(
            set(config["step"]["user"]["data"]),
            {"host_id", "name", "mac"},
        )
        self.assertTrue({"invalid_host_id", "invalid_mac"} <= set(config["error"]))
        self.assertTrue(
            {"mqtt_not_configured", "already_configured", "already_in_progress"}
            <= set(config["abort"])
        )
        options = strings["options"]
        self.assertEqual(
            set(options["step"]["init"]["data"]),
            {"name", "mac", "command_ttl_seconds"},
        )
        self.assertTrue({"invalid_mac", "invalid_ttl"} <= set(options["error"]))

        exceptions = strings["exceptions"]
        init_source = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
        referenced_keys = set(re.findall(r'translation_key="([^"]+)"', init_source))
        self.assertTrue(referenced_keys)
        self.assertTrue(
            referenced_keys <= set(exceptions),
            referenced_keys - set(exceptions),
        )
        for key in referenced_keys:
            english_message = exceptions[key]["message"]
            spanish_message = spanish["exceptions"][key]["message"]
            self.assertTrue(english_message)
            self.assertTrue(spanish_message)
            if key in {"validation_error", "publish_failed", "wol_failed"}:
                self.assertIn("{error}", english_message)
                self.assertIn("{error}", spanish_message)

    def test_services_yaml_and_translations(self):
        services_yaml = (COMPONENT / "services.yaml").read_text(encoding="utf-8")
        parsed = parse_services_yaml(services_yaml)
        expected_services = set(protocol.ALL_SERVICES)
        self.assertEqual(set(parsed), expected_services)
        self.assertNotRegex(
            services_yaml,
            r"(?m)^\s+- \d+$",
            "las opciones de selector deben ser cadenas para HA 2026.12",
        )

        for lang_path in (
            COMPONENT / "strings.json",
            COMPONENT / "translations" / "en.json",
            COMPONENT / "translations" / "es.json",
        ):
            data = load_json(lang_path)
            self.assertEqual(set(data["services"]), expected_services)
            for service_name, service_data in data["services"].items():
                with self.subTest(lang=lang_path.name, service=service_name):
                    self.assertTrue(service_data["name"])
                    self.assertTrue(service_data["description"])
                    expected_fields = set(protocol.SERVICE_FIELDS[service_name])
                    expected_fields.add(protocol.ATTR_CONFIG_ENTRY_ID)
                    if service_name == "set_rule":
                        expected_fields.add("sync_legacy_helpers")
                    self.assertEqual(set(service_data["fields"]), expected_fields)
                    for field_data in service_data["fields"].values():
                        self.assertTrue(field_data["name"])
                        self.assertTrue(field_data["description"])

        for service_name, service_data in parsed.items():
            with self.subTest(service=service_name):
                self.assertTrue(service_data["props"].get("name"))
                self.assertTrue(service_data["props"].get("description"))
                expected_fields = set(protocol.SERVICE_FIELDS[service_name])
                expected_fields.add(protocol.ATTR_CONFIG_ENTRY_ID)
                if service_name == "set_rule":
                    expected_fields.add("sync_legacy_helpers")
                self.assertEqual(set(service_data["fields"]), expected_fields)
                for field_name, field_props in service_data["fields"].items():
                    with self.subTest(service=service_name, field=field_name):
                        self.assertIn("selector", field_props)
                        self.assertIn("name", field_props)
                        self.assertIn("description", field_props)
                for required_field in {
                    "set_profile": {"profile"},
                    "set_rule": {"enabled"},
                }.get(service_name, set()):
                    self.assertEqual(
                        service_data["fields"][required_field].get("required"),
                        "true",
                    )
                for field_props in service_data["fields"].values():
                    if field_props.get("required") == "true":
                        self.assertIn(service_name, {"set_profile", "set_rule"})

        self.assertIn("options:", services_yaml)
        self.assertIn("text:", services_yaml)
        self.assertIn("number:", services_yaml)
        self.assertIn("select:", services_yaml)
        self.assertIn("boolean:", services_yaml)

        protocol_services = set(protocol.MQTT_SERVICES)
        self.assertNotIn("request_poweroff", protocol_services)
        self.assertNotIn("request_poweroff", parsed)

    def test_readme_and_license_cover_delivery(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("# Workstation Energy Manager", readme)
        self.assertIn("HACS", readme)
        self.assertIn("repositorio personalizado", readme)
        self.assertIn("custom_components/wem", readme)
        self.assertIn("wake_on_lan.send_magic_packet", readme)
        for service in protocol.ALL_SERVICES:
            with self.subTest(service=service):
                self.assertIn(f"wem.{service}", readme)
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", license_text)


class RepositoryHygieneTests(unittest.TestCase):
    ALLOWED_EXAMPLE_MACS = {
        "AA:BB:CC:DD:EE:FF",
        "aa:bb:cc:dd:ee:ff",
        "aa-bb-cc-dd-ee-ff",
    }

    def _repository_files(self):
        for path in ROOT.rglob("*"):
            if not path.is_file():
                continue
            relative_parts = path.relative_to(ROOT).parts
            if any(
                part
                in {
                    ".git",
                    "__pycache__",
                    ".pytest_cache",
                    ".ruff_cache",
                    ".venv",
                    "venv",
                }
                for part in relative_parts
            ):
                continue
            if path.suffix in {".pyc", ".pyo"}:
                continue
            yield path

    def test_no_secrets_private_ips_real_macs_or_private_paths(self):
        private_ip_re = re.compile(
            r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
            r"|192\.168\.\d{1,3}\.\d{1,3}"
            r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"
        )
        token_patterns = (
            r"\b" + "gh" + r"[pos]_[A-Za-z0-9]{20,}",
            r"\b" + "github" + r"_pat_[A-Za-z0-9_]{20,}",
            r"\b" + "AK" + r"IA[0-9A-Z]{16}\b",
        )
        token_re = re.compile("|".join(token_patterns))
        private_path_re = re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+")
        mac_re = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
        private_key_marker = "PRIVATE" + " KEY-----"

        for path in self._repository_files():
            text = path.read_text(encoding="utf-8", errors="ignore")
            relative = path.relative_to(ROOT)
            with self.subTest(path=str(relative)):
                self.assertIsNone(
                    private_ip_re.search(text),
                    f"IP privada encontrada en {relative}",
                )
                self.assertIsNone(
                    token_re.search(text),
                    f"posible token encontrado en {relative}",
                )
                self.assertNotIn(
                    private_key_marker,
                    text,
                    f"posible clave privada encontrada en {relative}",
                )
                self.assertIsNone(
                    private_path_re.search(text),
                    f"ruta privada encontrada en {relative}",
                )
                for match in mac_re.findall(text):
                    if match.upper().replace("-", ":") not in {
                        mac.upper().replace("-", ":")
                        for mac in self.ALLOWED_EXAMPLE_MACS
                    }:
                        self.fail(
                            f"MAC no de ejemplo encontrada en {relative}: {match}"
                        )


if __name__ == "__main__":
    unittest.main()
