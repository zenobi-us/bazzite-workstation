#!/usr/bin/env python3
"""Plan GHCR version retention for the scheduled workflow; deletion is opt-in.

Untagged and auxiliary versions stay protected because GHCR versions can be
manifest dependencies or signing material, not independent image snapshots.
"""

import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


BUILD_TAG = re.compile(r"(?:latest\.)?\d{8}\Z")
MANIFEST_TYPES = (
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--delete", action="store_true", help="Apply the plan (default: dry run)")
    parser.add_argument("--report", type=Path, default=Path("prune-report.json"))
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[2]
    images = json.loads(subprocess.check_output([str(root / ".mise/tasks/repo/matrix-image")]))
    if args.package not in {image["id"] for image in images}:
        parser.error("--package must name an image in the repository image matrix")
    token = os.environ.get("GH_TOKEN")
    if not token:
        parser.error("Set GH_TOKEN to a token with access to the image package")

    client = Registry(args.owner, args.package, token)
    versions = client.versions()
    # Complete every read before allowing the first deletion. Missing manifests,
    # unsupported formats, or incomplete API responses must stop the run.
    manifests = {version["name"]: client.manifest(version["name"]) for version in versions}
    reasons = plan_retention(versions, manifests, datetime.now(timezone.utc))
    report = {
        "package": f"ghcr.io/{args.owner.lower()}/{args.package}",
        "dry_run": not args.delete,
        "versions": [
            {"id": version["id"], "digest": version["name"],
             "created_at": version["created_at"], "tags": tags(version),
             "action": "keep" if reasons[version["name"]] else "delete",
             "reasons": sorted(reasons[version["name"]])}
            for version in versions
        ],
        "deleted_ids": [],
    }
    save_report(args.report, report)
    write_summary(report)

    if args.delete:
        if snapshot(client.versions()) != snapshot(versions):
            raise RuntimeError("Package changed during planning; no versions were deleted. Run again.")
        for version in versions:
            if reasons[version["name"]]:
                continue
            current = client.api(f"{client.package_path}/versions/{version['id']}")
            if snapshot([current]) != snapshot([version]):
                raise RuntimeError("A deletion candidate changed; remaining deletions stopped. Run again.")
            client.api(f"{client.package_path}/versions/{version['id']}", method="DELETE")
            report["deleted_ids"].append(version["id"])
            save_report(args.report, report)
            print(f"Deleted version {version['id']} ({version['name']})", flush=True)
    print(f"Retained {sum(bool(value) for value in reasons.values())}/{len(versions)} versions; "
          f"{'deleted' if args.delete else 'would delete'} "
          f"{sum(not value for value in reasons.values())}.")


def plan_retention(versions, manifests, now):
    """Return digest -> retention reasons; empty reasons mean a deletion candidate.

    The current UTC day/month/year counts toward each tier. Only image snapshots
    compete for time buckets. The union of tiers and safety protections survives.
    """
    now = now.astimezone(timezone.utc)
    reasons = {version["name"]: set() for version in versions}
    buckets = set()
    ordered = sorted(versions, key=lambda version: (timestamp(version["created_at"]), version["id"]), reverse=True)
    for version in ordered:
        digest = version["name"]
        manifest = manifests[digest]
        version_tags = tags(version)
        created = timestamp(version["created_at"])
        if max(created, timestamp(version["updated_at"])) >= now - timedelta(hours=48):
            reasons[digest].add("48-hour safety window")
        if not version_tags:
            reasons[digest].add("untagged manifest")
        protected = [tag for tag in version_tags if not BUILD_TAG.fullmatch(tag)]
        if protected:
            reasons[digest].add("protected tags: " + ", ".join(protected))
        if manifest.get("subject") or manifest.get("artifactType"):
            reasons[digest].add("signature, attestation, or auxiliary artifact")
            continue
        if not any(tag == "latest" or BUILD_TAG.fullmatch(tag) for tag in version_tags):
            continue
        age_days = (now.date() - created.date()).days
        age_months = (now.year - created.year) * 12 + now.month - created.month
        periods = (
            (0 <= age_days < 30, "daily", created.strftime("%Y-%m-%d")),
            (0 <= age_months < 12, "monthly", created.strftime("%Y-%m")),
            (0 <= now.year - created.year < 5, "yearly", created.strftime("%Y")),
        )
        for eligible, tier, period in periods:
            key = (tier, period)
            if eligible and key not in buckets:
                buckets.add(key)
                reasons[digest].add(f"{tier}: {period}")

    # Retained indexes and artifact subjects can reference versions that otherwise
    # lose their time bucket. Follow references transitively, including nested indexes.
    pending = [digest for digest, why in reasons.items() if why]
    visited = set()
    while pending:
        digest = pending.pop()
        if digest in visited:
            continue
        visited.add(digest)
        manifest = manifests[digest]
        dependencies = list(manifest.get("manifests", []))
        if manifest.get("subject"):
            dependencies.append(manifest["subject"])
        for descriptor in dependencies:
            dependency = descriptor["digest"]
            if dependency not in reasons:
                raise RuntimeError("A retained manifest references a version absent from the package inventory")
            reasons[dependency].add(f"manifest dependency of {digest}")
            pending.append(dependency)
    return reasons


def tags(version):
    return version["metadata"]["container"]["tags"]


def timestamp(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Package timestamps must include a timezone")
    return result.astimezone(timezone.utc)


def snapshot(versions):
    return sorted((version["id"], version["name"], version["created_at"],
                   version["updated_at"], tuple(sorted(tags(version)))) for version in versions)


def save_report(path, report):
    path.write_text(json.dumps(report, indent=2) + "\n")


def write_summary(report):
    kept = [version for version in report["versions"] if version["action"] == "keep"]
    deleted = [version for version in report["versions"] if version["action"] == "delete"]
    lines = [f"## {report['package']}", "",
             f"Mode: **{'dry run' if report['dry_run'] else 'delete'}**. "
             f"Retain {len(kept)}; deletion candidates: {len(deleted)}.", "",
             "The report artifact contains the full plan and successfully deleted IDs.", ""]
    for title, entries in (("Retained versions", kept), ("Proposed deletions", deleted)):
        lines.extend([f"### {title}", "", "| Version | Tags | Reasons |",
                      "| --- | --- | --- |"])
        for entry in entries[:200]:
            lines.append(f"| {entry['id']} | {', '.join(entry['tags']) or '(untagged)'} | "
                         f"{'; '.join(entry['reasons']) or 'outside retention policy'} |")
        if len(entries) > 200:
            lines.append("\nShowing the first 200 entries; see the report artifact for all versions.")
        lines.append("")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as output:
            output.write("\n".join(lines) + "\n")


class Registry:
    def __init__(self, owner, package, token):
        self.owner = owner.lower()
        self.package = package
        self.token = token
        self.registry_token = None
        self.token_deadline = 0
        owner_type = self.api(f"/users/{quote(owner, safe='')}")["type"]
        if owner_type not in ("User", "Organization"):
            raise RuntimeError("Package owner must be a GitHub user or organization")
        prefix = "orgs" if owner_type == "Organization" else "users"
        self.package_path = f"/{prefix}/{quote(owner, safe='')}/packages/container/{quote(package, safe='')}"

    def api(self, path, method="GET"):
        return request_json("https://api.github.com" + path, {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }, method)

    def versions(self):
        versions = []
        page = 1
        while True:
            batch = self.api(f"{self.package_path}/versions?per_page=100&page={page}&state=active")
            if not isinstance(batch, list):
                raise RuntimeError("Expected a complete list of package versions")
            versions.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        if len({version["name"] for version in versions}) != len(versions):
            raise RuntimeError("Package inventory changed during pagination; run again")
        return versions

    def manifest(self, digest):
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise ValueError("Expected a sha256 package version digest")
        if time.monotonic() >= self.token_deadline:
            actor = os.environ.get("GITHUB_ACTOR", self.owner)
            credentials = base64.b64encode(f"{actor}:{self.token}".encode()).decode()
            query = urlencode({"service": "ghcr.io", "scope": f"repository:{self.owner}/{self.package}:pull"})
            result = request_json(f"https://ghcr.io/token?{query}", {"Authorization": f"Basic {credentials}"})
            self.registry_token = result["token"]
            self.token_deadline = time.monotonic() + min(result.get("expires_in", 300), 300) * 0.8
        request = Request(f"https://ghcr.io/v2/{self.owner}/{self.package}/manifests/{digest}", headers={
            "Authorization": f"Bearer {self.registry_token}", "Accept": ", ".join(MANIFEST_TYPES),
        })
        with urlopen(request, timeout=60) as response:
            data = response.read()
        if "sha256:" + hashlib.sha256(data).hexdigest() != digest:
            raise RuntimeError("Registry manifest digest does not match the package version")
        manifest = json.loads(data)
        if manifest.get("schemaVersion") != 2 or manifest.get("mediaType") not in MANIFEST_TYPES:
            raise RuntimeError("Unsupported manifest format; no versions were deleted")
        return manifest


def request_json(url, headers, method="GET"):
    request = Request(url, headers={"User-Agent": "bazzite-workstation-ghcr-retention", **headers}, method=method)
    with urlopen(request, timeout=60) as response:
        if response.status == 204:
            return None
        return json.load(response)


if __name__ == "__main__":
    main()
