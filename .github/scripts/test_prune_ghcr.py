"""Behavior checks for time buckets, version-level protection, and manifest safety."""

from contextlib import redirect_stdout
from datetime import datetime, timezone
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("prune_ghcr", Path(__file__).with_name("prune-ghcr.py"))
prune = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prune)
NOW = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)


def version(number, created, version_tags=None, updated=None):
    return {
        "id": number, "name": f"sha256:{number:064x}",
        "created_at": created, "updated_at": updated or created,
        "metadata": {"container": {"tags": version_tags if version_tags is not None else [created[:10].replace('-', '')]}},
    }


def manifest():
    return {"schemaVersion": 2, "mediaType": prune.MANIFEST_TYPES[0]}


def plan(versions, overrides=None, now=NOW):
    manifests = {entry["name"]: manifest() for entry in versions}
    manifests.update(overrides or {})
    return prune.plan_retention(versions, manifests, now)


class RetentionTests(unittest.TestCase):
    def test_each_tier_keeps_newest_snapshot_and_the_union_is_deduplicated(self):
        versions = [
            version(1, "2026-11-20T01:00:00Z"),
            version(2, "2026-11-20T02:00:00Z"),
            version(3, "2026-10-01T00:00:00Z"),
            version(4, "2026-10-31T00:00:00Z"),
            version(5, "2025-01-01T00:00:00Z"),
            version(6, "2025-12-31T00:00:00Z"),
        ]
        result = plan(versions)
        self.assertEqual({entry["id"] for entry in versions if result[entry["name"]]}, {2, 4, 6})

    def test_current_period_counts_and_calendar_boundaries_use_utc(self):
        versions = [
            version(1, "2026-11-04T00:00:00Z"),  # 29 days
            version(2, "2026-11-03T00:00:00Z"),  # 30 days
            version(3, "2026-01-01T00:00:00Z"),  # 11 months
            version(4, "2025-12-31T23:59:59Z"),  # 12 months; yearly only
            version(5, "2022-01-01T00:00:00Z"),  # fourth previous year
            version(6, "2021-12-31T23:59:59Z"),  # fifth previous year
            version(7, "2026-11-21T00:30:00+02:00"),
            version(8, "2026-11-20T23:00:00Z"),
        ]
        result = plan(versions)
        self.assertTrue(result[versions[0]["name"]])
        self.assertFalse(result[versions[1]["name"]])
        self.assertTrue(result[versions[2]["name"]])
        self.assertTrue(result[versions[3]["name"]])
        self.assertTrue(result[versions[4]["name"]])
        self.assertFalse(result[versions[5]["name"]])
        self.assertFalse(result[versions[6]["name"]])
        self.assertTrue(result[versions[7]["name"]])

    def test_leap_day_and_year_transition(self):
        versions = [version(1, "2024-02-29T01:00:00Z"), version(2, "2024-02-29T02:00:00Z")]
        result = plan(versions, now=datetime(2024, 3, 3, tzinfo=timezone.utc))
        self.assertFalse(result[versions[0]["name"]])
        self.assertTrue(result[versions[1]["name"]])
        result = plan([version(3, "2025-12-31T23:00:00Z")], now=datetime(2026, 1, 1, tzinfo=timezone.utc))
        self.assertTrue(next(iter(result.values())))

    def test_any_protected_tag_keeps_the_whole_version(self):
        versions = [
            version(1, "2020-01-01T00:00:00Z", ["20200101", "latest"]),
            version(2, "2020-01-01T00:00:00Z", ["latest.20200101", "release-1"]),
            version(3, "2020-01-01T00:00:00Z", ["20200101"]),
            version(4, "2020-01-01T00:00:00Z", []),
            version(5, "2020-01-01T00:00:00Z", ["sha256-abc.sig"]),
            version(6, "2020-01-01T00:00:00Z", ["20200101"], updated="2026-12-02T00:00:00Z"),
        ]
        result = plan(versions)
        self.assertEqual({entry["id"] for entry in versions if result[entry["name"]]}, {1, 2, 4, 5, 6})

    def test_48_hour_boundary_and_newest_tie_breaker(self):
        versions = [
            version(1, "2026-12-01T12:00:00Z"),
            version(2, "2026-12-01T11:59:59Z"),
            version(3, "2026-12-01T13:00:00Z"),
            version(4, "2026-11-20T00:00:00Z"),
            version(5, "2026-11-20T00:00:00Z"),
        ]
        result = plan(versions)
        self.assertTrue(result[versions[0]["name"]])
        self.assertFalse(result[versions[1]["name"]])
        self.assertFalse(result[versions[3]["name"]])
        self.assertTrue(result[versions[4]["name"]])

    def test_nested_indexes_and_attestation_subjects_protect_dependencies(self):
        versions = [version(number, "2020-01-01T00:00:00Z") for number in range(1, 6)]
        versions[0]["metadata"]["container"]["tags"] = ["latest"]
        index = {**manifest(), "mediaType": prune.MANIFEST_TYPES[1], "manifests": [{"digest": versions[1]["name"]}]}
        nested = {**index, "manifests": [{"digest": versions[2]["name"]}]}
        attestation = {**manifest(), "artifactType": "application/vnd.in-toto+json", "subject": {"digest": versions[2]["name"]}}
        result = plan(versions, {versions[0]["name"]: index, versions[1]["name"]: nested, versions[3]["name"]: attestation})
        self.assertEqual({entry["id"] for entry in versions if result[entry["name"]]}, {1, 2, 3, 4})

    def test_missing_manifest_dependency_stops_planning(self):
        entry = version(1, "2020-01-01T00:00:00Z", ["latest"])
        with self.assertRaises(RuntimeError):
            plan([entry], {entry["name"]: {**manifest(), "manifests": [{"digest": "missing"}]}})


class CommandTests(unittest.TestCase):
    def run_command(self, delete=False, changed_inventory=False, changed_candidate=False):
        entries = [version(1, "2020-01-01T00:00:00Z"), version(2, "2020-01-02T00:00:00Z", ["latest"])]
        remaining = {entry["id"]: entry for entry in entries}
        reads = 0

        class PackageFixture:
            def __init__(self, *args):
                self.package_path = "/orgs/example/packages/container/bazzite-nvidia"

            def versions(self):
                nonlocal reads
                reads += 1
                return entries + ([version(3, "2026-12-03T00:00:00Z")] if changed_inventory and reads > 1 else [])

            def manifest(self, digest):
                return manifest()

            def api(self, path, method="GET"):
                number = int(path.rsplit("/", 1)[1])
                if method == "DELETE":
                    del remaining[number]
                elif changed_candidate:
                    return {**remaining[number], "updated_at": "2026-12-03T00:00:00Z"}
                else:
                    return remaining[number]

        with tempfile.TemporaryDirectory() as directory:
            report_path = Path(directory) / "report.json"
            arguments = ["prune-ghcr.py", "--owner", "example", "--package", "bazzite-nvidia", "--report", str(report_path)]
            if delete:
                arguments.append("--delete")
            with patch.object(prune, "Registry", PackageFixture), patch("sys.argv", arguments), patch.dict("os.environ", {"GH_TOKEN": "fixture-token"}), redirect_stdout(io.StringIO()):
                if changed_inventory or changed_candidate:
                    with self.assertRaises(RuntimeError):
                        prune.main()
                else:
                    prune.main()
            return remaining, json.loads(report_path.read_text())

    def test_default_dry_run_reports_deletions_without_changing_registry(self):
        remaining, report = self.run_command()
        self.assertEqual(set(remaining), {1, 2})
        self.assertEqual([(entry["id"], entry["action"]) for entry in report["versions"]], [(1, "delete"), (2, "keep")])
        self.assertEqual(report["deleted_ids"], [])

    def test_delete_mode_removes_only_unretained_versions(self):
        remaining, report = self.run_command(delete=True)
        self.assertEqual(set(remaining), {2})
        self.assertEqual(report["deleted_ids"], [1])

    def test_inventory_change_prevents_deletion(self):
        remaining, report = self.run_command(delete=True, changed_inventory=True)
        self.assertEqual(set(remaining), {1, 2})
        self.assertEqual(report["deleted_ids"], [])

    def test_retagged_candidate_prevents_deletion(self):
        remaining, report = self.run_command(delete=True, changed_candidate=True)
        self.assertEqual(set(remaining), {1, 2})
        self.assertEqual(report["deleted_ids"], [])


if __name__ == "__main__":
    unittest.main()
