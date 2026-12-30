#!/usr/bin/env python3
"""Check CI invariants without running a publishing job or contacting GitHub."""
import json
from pathlib import Path
import re
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github/workflows/build.yml"


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = WORKFLOW.read_text()
        cls.workflow = yaml.load(cls.raw, Loader=yaml.BaseLoader)
        cls.jobs = cls.workflow["jobs"]

    def test_release_gate_and_independent_mac_uploads(self):
        base = self.jobs["Upload"]
        self.assertEqual(set(base["needs"]), {"Vars", "Build", "cli", "desktop", "wasm"})
        for group in ("qemu", "cli", "desktop"):
            upload = self.jobs[f"Upload-macos-{group}"]
            self.assertEqual(set(upload["needs"]), {"Vars", "Upload", f"macos-{group}"})
            self.assertIn("github.event_name == 'push'", upload["if"])
            self.assertIn("refs/tags/", upload["if"])
        self.assertIn("github.event_name == 'push'", base["if"])
        self.assertIn("refs/tags/", base["if"])
        self.assertEqual(set(self.jobs["Release-checksum"]["needs"]),
                         {"Vars", "Upload", "Upload-macos-qemu", "Upload-macos-cli", "Upload-macos-desktop"})
        self.assertIn("needs.Upload.result == 'success'", self.jobs["Release-checksum"]["if"])

    def test_late_release_is_explicit_and_serialized(self):
        path = ROOT / ".github/workflows/external-macos-late-release.yml"
        workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(set(workflow["on"]), {"workflow_dispatch"})
        self.assertEqual(workflow["on"]["workflow_dispatch"]["inputs"]["apply"]["default"], "false")
        self.assertEqual(workflow["concurrency"]["group"], "build-${{ github.ref }}-auto")
        self.assertEqual(workflow["concurrency"]["cancel-in-progress"], "false")
        self.assertEqual(self.workflow["concurrency"]["group"],
                         "build-${{ github.ref }}-${{ github.event_name == 'workflow_dispatch' && 'manual' || 'auto' }}")
        jobs = workflow["jobs"]
        self.assertIn("github.ref_type == 'tag'", jobs["verify"]["if"])
        self.assertEqual(jobs["verify"]["environment"], {"name": "external-macos-ci", "deployment": "false"})
        self.assertNotIn("environment", jobs["append"])
        self.assertIn("inputs.apply == true", jobs["append"]["if"])
        self.assertIn("github.ref_type == 'tag'", jobs["append"]["if"])
        self.assertEqual(jobs["append"]["needs"], "verify")
        self.assertEqual(jobs["verify"]["permissions"]["contents"], "read")
        self.assertEqual(jobs["append"]["permissions"]["contents"], "write")
        self.assertNotIn("CIRCLECI_TOKEN", str(jobs["append"]))
        self.assertIn("--apply", jobs["append"]["steps"][-1]["run"])
        self.assertNotIn("--apply", str(jobs["verify"]))
        self.assertNotIn("CODEMAGIC_API_TOKEN", str(jobs["append"]))
        self.assertEqual(workflow["on"]["workflow_dispatch"]["inputs"]["provider"]["options"], ["circleci", "codemagic"])
        steps = jobs["verify"]["steps"]
        self.assertEqual({s["if"] for s in steps if s.get("name", "").startswith("Retrieve exact release")},
                         {"inputs.provider == 'circleci'", "inputs.provider == 'codemagic'"})
        for job in jobs.values():
            for step in job["steps"]:
                if "uses" in step:
                    self.assertRegex(step["uses"], r"^[^@]+@[0-9a-f]{40}$")

    def test_external_coordinator_is_manual_tag_only(self):
        path = ROOT / ".github/workflows/external-macos-coordinate.yml"
        workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(set(workflow["on"]), {"workflow_dispatch"})
        self.assertEqual(workflow["concurrency"]["group"], "external-macos-global-coordinator")
        self.assertEqual(workflow["concurrency"]["cancel-in-progress"], "false")
        inputs = workflow["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(inputs["operation"]["default"], "status")
        for provider in ("codemagic", "circleci"):
            self.assertEqual(inputs[provider + "_free_only"]["default"], "false")
        status, coordinate = workflow["jobs"]["status"], workflow["jobs"]["coordinate"]
        self.assertEqual(status["permissions"]["contents"], "read")
        self.assertNotIn("CODEMAGIC_API_TOKEN", str(status))
        self.assertNotIn("CIRCLECI_TOKEN", str(status))
        self.assertIn("github.ref_type == 'tag'", coordinate["if"])
        self.assertEqual(coordinate["environment"], {"name": "external-macos-ci", "deployment": "false"})
        self.assertNotIn("environment", status)
        self.assertEqual(self.jobs["deploy-wasm"]["environment"]["name"], "github-pages")
        self.assertNotIn("deployment", self.jobs["deploy-wasm"]["environment"])
        self.assertIn("--github-ledger submit", str(coordinate))
        self.assertIn("--github-run-id", str(coordinate))
        self.assertIn("--confirm-free-only", str(coordinate))
        self.assertNotIn("--apply", str(coordinate))
        self.assertEqual(coordinate["permissions"]["contents"], "write")

    def test_linux_build_baseline(self):
        self.assertNotIn("ubuntu-22.04", self.raw)
        self.assertNotIn("ubuntu:22.04", self.raw)
        for job in ("Build", "cli", "desktop"):
            rows = self.jobs[job]["strategy"]["matrix"]["include"]
            linux_rows = [r for r in rows if r["runs_on"].startswith("ubuntu-")]
            self.assertEqual({r["runs_on"] for r in linux_rows}, {"ubuntu-24.04", "ubuntu-24.04-arm"})
            if job == "Build":
                self.assertEqual({r["container"] for r in linux_rows}, {"ubuntu:24.04"})
        config = json.loads((ROOT / "eink-qemu/desktop/src-tauri/tauri.linux.bundle.conf.json").read_text())
        dependencies = config["bundle"]["linux"]["deb"]["depends"]
        for dep in ("libc6 (>= 2.39)", "libgtk-3-0t64", "libglib2.0-0t64", "libpng16-16t64"):
            self.assertIn(dep, dependencies)

    def test_native_and_cross_matrices(self):
        for component in ("qemu", "cli"):
            job = self.jobs[f"macos-{component}"]
            matrix = job["strategy"]["matrix"]["include"]
            profiles = [json.loads(value) for value in re.findall(r"'(\[.*?\])'", matrix)]
            self.assertEqual(len(profiles), 2)
            native, cross = profiles
            self.assertEqual(native, [
                {"arch": "arm64", "targets": "aarch64-apple-darwin"},
                {"arch": "x86_64", "targets": "x86_64-apple-darwin"},
            ])
            self.assertEqual(cross, [{"arch": "both", "targets": "aarch64-apple-darwin,x86_64-apple-darwin"}])
            self.assertIn("matrix.arch == 'x86_64' && (inputs.macos_intel_runner || 'macos-26-intel')", job["runs-on"])
            self.assertIn("inputs.macos_runner", job["runs-on"])
            self.assertEqual(job["strategy"]["fail-fast"], "false")
            self.assertEqual(job["strategy"]["max-parallel"], "1")
            rosetta = next(s for s in job["steps"] if s.get("name") == "Enable x86_64 execution for cross-build checks")
            self.assertEqual(rosetta["if"], "matrix.arch == 'both'")
            uploads = [s for s in job["steps"] if "actions/upload-artifact@" in s.get("uses", "")]
            self.assertEqual(len(uploads), 4 if component == "qemu" else 2)
            for upload in uploads:
                arch = "arm64" if "-aarch64-" in upload["with"]["name"] else "x86_64"
                self.assertEqual(upload["if"], f"matrix.arch == 'both' || matrix.arch == '{arch}'")
        desktop = self.jobs["macos-desktop"]
        self.assertEqual(set(desktop["needs"]), {"Vars", "macos-qemu", "macos-cli", "desktop-resources"})
        self.assertIn("universal-apple-darwin", str(desktop["steps"]))
        self.assertNotIn("macos-15-intel", desktop["runs-on"])

    def test_manual_runs_isolated_and_pages_main_only(self):
        rule = self.workflow["concurrency"]
        self.assertIn("workflow_dispatch", rule["group"])
        self.assertIn("github.ref_type != 'tag'", rule["cancel-in-progress"])
        self.assertIn("refs/heads/", self.jobs["deploy-wasm"]["if"])
        self.assertEqual(self.workflow["env"]["WASM_PAGES_BRANCH"], "main")
        self.assertIn("github.event_name == 'push'", self.jobs["deploy-wasm"]["if"])

    def test_manual_scopes_and_runner_choices(self):
        inputs = self.workflow["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(inputs["build_scope"]["options"], ["all", "macos-only", "non-macos"])
        self.assertEqual(inputs["build_scope"]["default"], "all")
        self.assertEqual(inputs["macos_runner"]["options"], ["macos-latest", "macos-15", "macos-26", "xcode-27"])
        self.assertEqual(inputs["macos_runner"]["default"], "xcode-27")
        for job in ("macos-qemu", "macos-cli", "macos-desktop"):
            self.assertIn("inputs.macos_runner || 'xcode-27'", self.jobs[job]["runs-on"])
        self.assertEqual(inputs["macos_intel_runner"]["options"], ["macos-15-intel", "macos-26-intel"])
        for job in ("Build", "cli", "desktop", "wasm"):
            self.assertEqual(self.jobs[job]["if"], "github.event_name != 'workflow_dispatch' || inputs.build_scope != 'macos-only'")
        for job in ("macos-qemu", "macos-cli", "macos-desktop"):
            self.assertEqual(self.jobs[job]["if"], "(github.event_name == 'push' && github.ref_type == 'tag') || (github.event_name == 'workflow_dispatch' && inputs.build_scope != 'non-macos')")
        for job in ("Vars", "desktop-resources"):
            self.assertNotIn("if", self.jobs[job])

    def test_modern_toolchain_consistent_across_providers(self):
        env = self.workflow["env"]
        self.assertEqual(env["NODE_VERSION"], "26.15.1")
        self.assertEqual(env["PNPM_VERSION"], "12.31.0")
        self.assertEqual(self.jobs["wasm"]["env"]["EMSDK_VERSION"], "7.0.5")
        manifest = json.loads((ROOT / "eink-qemu/desktop/package.json").read_text())
        self.assertEqual(manifest["packageManager"], "pnpm@" + env["PNPM_VERSION"])
        external = (ROOT / ".github/ci-external-macos/build.sh").read_text()
        self.assertIn("setup_pnpm " + env["PNPM_VERSION"], external)
        node = (ROOT / ".github/ci-external-macos/node_setup.sh").read_text()
        self.assertIn("version=" + env["NODE_VERSION"], node)
        self.assertIn("shasum -a 256 -c", node)
        codemagic = yaml.load((ROOT / "codemagic.yaml").read_text(), Loader=yaml.BaseLoader)
        circle = yaml.load((ROOT / ".circleci/config.yml").read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(circle["jobs"]["macos-release"]["macos"]["xcode"], "27.3")
        for workflow in codemagic["workflows"].values():
            self.assertEqual(workflow["environment"]["xcode"], "27.3")
        for job in ("Build", "cli", "desktop"):
            self.assertEqual({row["runs_on"] for row in self.jobs[job]["strategy"]["matrix"]["include"] if row["runs_on"].startswith("windows-")}, {"windows-2025"})

    def test_no_development_only_workflows(self):
        self.assertNotIn("ci/runner-modernization", self.workflow["on"]["push"]["branches"])
        self.assertFalse((ROOT / ".github/workflows/macos-runner-probe.yml").exists())
        self.assertFalse((ROOT / ".github/ci-external-macos/simulate_late_release.py").exists())
        codemagic = yaml.load((ROOT / "codemagic.yaml").read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(set(codemagic["workflows"]), {"eink-macos"})
        circle = yaml.load((ROOT / ".circleci/config.yml").read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(circle["parameters"]["external_macos"]["default"], "false")
        filters = circle["workflows"]["external-macos"]["jobs"][0]["macos-release"]["filters"]
        self.assertEqual(filters["branches"], {"ignore": "/.*/"})
        self.assertIn("only", filters["tags"])

    def test_shared_contract_is_required_before_wasm_and_release(self):
        contract = yaml.load((ROOT / ".github/workflows/ci-contract.yml").read_text(), Loader=yaml.BaseLoader)
        self.assertIn("workflow_call", contract["on"])
        self.assertEqual(contract["on"]["push"]["branches-ignore"], ["main", "release/**"])
        self.assertNotIn("pull_request", contract["on"])
        self.assertEqual(self.jobs["ci-config"]["uses"], "./.github/workflows/ci-contract.yml")
        self.assertIn("ci-config", self.jobs["wasm"]["needs"])
        self.assertIn("wasm", self.jobs["Upload"]["needs"])
        self.assertIn("wasm", str(self.jobs["deploy-wasm"]["needs"]))
        self.assertEqual(self.workflow["name"], "Build & Release")
        commands = "\n".join(step.get("run", "") for step in contract["jobs"]["checks"]["steps"])
        wasm_commands = "\n".join(step.get("run", "") for step in self.jobs["wasm"]["steps"])
        for script in ("test_stage.py", "test_gcrypt_port.py", "test_package.py", "test-release-assets.py",
                       "test-ci-contract.py", "test-macos-retry-plan.py", "unittest discover -s .github/ci-external-macos"):
            self.assertIn(script, commands)
            self.assertNotIn(script, wasm_commands)

    def test_performance_benchmark_runs_on_release_or_explicit_request(self):
        self.assertEqual(self.workflow["on"]["workflow_dispatch"]["inputs"]["compare_boot_timing"]["default"], "false")
        steps = self.jobs["wasm"]["steps"]
        compare = next(s for s in steps if s.get("name") == "Compare X4 Pro boot clock pacing")
        upload = next(s for s in steps if s.get("name") == "Upload X4 Pro boot timing comparison")
        for step in (compare, upload):
            self.assertIn("github.ref_type == 'tag'", step["if"])
            self.assertIn("inputs.compare_boot_timing", step["if"])
        self.assertTrue(any(s.get("name") == "Test CrossPoint firmware on all emulator profiles" and "if" not in s for s in steps))

    def test_macos_python_is_explicit_and_pinned(self):
        for name in ("macos-qemu", "macos-cli", "macos-desktop"):
            steps = self.jobs[name]["steps"]
            python = [s for s in steps if s.get("uses", "").startswith("actions/setup-python@")]
            self.assertEqual(len(python), 1)
            self.assertEqual(python[0]["with"]["python-version"], "3.15.3")
        external = (ROOT / ".github/ci-external-macos/build.sh").read_text()
        self.assertLess(external.index("setup_python "), external.index("start_stage qemu"))
        setup = (ROOT / ".github/ci-external-macos/python_setup.sh").read_text()
        self.assertIn("version=3.15.3", setup)
        self.assertIn("shasum -a 256 -c", setup)
        self.assertIn("ssl.CERT_REQUIRED", setup)
        qemu = (ROOT / "scripts/ci/macos-universal/build-qemu.sh").read_text()
        self.assertIn('--python="$python"', qemu)
        self.assertLess(qemu.index("import ssl"), qemu.index("vcpkg_revision="))

    def test_macos_universal_verification_shared_and_early(self):
        external = (ROOT / ".github/ci-external-macos/build.sh").read_text()
        stage = (ROOT / "scripts/ci/macos-universal/stage.py").read_text()
        preflight = (ROOT / "scripts/ci/macos-universal/test_lipo.sh").read_text()
        command = 'python3 ../../scripts/ci/macos-universal/stage.py --verify-universal "$binary"'
        self.assertIn(command, external)
        self.assertIn(command, self.raw)
        for script in (external, stage, self.raw):
            self.assertNotIn("-verify_arch", script)
        self.assertLess(external.index("test_lipo.sh"), external.index("start_stage qemu"))
        self.assertIn('output("lipo", "-archs", str(path))', stage)
        self.assertIn('verify_universal(destination)', stage)
        self.assertIn('--verify-universal', preflight)

    def test_apt_refresh_is_bounded_and_shared(self):
        for job, step in (("desktop", "Install build libraries (Linux)"),
                          ("wasm", "Install host build tools")):
            run = next(s["run"] for s in self.jobs[job]["steps"] if s.get("name") == step)
            self.assertIn(".github/workflows/scripts/apt-install.sh", run)
        helper = (ROOT / ".github/workflows/scripts/apt-install.sh").read_text()
        self.assertIn("--error-on=any update", helper)
        self.assertIn("Acquire::Retries=3", helper)
        self.assertIn("Acquire::ForceIPv4=true", helper)
        self.assertNotIn("AllowUnauthenticated", helper)
        self.assertNotIn("trusted=yes", helper)

    def test_action_and_toolchain_versions_pinned(self):
        for job in self.jobs.values():
            for step in job.get("steps", []):
                action = step.get("uses", "")
                if not action:
                    continue
                self.assertRegex(action, r"^[^@]+@[0-9a-f]{40}$")
                if action.startswith("actions/setup-node@"):
                    self.assertEqual(step["with"]["node-version"], "${{ env.NODE_VERSION }}")
                if action.startswith("dtolnay/rust-toolchain@"):
                    self.assertEqual(step["with"]["toolchain"], "${{ env.RUST_TOOLCHAIN }}")


if __name__ == "__main__":
    unittest.main()

