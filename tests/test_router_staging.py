import builtins
import contextlib
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import io
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


SCRIPT = Path(__file__).resolve().parents[1] / "router-staging"
loader = SourceFileLoader("staging", str(SCRIPT))
staging = module_from_spec(spec_from_loader(loader.name, loader))
sys.modules[loader.name] = staging
loader.exec_module(staging)


class CliInformationTest(unittest.TestCase):
    def test_help_describes_each_option_without_profile_or_preflight(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--help"],
                                capture_output=True, text=True, check=True)
        self.assertEqual(result.stderr, "")
        help_text = " ".join(result.stdout.split())
        for detail in (
            "-h, --help show",
            "--version print the embedded script version",
            "--inventory report SSR build, hardware, and memory",
            "--create-profile write a draft router-profile-draft.json",
            "--dry-run validate the profile and router",
            "--apply DRY_RUN_ID use the ID printed by a successful dry run",
            "--stage run a dry run and, if it passes, apply its plan",
            "--rollback APPLY_RUN_ID use the ID printed by apply or stage",
            "--profile PATH use this custom hardware profile JSON instead of selecting a "
            "built-in profile by visible memory",
        ):
            with self.subTest(detail=detail):
                self.assertIn(detail, help_text)

    def test_version_needs_no_profile_or_preflight(self):
        result = subprocess.run([str(SCRIPT), "--version"], capture_output=True, check=True)
        self.assertRegex(result.stdout, rb"\Arouter-staging [0-9]+\.[0-9]+\.[0-9]+\n\Z")
        self.assertEqual(result.stderr, b"")

    def test_unsupported_python_reports_version_before_importing_dataclasses(self):
        source = SCRIPT.read_text()
        original_import = builtins.__import__

        def import_without_dataclasses(name, *args, **kwargs):
            if name == "dataclasses":
                raise ModuleNotFoundError("No module named 'dataclasses'")
            return original_import(name, *args, **kwargs)

        with patch.object(sys, "version_info", (3, 8, 0)), \
                patch("builtins.__import__", side_effect=import_without_dataclasses):
            with self.assertRaises(SystemExit) as error:
                exec(compile(source, str(SCRIPT), "exec"), {"__file__": str(SCRIPT)})
        self.assertEqual(
            str(error.exception),
            "router-staging requires Python 3.9 or later (found {})".format(
                sys.version.split()[0]
            ),
        )


class ProfileLimitsTest(unittest.TestCase):
    def test_16gb_profile_leaves_system_limits_unchanged(self):
        facts = {"rpm_build": "7.0.7-example.el9.x86_64", "memory_mib": 15800}
        profile, _, selected = staging.select_profile(None, facts, staging.QUIET)
        self.assertEqual(selected, "built-in 16gb")
        for existing in (None, {"fibTableSize": 47721, "sessionCacheSize": 2048}):
            with self.subTest(existing=existing):
                source = {} if existing is None else {"sysLimitsOverride": existing}
                updated, changes = staging.plan_edit(json.dumps(source).encode(),
                                                     profile["overrides"])
                result = json.loads(updated)
                if existing is None:
                    self.assertNotIn("sysLimitsOverride", result)
                else:
                    self.assertEqual(result["sysLimitsOverride"], existing)
                self.assertFalse(any(change["setting"].startswith("sysLimitsOverride.")
                                     for change in changes))


class InventoryTest(unittest.TestCase):
    def test_vm_without_board_name_reports_null_and_matches_only_that_value(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dmi = root / "dmi"
            dmi.mkdir()
            (dmi / "product_uuid").write_text("12345678-1234-1234-1234-123456789abc\n")
            (dmi / "sys_vendor").write_text("Example Vendor\n")
            (dmi / "product_name").write_text("Example VM\n")
            pci = root / "pci"
            nic = pci / "0000:01:00.0"
            nic.mkdir(parents=True)
            (nic / "class").write_text("0x020000\n")
            for key in staging.PCI_KEYS:
                (nic / key).write_text("0x1234\n")
            meminfo = root / "meminfo"
            meminfo.write_text("MemTotal: 4194304 kB\n")
            image = root / "image"
            image.write_text("example-image\n")
            profile_path = root / "profile.json"
            report = Mock()
            with patch.multiple(staging, DMI=dmi, PCI=pci, IMAGE=image,
                                MEMINFO=meminfo), \
                    patch.object(staging, "probe", return_value="7.0.7-example.el9.x86_64"):
                facts = staging.inventory(report)
                self.assertIsNone(facts["dmi"]["board_name"])
                self.assertTrue(any(event.args == ("dmi_unavailable",)
                                    and event.kwargs["field"] == "board_name"
                                    for event in report.info.call_args_list))
                profile_path.write_text(json.dumps({
                    "schema": 1, "rpm_build": facts["rpm_build"],
                    "image_release": "example-image",
                    "hardware": {
                        "dmi": facts["dmi"], "pci_network": facts["pci_network"],
                        "memory_mib": {"min": 4096, "max": 4096},
                    },
                    "overrides": {},
                }))
                profile, _ = staging.load_profile(profile_path)
                staging.match_profile(profile, facts)

                (dmi / "board_name").write_text("\n")
                staging.match_profile(profile, staging.inventory(staging.QUIET))

                (dmi / "board_name").write_text("Example Board\n")
                with self.assertRaisesRegex(staging.StagingError, "dmi does not match"):
                    staging.match_profile(profile, staging.inventory(staging.QUIET))

    def test_inventory_requires_an_image_release_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "image"
            with patch.object(staging, "IMAGE", image), \
                    patch.object(staging, "probe", return_value="7.0.7-example.el9.x86_64"):
                with self.assertRaisesRegex(staging.StagingError, "package-based SSR"):
                    staging.inventory(staging.QUIET)
                image.touch()
                with self.assertRaisesRegex(staging.StagingError, "image release marker is empty"):
                    staging.inventory(staging.QUIET)

    def test_optional_identity_fields_are_checked_only_when_listed(self):
        nic = {"0000:01:00.0": dict.fromkeys(staging.PCI_KEYS, "0x1234")}
        facts = {
            "rpm_build": "7.0.7-example.el9.x86_64", "image_release": "example-image",
            "dmi": dict.fromkeys(staging.DMI_KEYS, "Example"),
            "pci_network": nic, "memory_mib": 8000,
        }
        profile = {
            "schema": 1, "rpm_build": facts["rpm_build"],
            "hardware": {"memory_mib": {"min": 7000, "max": 9000}},
            "overrides": {},
        }
        staging.validate_profile(profile)
        staging.match_profile(profile, dict(facts, pci_network={}))

        profile["hardware"]["pci_network"] = {}
        with self.assertRaisesRegex(staging.StagingError, "omit it to skip"):
            staging.validate_profile(profile)
        del profile["hardware"]["pci_network"]
        with self.assertRaisesRegex(staging.StagingError, "image_release must be a valid"):
            staging.validate_profile(dict(profile, image_release=None))
        for key, listed, mismatch in (
                ("image_release", (profile, "image_release"), "other-image"),
                ("dmi", (profile["hardware"], "dmi"), dict(facts["dmi"], board_name="Other")),
                ("pci_network", (profile["hardware"], "pci_network"),
                 {"0000:02:00.0": nic["0000:01:00.0"]})):
            with self.subTest(field=key):
                container, name = listed
                container[name] = facts[key]
                staging.validate_profile(profile)
                staging.match_profile(profile, facts)
                container[name] = mismatch
                staging.validate_profile(profile)
                with self.assertRaisesRegex(staging.StagingError, key + " does not match"):
                    staging.match_profile(profile, facts)
                container[name] = facts[key]

    def test_secure_communication_keepalives_validate_and_plan(self):
        keepalives = dict.fromkeys(staging.KEEPALIVE_KEYS, 5)
        profile = {"schema": 1, "hardware": {"memory_mib": {"min": 1, "max": 2}},
                   "overrides": {"secureCommunication": keepalives}}
        staging.validate_profile(profile)
        source = json.dumps({"secureCommunication": {"interNodeKeepAliveInterval": 5}}).encode()
        updated, changes = staging.plan_edit(source, profile["overrides"])
        self.assertEqual(json.loads(updated)["secureCommunication"], keepalives)
        self.assertEqual(len(changes), len(keepalives) - 1)
        for bad in ({"unknownKeepAlive": 5}, {"interNodeKeepAliveInterval": 0}):
            with self.subTest(bad=bad), self.assertRaises(staging.StagingError):
                staging.validate_profile(dict(profile, overrides={"secureCommunication": bad}))


@unittest.skipUnless(sys.platform == "linux" and os.geteuid() == 0,
                     "transaction tests require root on isolated Linux")
class BuiltInProfileTest(unittest.TestCase):
    facts = {"rpm_build": "7.0.7-example.el9.x86_64", "image_release": "example-image",
             "dmi": dict.fromkeys(staging.DMI_KEYS, "Example"), "pci_network": {}}

    def select(self, memory, path=None):
        return staging.select_profile(path, dict(self.facts, memory_mib=memory), staging.QUIET)

    def test_shipped_profiles_select_by_visible_memory(self):
        for memory, expected in ((6144, "8gb"), (7579, "8gb"), (10239, "8gb"),
                                 (10240, "16gb"), (15800, "16gb"), (20479, "16gb")):
            with self.subTest(memory=memory):
                profile, _, source = self.select(memory)
                self.assertEqual(source, "built-in " + expected)
                self.assertEqual(profile["overrides"]["init"]["juteMaxBufferSize"], 10485758)
        for memory in (4096, 20480):
            with self.subTest(memory=memory), self.assertRaisesRegex(
                    staging.StagingError, "no built-in profile matches"):
                self.select(memory)

    def test_custom_profile_replaces_selection_and_bad_directories_fail_clearly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            custom = root / "custom.json"
            custom.write_text(json.dumps({"schema": 1, "overrides": {},
                                          "hardware": {"memory_mib": {"min": 1, "max": 9000}}}))
            self.assertEqual(self.select(7579, custom)[2], "custom")
            with patch.object(staging, "PROFILES", root / "missing"), \
                    self.assertRaisesRegex(staging.StagingError, "no built-in profiles found"):
                self.select(7579)
            (root / "a.json").write_bytes(custom.read_bytes())
            with patch.object(staging, "PROFILES", root), \
                    self.assertRaisesRegex(staging.StagingError, "overlap: built-in a, built-in custom"):
                self.select(7579)
            (root / "b.json").write_text("{}")
            with patch.object(staging, "PROFILES", root), \
                    self.assertRaisesRegex(staging.StagingError, "built-in profile b.json:"):
                self.select(7579)


class TransactionTest(unittest.TestCase):
    def set_init_acl(self, path, writer_gid):
        acl = struct.pack("<I", 2) + b"".join(
            struct.pack("<HHI", *entry)
            for entry in ((1, 6, 0xffffffff), (4, 4, 0xffffffff), (8, 4, 12344),
                          (8, 6, writer_gid), (16, 6, 0xffffffff), (32, 4, 0xffffffff))
        )
        os.setxattr(path, "system.posix_acl_access", acl)
        return acl

    def enter_context(self, manager):
        value = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        return value

    def setUp(self):
        self.root = Path(self.enter_context(tempfile.TemporaryDirectory()))
        self.state = self.root / "state"
        self.config = self.root / "local.init"
        self.global_init = self.root / "global.init"
        self.mist = self.root / "config-applied"
        self.profile = self.root / "profile.json"
        self.base = b'{"init":{"id":"example","juteMaxBufferSize":2000000}, "unchanged":[1,2]}\n'
        self.config.write_bytes(self.base)
        self.config.chmod(0o640)
        os.setxattr(self.config, "user.staging-test", b"existing metadata")
        self.ports = {"0000:01:00.0": dict.fromkeys(staging.PCI_KEYS, "0x1234")}
        self.dmi = dict.fromkeys(staging.DMI_KEYS, "Example")
        self.facts = {
            "rpm_build": "7.0.7-example.el9.x86_64", "image_release": "example-image",
            "unit_fingerprint": "synthetic-fingerprint", "dmi": self.dmi,
            "pci_network": self.ports, "memory_mib": 7200,
        }
        self.payload = {
            "schema": 1, "rpm_build": self.facts["rpm_build"], "image_release": "example-image",
            "hardware": {
                "dmi": self.dmi, "pci_network": self.ports,
                "memory_mib": {"min": 7000, "max": 7500},
            },
            "overrides": {"init": {"juteMaxBufferSize": 4_000_000},
                          "sysLimitsOverride": {"sessionCacheSize": 128}},
        }
        self.write_profile()
        self.enter_context(patch.multiple(
            staging, CONFIG=self.config, STATE=self.state,
            MIST_APPLIED=self.mist,
        ))
        self.enter_context(patch.object(staging, "safe_config_directory",
                                       lambda: staging.verify_directory(self.root)))
        self.enter_context(patch.object(staging, "inventory", return_value=self.facts))
        self.services = self.enter_context(patch.object(
            staging, "probe", return_value="ActiveState=inactive\nLoadState=loaded"))

    def write_profile(self):
        self.profile.write_text(json.dumps(self.payload))

    def cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            result = staging.main(list(args))
        output = out.getvalue()
        run_id = next((line.split(": ", 1)[1] for line in output.splitlines()
                       if line.startswith(("DRY_RUN_ID: ", "APPLY_RUN_ID: ", "Run ID: "))), None)
        return result, run_id, output + err.getvalue()

    def dry_run(self):
        code, run_id, output = self.cli("--dry-run", "--profile", str(self.profile))
        self.assertEqual(code, 0, output)
        self.assertIn("[4/4]", output)
        return run_id

    def apply(self, candidate):
        return self.cli("--apply", candidate, "--profile", str(self.profile))

    def events(self, run_id):
        audit = self.state / run_id / "audit.jsonl"
        self.assertEqual(stat.S_IMODE(audit.stat().st_mode), 0o600)
        return [json.loads(line) for line in audit.read_text().splitlines()]

    def test_inventory_formats_stdout_without_changing_audit_data(self):
        self.dmi["board_name"] = None

        def collect(report):
            report.info("dmi_unavailable", field="board_name")
            report.info("inventory", **self.facts)
            return self.facts

        with patch.object(staging, "inventory", side_effect=collect):
            code, run_id, output = self.cli("--inventory")
            self.assertEqual(code, 0, output)
            self.assertIn("SSR build: 7.0.7-example.el9.x86_64", output)
            self.assertIn("Image release: example-image", output)
            self.assertIn("Board name: Not reported by firmware", output)
            self.assertIn("Visible memory: 7200 MiB", output)
            self.assertIn("Hardware fingerprint (SHA-256): synthetic-fingerprint", output)
            self.assertIn("0000:01:00.0: vendor 0x1234, device 0x1234, "
                          "subsystem vendor 0x1234, subsystem device 0x1234", output)
            self.assertNotIn('"pci_network"', output)
            events = self.events(run_id)
            entry, = [event for event in events if event["event"] == "inventory"]
            self.assertEqual({key: entry[key] for key in self.facts}, self.facts)
            self.assertTrue(any(event["event"] == "dmi_unavailable" for event in events))

            self.facts["pci_network"] = {}
            code, _, output = self.cli("--inventory")
            self.assertEqual(code, 0, output)
            self.assertIn("PCI network controllers:\n    None detected", output)

    def test_dry_run_audits_why_the_configuration_file_was_rejected(self):
        os.chown(self.config, 0, 12345)
        self.config.chmod(0o664)
        extra_link = self.root / "extra-link"
        os.link(self.config, extra_link)

        code, run_id, output = self.cli("--dry-run", "--profile", str(self.profile))

        self.assertEqual(code, 1, output)
        failure = self.events(run_id)[-1]
        self.assertEqual(failure["event"], "failure")
        for detail in (str(self.config), "expected exactly one hard link (found 2)",
                       "mode 0664 allows writes by group (GID 12345)"):
            self.assertIn(detail, failure["error"])
            self.assertIn(detail, output)
        self.assertEqual(self.config.read_bytes(), self.base)
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o664)

    @patch.object(staging.grp, "getgrnam", return_value=Mock(gr_gid=12345))
    def test_dry_run_rejects_acl_write_by_unapproved_group(self, _):
        os.chown(self.config, 0, 0)
        self.set_init_acl(self.config, 12346)
        code, run_id, output = self.cli("--dry-run", "--profile", str(self.profile))
        self.assertEqual(code, 1, output)
        self.assertIn("access ACL grants write to unapproved GID 12346",
                      self.events(run_id)[-1]["error"])

    def test_create_profile_writes_a_private_valid_draft_and_audit(self):
        self.facts["image_release"] = "example-ssr-image"
        self.facts["dmi"]["board_name"] = None
        with patch.object(Path, "cwd", return_value=self.root), \
                patch.object(staging, "CONFIG", self.root / "not-installed"):
            code, run_id, output = self.cli("--create-profile")
        self.assertEqual(code, 0, output)
        self.assertIn("[2/2]", output)
        self.assertIn("review and qualify", output)
        path = self.root / "router-profile-draft.json"
        profile, digest = staging.load_profile(path)
        self.assertEqual(profile, {
            "schema": 1,
            "rpm_build": self.facts["rpm_build"],
            "hardware": {
                "memory_mib": {"min": 7200, "max": 7200},
            },
            "overrides": {},
        })
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(self.config.read_bytes(), self.base)
        self.services.assert_not_called()
        events = self.events(run_id)
        self.assertEqual(events[0]["mode"], "create-profile")
        self.assertEqual(events[-1]["event"], "finish")
        self.assertTrue(any(event.get("profile_sha256") == digest
                            and event.get("path") == str(path) for event in events))

        code, _, output = self.cli("--dry-run", "--profile", str(path))
        self.assertEqual(code, 0, output)

    def test_create_profile_does_not_replace_an_existing_profile(self):
        path = self.root / "router-profile-draft.json"
        for symlink in (False, True):
            with self.subTest(symlink=symlink):
                saved = self.profile if symlink else path
                saved.write_text("operator edits\n")
                if symlink:
                    path.symlink_to(saved)
                with patch.object(Path, "cwd", return_value=self.root):
                    code, run_id, output = self.cli("--create-profile")
                self.assertEqual(code, 1, output)
                self.assertIn("already exists", output)
                self.assertEqual(saved.read_text(), "operator edits\n")
                self.assertEqual(path.is_symlink(), symlink)
                self.assertEqual(self.events(run_id)[-1]["event"], "failure")
                path.unlink()

    def test_create_profile_refuses_incompatible_ssr_build(self):
        self.facts["rpm_build"] = "7.1.0-example.el9.x86_64"
        with patch.object(Path, "cwd", return_value=self.root):
            code, _, output = self.cli("--create-profile")
        self.assertEqual(code, 1, output)
        self.assertIn("expected exact 7.0.7 RPM", output)
        self.assertFalse((self.root / "router-profile-draft.json").exists())

    def test_stage_saves_a_plan_and_links_it_from_apply_audit(self):
        code, dry_run_id, output = self.cli("--stage", "--profile", str(self.profile))
        self.assertEqual(code, 0, output)
        self.assertIn("DRY_RUN_ID: " + dry_run_id, output)
        self.assertIn("Phase 2/2: Apply plan from DRY_RUN_ID " + dry_run_id, output)
        apply_run_id, = [line.split(": ", 1)[1] for line in output.splitlines()
                         if line.startswith("APPLY_RUN_ID: ")]
        self.assertNotEqual(apply_run_id, dry_run_id)
        self.assertTrue(any(event.get("dry_run_id") == dry_run_id
                            for event in self.events(apply_run_id)))
        self.assertEqual(json.loads(self.config.read_bytes())["init"]["juteMaxBufferSize"],
                         4_000_000)

    def test_stage_without_profile_uses_matching_built_in_and_audits_it(self):
        built_in = self.root / "profiles"
        built_in.mkdir()
        (built_in / "lab.json").write_bytes(self.profile.read_bytes())
        with patch.object(staging, "PROFILES", built_in):
            code, dry_run_id, output = self.cli("--stage")
        self.assertEqual(code, 0, output)
        self.assertIn('profile_selected: {"profile": "built-in lab"', output)
        selected, = [event for event in self.events(dry_run_id)
                     if event["event"] == "profile_selected"]
        self.assertEqual(selected["profile_sha256"], staging.sha256(self.profile.read_bytes()))
        self.assertEqual(json.loads(self.config.read_bytes())["init"]["juteMaxBufferSize"],
                         4_000_000)
        with self.assertRaises(SystemExit) as error, contextlib.redirect_stderr(io.StringIO()):
            staging.main(["--inventory", "--profile", str(self.profile)])
        self.assertEqual(error.exception.code, 2)

    def test_combined_mode_stops_on_failed_dry_run_and_apply_requires_id(self):
        self.payload["overrides"]["init"]["id"] = "invalid"
        self.write_profile()
        code, _, output = self.cli("--stage", "--profile", str(self.profile))
        self.assertNotEqual(code, 0)
        self.assertNotIn("Phase 2/2", output)
        self.assertEqual(self.config.read_bytes(), self.base)
        for argv in (["--apply", "", "--profile", str(self.profile)],
                     ["--profile", str(self.profile), "--apply"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit) as error, \
                    contextlib.redirect_stderr(io.StringIO()):
                staging.main(argv)
            self.assertEqual(error.exception.code, 2)

    @patch.object(staging.grp, "getgrnam", return_value=Mock(gr_gid=12345))
    def test_plan_apply_idempotent_and_rollback_preserve_unrelated_state(self, _):
        for path in (self.config, self.global_init):
            if path == self.global_init:
                path.write_text('{"init":{"conductor":{"example":{"host":"127.0.0.1"}}}}')
            os.chown(path, 0, 0)
            self.set_init_acl(path, 12345)
        acl = os.getxattr(self.config, "system.posix_acl_access")
        first = self.dry_run()
        self.assertEqual(self.config.read_bytes(), self.base)
        code, applied, output = self.apply(first)
        self.assertEqual(code, 0, output)
        self.assertIn("online checks pending", output)
        self.assertEqual(json.loads(self.config.read_bytes()), {
            "init": {"id": "example", "juteMaxBufferSize": 4_000_000},
            "unchanged": [1, 2], "sysLimitsOverride": {"sessionCacheSize": 128},
        })
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o664)
        self.assertEqual(os.getxattr(self.config, "system.posix_acl_access"), acl)
        self.assertEqual(os.getxattr(self.config, "user.staging-test"), b"existing metadata")
        self.assertTrue(any(event["event"] == "write_intent" for event in self.events(applied)))
        inode = self.config.stat().st_ino
        code, repeated, output = self.apply(self.dry_run())
        self.assertEqual(code, 0, output)
        self.assertEqual(self.config.stat().st_ino, inode)
        self.assertFalse((self.state / repeated / "local.init.backup").exists())
        code, _, output = self.cli("--rollback", applied)
        self.assertEqual(code, 0, output)
        self.assertEqual(os.getxattr(self.config, "system.posix_acl_access"), acl)
        self.assertEqual(self.config.read_bytes(), self.base)
        self.assertEqual(os.getxattr(self.config, "user.staging-test"), b"existing metadata")
        self.assertEqual(self.global_init.read_text(),
                         '{"init":{"conductor":{"example":{"host":"127.0.0.1"}}}}')
        self.assertIsNone(staging.pending_run())

    def test_rollback_of_no_change_apply_explains_nothing_to_restore(self):
        self.payload["overrides"] = {}
        self.write_profile()
        dry_run_id = self.dry_run()
        code, apply_id, output = self.apply(dry_run_id)
        self.assertEqual(code, 0, output)
        self.assertTrue((self.state / apply_id / "audit.jsonl").exists())
        self.assertFalse((self.state / apply_id / "transaction.json").exists())

        code, _, output = self.cli("--rollback", apply_id)

        self.assertEqual(code, 1)
        self.assertIn("this apply made no changes; nothing to roll back", output)

    def test_changed_profile_build_or_memory_blocks_staging(self):
        plan = self.dry_run()
        self.payload["overrides"]["sysLimitsOverride"]["sessionCacheSize"] = 256
        self.write_profile()
        code, _, output = self.apply(plan)
        self.assertNotEqual(code, 0)
        self.assertIn("run a new dry run", output)
        for key, wrong in (("rpm_build", "7.0.70-example.el9.x86_64"), ("memory_mib", 16000)):
            with self.subTest(key=key):
                with patch.dict(self.facts, {key: wrong}):
                    code, _, output = self.cli("--dry-run", "--profile", str(self.profile))
                    self.assertNotEqual(code, 0)
                    self.assertIn("DO NOT SHIP", output)
        self.assertEqual(self.config.read_bytes(), self.base)

    def fake_systemctl(self, states):
        calls = []

        def probe(report, binary, *args, timeout=15):
            calls.append(args)
            unit = args[-1]
            if args[0] == "stop":
                states[unit] = "inactive"
                return ""
            return "LoadState=loaded\nActiveState=" + states[unit]

        self.services.side_effect = probe
        return calls

    def test_dry_run_previews_and_apply_stops_running_services(self):
        states = {"128T.service": "active", "salt-minion.service": "active"}
        calls = self.fake_systemctl(states)
        candidate = self.dry_run()
        self.assertFalse(any(call[0] == "stop" for call in calls))
        self.assertIn("apply will stop salt-minion.service, 128T.service", " ".join(
            event.get("result", "") for event in self.events(candidate)))
        self.assertEqual(self.config.read_bytes(), self.base)
        code, _, output = self.apply(candidate)
        self.assertEqual(code, 0, output)
        self.assertIn("[5/5]", output)
        self.assertEqual([call[-1] for call in calls if call[0] == "stop"],
                         ["salt-minion.service", "128T.service"])
        self.assertNotEqual(self.config.read_bytes(), self.base)

    def test_failed_or_unstoppable_service_blocks_staging(self):
        states = {"128T.service": "failed", "salt-minion.service": "inactive"}
        self.fake_systemctl(states)
        code, _, output = self.cli("--stage", "--profile", str(self.profile))
        self.assertNotEqual(code, 0)
        self.assertIn("failed state", output)
        states["128T.service"] = "active"
        self.services.side_effect = lambda report, binary, *args, timeout=15: (
            "" if args[0] == "stop" else "LoadState=loaded\nActiveState=" + states[args[-1]])
        code, _, output = self.cli("--stage", "--profile", str(self.profile))
        self.assertNotEqual(code, 0)
        self.assertIn("still running after stop", output)
        self.assertEqual(self.config.read_bytes(), self.base)

    def test_interruption_after_rename_restores_original(self):
        candidate = self.dry_run()
        atomic_write = staging.atomic_write
        interrupted = False

        def lose_process_after_rename(path, data, original=None):
            nonlocal interrupted
            atomic_write(path, data, original)
            if path == self.config and not interrupted:
                interrupted = True
                raise KeyboardInterrupt

        with patch.object(staging, "atomic_write", side_effect=lose_process_after_rename):
            code, run_id, output = self.apply(candidate)
        self.assertNotEqual(code, 0)
        self.assertIn("Automatic rollback", output)
        self.assertEqual(self.config.read_bytes(), self.base)
        self.assertIsNone(staging.pending_run())
        events = self.events(run_id)
        self.assertTrue(any(event["event"] == "automatic_rollback" for event in events))

    def test_unfinished_dry_run_does_not_authorize_apply(self):
        record = staging.Report.record

        def fail_final_audit(report, event, **fields):
            if event == "finish":
                raise OSError("injected audit storage failure")
            return record(report, event, **fields)

        with patch.object(staging.Report, "record", fail_final_audit):
            code, candidate, output = self.cli("--dry-run", "--profile", str(self.profile))
        self.assertNotEqual(code, 0)
        self.assertIn("DO NOT SHIP", output)
        self.assertTrue((self.state / candidate / "approved-plan.json").exists())
        code, _, output = self.apply(candidate)
        self.assertNotEqual(code, 0)
        self.assertIn("did not finish with a matching audit", output)
        self.assertEqual(self.config.read_bytes(), self.base)

    def test_process_loss_after_rename_requires_explicit_rollback(self):
        class AbruptExit(BaseException):
            pass

        candidate = self.dry_run()
        atomic_write = staging.atomic_write

        def exit_after_rename(path, data, original=None):
            atomic_write(path, data, original)
            if path == self.config:
                raise AbruptExit

        with patch.object(staging, "atomic_write", side_effect=exit_after_rename):
            with self.assertRaises(AbruptExit):
                self.apply(candidate)
        run_id = staging.pending_run()
        self.assertIsNotNone(run_id)
        self.assertNotEqual(self.config.read_bytes(), self.base)
        code, _, output = self.apply(candidate)
        self.assertNotEqual(code, 0)
        self.assertIn("unfinished transaction", output)
        code, _, output = self.cli("--rollback", run_id)
        self.assertEqual(code, 0, output)
        self.assertEqual(self.config.read_bytes(), self.base)
        self.assertIsNone(staging.pending_run())

    def test_audit_loss_after_write_retains_journal_until_rollback_is_audited(self):
        candidate = self.dry_run()
        record = staging.Report.record

        def audit_failure(report, event, **fields):
            if self.config.read_bytes() != self.base or event == "automatic_rollback":
                raise OSError("injected audit storage failure")
            return record(report, event, **fields)

        with patch.object(staging.Report, "record", audit_failure):
            code, run_id, output = self.apply(candidate)
        self.assertNotEqual(code, 0)
        self.assertIn("AUDIT WRITE FAILED", output)
        self.assertEqual(self.config.read_bytes(), self.base)
        self.assertEqual(staging.pending_run(), run_id)
        code, _, output = self.apply(candidate)
        self.assertNotEqual(code, 0)
        self.assertIn("unfinished transaction", output)
        code, _, output = self.cli("--rollback", run_id)
        self.assertEqual(code, 0, output)
        self.assertIsNone(staging.pending_run())

    def test_rollback_does_not_overwrite_external_edits(self):
        code, run_id, output = self.apply(self.dry_run())
        self.assertEqual(code, 0, output)
        external = b'{"init":{"id":"other"}}\n'
        self.config.write_bytes(external)
        code, _, output = self.cli("--rollback", run_id)
        self.assertNotEqual(code, 0)
        self.assertIn("refusing to overwrite", output)
        self.assertEqual(self.config.read_bytes(), external)

    def test_unsupported_override_and_applied_mist_configuration_are_blocked(self):
        self.payload["overrides"]["init"]["id"] = "other"
        self.write_profile()
        code, _, output = self.cli("--dry-run", "--profile", str(self.profile))
        self.assertNotEqual(code, 0)
        self.assertIn("unsupported or empty override", output)
        self.mist.touch()
        code, _, output = self.cli("--dry-run", "--profile", str(self.profile))
        self.assertNotEqual(code, 0)
        self.assertIn("Mist configuration has already been applied", output)
        self.assertEqual(self.config.read_bytes(), self.base)


if __name__ == "__main__":
    unittest.main()
