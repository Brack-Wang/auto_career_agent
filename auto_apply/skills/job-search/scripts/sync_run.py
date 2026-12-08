#!/usr/bin/env python3
"""Offline, fail-closed discovery coordination. No crawling or application writes."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


class CoordinationError(ValueError):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CoordinationError(f"Cannot read valid JSON: {path}: {exc}") from exc


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(canonical(value) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def identifier(value, name):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", value):
        raise CoordinationError(f"Invalid {name}; use 1-80 safe ASCII identifier characters")
    return value


def nonempty(value, name):
    if not isinstance(value, str) or not value.strip():
        raise CoordinationError(f"{name} must be a nonempty string")
    return value.strip()


def url(value):
    value = nonempty(value, "URL")
    try:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
            raise ValueError("Expected absolute HTTP(S) URL without credentials")
        host = parts.hostname.lower()
        port = parts.port
        if port and not (parts.scheme == "https" and port == 443 or parts.scheme == "http" and port == 80):
            host += f":{port}"
        tracking = {"trk", "trackingid", "gh_src", "lever-source"}
        query = sorted((key, val) for key, val in parse_qsl(parts.query, keep_blank_values=True)
                       if not key.lower().startswith("utm_") and key.lower() not in tracking)
        return urlunsplit((parts.scheme, host, parts.path.rstrip("/") or "/", urlencode(query), ""))
    except ValueError as exc:
        raise CoordinationError(f"Invalid URL: {value}") from exc


def linkedin(value):
    host = urlsplit(value).hostname or ""
    return host == "linkedin.com" or host.endswith(".linkedin.com")


def validate_shard(shard, run_id):
    if not isinstance(shard, dict) or set(shard) != {"schema_version", "run_id", "shard_id", "agent_id", "observations"}:
        raise CoordinationError("Shard requires exactly schema_version, run_id, shard_id, agent_id, observations")
    if type(shard["schema_version"]) is not int or shard["schema_version"] != 1 or shard["run_id"] != run_id:
        raise CoordinationError("Wrong schema version or run ID")
    identifier(shard["agent_id"], "agent_id")
    identifier(shard["shard_id"], "shard_id")
    if not isinstance(shard["observations"], list):
        raise CoordinationError("observations must be an array")
    allowed = {"observation_id", "employer", "official_req_id", "official_url", "linkedin_job_url",
               "post_url", "title", "observed_at", "evidence", "sources", "notes"}
    seen = set()
    for item in shard["observations"]:
        if not isinstance(item, dict) or not {"observation_id", "employer", "evidence", "sources"} <= set(item) or set(item) - allowed:
            raise CoordinationError("Unexpected or missing observation field; status and eligibility upgrades are forbidden")
        oid = identifier(item["observation_id"], "observation_id")
        if oid in seen:
            raise CoordinationError("Duplicate observation_id within shard")
        seen.add(oid)
        for name in ("employer", "evidence", "title", "observed_at", "notes", "official_req_id"):
            if name in item:
                nonempty(item[name], name)
        for name in ("official_url", "linkedin_job_url", "post_url"):
            if name in item:
                normalized = url(item[name])
                if name == "official_url" and linkedin(normalized):
                    raise CoordinationError("A LinkedIn URL cannot be asserted as official_url")
                if name != "official_url" and not linkedin(normalized):
                    raise CoordinationError(f"{name} must be a LinkedIn URL")
        if "official_req_id" in item and "official_url" not in item:
            raise CoordinationError("official_req_id needs an observed official_url")
        if not any(name in item for name in ("official_url", "linkedin_job_url", "post_url")):
            raise CoordinationError("Observation needs an official or LinkedIn identity URL; title alone is insufficient")
        if not isinstance(item["sources"], list) or not item["sources"]:
            raise CoordinationError("sources must be a nonempty array")
        for source in item["sources"]:
            if not isinstance(source, dict) or not {"url", "kind"} <= set(source) or set(source) - {"url", "kind", "observed_at", "text"}:
                raise CoordinationError("Source requires url and kind, optionally observed_at and text")
            url(source["url"])
            if source["kind"] not in {"official_job", "official_team", "linkedin_job", "linkedin_post", "github", "yc", "other"}:
                raise CoordinationError("Unsupported source kind")
            for name in ("observed_at", "text"):
                if name in source:
                    nonempty(source[name], name)
        identity_urls = {url(item[name]) for name in ("official_url", "linkedin_job_url", "post_url") if name in item}
        source_urls = {url(source["url"]) for source in item["sources"]}
        if not identity_urls <= source_urls:
            raise CoordinationError("Every identity URL must also appear in sources")
    return shard


def identity(item):
    employer = " ".join(item["employer"].casefold().split())
    if "official_req_id" in item:
        return {"kind": "official_req", "employer": employer, "req_id": item["official_req_id"].strip()}
    if "official_url" in item:
        return {"kind": "official_url", "employer": employer, "url": url(item["official_url"])}
    name = "linkedin_job_url" if "linkedin_job_url" in item else "post_url"
    return {"kind": "linkedin_lead", "employer": employer, "url": url(item[name])}


def merge_all(run_id, shards):
    records = {}
    accepted = {}
    for key, shard in sorted(shards.items()):
        accepted[key] = digest(shard)
        for item in shard["observations"]:
            ident = identity(item)
            record_id = ident["kind"] + ":" + digest(ident)
            record = records.setdefault(record_id, {"record_id": record_id, "identity": ident,
                                                    "discovery_only": True, "observations": [], "sources": []})
            record["observations"].append({"agent_id": shard["agent_id"], "shard_id": shard["shard_id"], **item})
            for source in item["sources"]:
                provenance = {"agent_id": shard["agent_id"], "shard_id": shard["shard_id"],
                              "observation_id": item["observation_id"], **source}
                if provenance not in record["sources"]:
                    record["sources"].append(provenance)
    conflicts = []
    official_urls = {}
    for key, record in sorted(records.items()):
        for field in ("title", "official_url"):
            values = sorted({url(item[field]) if field == "official_url" else item[field].strip()
                             for item in record["observations"] if field in item})
            if len(values) > 1:
                conflicts.append({"kind": "field_disagreement", "record_id": key, "field": field, "values": values})
        for item in record["observations"]:
            if "official_url" in item:
                official_urls.setdefault(url(item["official_url"]), set()).add(key)
    for observed_url, keys in sorted(official_urls.items()):
        if len(keys) > 1:
            conflicts.append({"kind": "official_url_multiple_identities", "url": observed_url,
                              "record_ids": sorted(keys), "resolution": "Coordinator must reconcile; no automatic promotion or collapse"})
    return {"schema_version": 1, "run_id": run_id, "discovery_only": True,
            "accepted_shards": accepted, "records": [records[key] for key in sorted(records)], "conflicts": conflicts}


def shard_key(shard):
    # JSON pair avoids collisions between identifiers containing separator characters.
    return json.dumps([shard["agent_id"], shard["shard_id"]], separators=(",", ":"))


def run_path(root, run_id):
    return root / "runs" / identifier(run_id, "run_id")


def load_run(root, run_id, allow_pending=False):
    folder = run_path(root, run_id)
    manifest = read_json(folder / "manifest.json")
    if not isinstance(manifest, dict) or manifest.get("run_id") != run_id or manifest.get("status") not in {"running", "complete", "released"}:
        raise CoordinationError("Invalid run manifest")
    old = read_json(folder / "merged.json")
    if not isinstance(old, dict) or old.get("schema_version") != 1 or old.get("run_id") != run_id or not isinstance(old.get("accepted_shards"), dict):
        raise CoordinationError("Invalid merged state")
    shards = {}
    for path in sorted((folder / "shards").glob("*.json")):
        shard = validate_shard(read_json(path), run_id)
        key = shard_key(shard)
        if path.stem != digest([shard["agent_id"], shard["shard_id"]]):
            raise CoordinationError("Shard filename does not match immutable agent/shard identity")
        if key in shards:
            raise CoordinationError("Duplicate archive identity")
        shards[key] = shard
    for key, value in old["accepted_shards"].items():
        if key not in shards or digest(shards[key]) != value:
            raise CoordinationError("An accepted shard was removed or changed; stop and reconcile")
    pending = set(shards) - set(old["accepted_shards"])
    if pending and not allow_pending:
        raise CoordinationError("Incomplete earlier merge; inspect and explicitly resume first")
    expected = merge_all(run_id, {key: shards[key] for key in old["accepted_shards"]})
    if old != expected:
        raise CoordinationError("Merged output differs from immutable accepted evidence; stop and reconcile")
    return manifest, old, shards


def reject_symlinks(root):
    if root.is_symlink():
        raise CoordinationError("The state directory cannot be a symlink")
    if root.exists() and not root.is_dir():
        raise CoordinationError("State directory is not a directory")
    if root.exists():
        for path in root.rglob("*"):
            if path.is_symlink():
                raise CoordinationError("Symlinks are not supported inside coordination state")


@contextlib.contextmanager
def mutation_guard(root):
    reject_symlinks(root)
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".guard.lock").open("a+b") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        reject_symlinks(root)
        yield


def check_owner(root, run_id, token):
    owner = read_json(root / ".run-lock" / "owner.json")
    if owner.get("run_id") != run_id or not secrets.compare_digest(str(owner.get("token", "")), token):
        raise CoordinationError("Lock does not belong to this run/token")
    return owner


def snapshot(root):
    entries = []
    if root.exists():
        for path in sorted(root.rglob("*")):
            if path.is_symlink():
                raise CoordinationError("Symlinks are not supported in coordination state")
            if path.name == ".guard.lock":
                continue
            if path.is_file():
                entries.append([str(path.relative_to(root)), hashlib.sha256(path.read_bytes()).hexdigest()])
            elif path.is_dir():
                entries.append([str(path.relative_to(root)) + "/", "directory"])
    return digest(entries)


def inspect_state(root):
    reject_symlinks(root)
    before = snapshot(root)
    report = {"state_dir": str(root), "inspected_digest": before, "lock": None, "runs": [], "errors": []}
    if (root / ".run-lock").exists():
        try:
            owner = read_json(root / ".run-lock" / "owner.json")
            report["lock"] = {key: value for key, value in owner.items() if key != "token"}
        except CoordinationError as exc:
            report["errors"].append(str(exc))
    for folder in sorted((root / "runs").glob("*")):
        if folder.is_dir():
            try:
                manifest, old, shards = load_run(root, folder.name, allow_pending=True)
                report["runs"].append({"run_id": folder.name, "status": manifest["status"],
                                       "accepted_shards": len(old["accepted_shards"]), "archived_shards": len(shards),
                                       "pending_shards": sorted(set(shards) - set(old["accepted_shards"])),
                                       "records": len(old["records"]), "conflicts": len(old["conflicts"])})
            except CoordinationError as exc:
                report["errors"].append(str(exc))
    if snapshot(root) != before:
        raise CoordinationError("State changed during inspection; inspect again")
    return report


def execute(args):
    root = Path(args.state_dir).expanduser().absolute()
    if args.command == "inspect":
        return inspect_state(root)
    run_id = identifier(args.run_id, "run_id")
    with mutation_guard(root):
        folder = run_path(root, run_id)
        lock = root / ".run-lock"
        if args.command == "init-run":
            identifier(args.owner, "owner")
            allowed_agents = sorted(set(identifier(value, "allowed-agent") for value in args.allowed_agent))
            if lock.exists():
                raise CoordinationError("Another run holds the lock. No timeout takeover; inspect before explicit resume")
            if folder.exists():
                raise CoordinationError("Run ID already exists; use a new ID or explicit resume")
            lock.mkdir()  # Atomic run ownership; never guessed stale from its age.
            owner = {"run_id": run_id, "owner": args.owner, "token": secrets.token_hex(24), "created_at": utcnow()}
            atomic_json(lock / "owner.json", owner)
            (folder / "shards").mkdir(parents=True)
            atomic_json(folder / "manifest.json", {"schema_version": 1, "run_id": run_id, "status": "running", "created_at": utcnow(),
                                                  "allowed_agents": allowed_agents})
            atomic_json(folder / "merged.json", merge_all(run_id, {}))
            return {**owner, "state_dir": str(root)}
        if args.command == "resume":
            identifier(args.owner, "owner")
            if not args.acknowledge_stopped:
                raise CoordinationError("Resume requires --acknowledge-stopped after stopping the prior coordinator")
            if snapshot(root) != args.inspected_digest:
                raise CoordinationError("State differs from the read-only inspection; inspect and reconcile again")
            previous = read_json(lock / "owner.json")
            if previous.get("run_id") != run_id:
                raise CoordinationError("Cannot resume a different run while its lock is held")
            manifest, old, shards = load_run(root, run_id, allow_pending=True)
            # Immutable archives are the recovery journal; keep every observed fact.
            atomic_json(folder / "merged.json", merge_all(run_id, shards))
            owner = {"run_id": run_id, "owner": args.owner, "token": secrets.token_hex(24), "created_at": utcnow(),
                     "resumed_from": {key: value for key, value in previous.items() if key != "token"},
                     "inspected_digest": args.inspected_digest}
            atomic_json(lock / "owner.json", owner)
            return {**owner, "run_status": manifest["status"], "recovered_shards": len(shards) - len(old["accepted_shards"])}
        check_owner(root, run_id, args.token)
        manifest, old, shards = load_run(root, run_id)
        if args.command == "merge":
            if manifest["status"] != "running":
                raise CoordinationError("Only a running run accepts shards")
            incoming = validate_shard(read_json(Path(args.shard)), run_id)
            key = shard_key(incoming)
            if incoming["agent_id"] != args.agent_id:
                raise CoordinationError("Shard agent_id differs from the assigned agent")
            if manifest.get("allowed_agents") and incoming["agent_id"] not in manifest["allowed_agents"]:
                raise CoordinationError("Shard agent_id is not registered for this run")
            if key in shards:
                if digest(shards[key]) != digest(incoming):
                    raise CoordinationError("Immutable shard conflict; submit a new shard_id instead of replacing evidence")
                return {"idempotent": True, "records": len(old["records"]), "conflicts": len(old["conflicts"])}
            updated = {**shards, key: incoming}
            merged = merge_all(run_id, updated)  # Validate and compute fully before any evidence write.
            archive = folder / "shards" / (digest([incoming["agent_id"], incoming["shard_id"]]) + ".json")
            atomic_json(archive, incoming)
            atomic_json(folder / "merged.json", merged)
            return {"idempotent": False, "records": len(merged["records"]), "conflicts": len(merged["conflicts"])}
        if args.command in {"complete", "release"}:
            if args.command == "complete" and manifest["status"] == "released":
                raise CoordinationError("A released incomplete run cannot be marked complete implicitly")
            manifest["status"] = "complete" if args.command == "complete" else ("complete" if manifest["status"] == "complete" else "released")
            manifest["closed_at"] = utcnow()
            atomic_json(folder / "manifest.json", manifest)
            # Atomic release retains the owner record and avoids an ownerless-lock crash window.
            closed_lock = folder / "closed-lock"
            if closed_lock.exists():
                raise CoordinationError("Closed lock archive already exists; inspect before reconciliation")
            os.rename(lock, closed_lock)
            return {"run_id": run_id, "status": manifest["status"], "retained_evidence": str(folder)}
        raise CoordinationError("Unsupported command")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for name in ("init-run", "inspect", "merge", "resume", "complete", "release"):
        sub = subs.add_parser(name)
        sub.add_argument("--state-dir", required=True)
        if name != "inspect":
            sub.add_argument("--run-id", required=True)
        if name in {"init-run", "resume"}:
            sub.add_argument("--owner", required=True)
        if name == "init-run":
            sub.add_argument("--allowed-agent", action="append", default=[])
        if name in {"merge", "complete", "release"}:
            sub.add_argument("--token", required=True)
        if name == "merge":
            sub.add_argument("--shard", required=True)
            sub.add_argument("--agent-id", required=True)
        if name == "resume":
            sub.add_argument("--inspected-digest", required=True)
            sub.add_argument("--acknowledge-stopped", action="store_true")
    try:
        print(json.dumps(execute(parser.parse_args(argv)), ensure_ascii=False, indent=2))
        return 0
    except (CoordinationError, OSError, TypeError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
