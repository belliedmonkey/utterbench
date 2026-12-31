"""Pure-Python schema, SHA-256 integrity, and license compliance verifier.

Validates:
- ``manifests/*.json`` against ``schemas/manifest.schema.json``
- ``results/runs/*/scorecard.json`` against ``schemas/scorecard.schema.json``
- ``results/summary/leaderboard.json`` envelope + every embedded scorecard entry
- SHA-256 digests and WAV readability for every bundled non-null ``audio_path``
- Hard Zero-GPL / Zero-AGPL / Zero-CC-BY-NC compliance across all license fields
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import wave
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from utterbench.report.scorecard import (
    DISQUALIFYING_FINDING_CODES,
    is_scorecard_disqualified,
    normalize_model_id,
)

BANNED_LICENSE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bAGPL(?:[-v._ ]?\d+(?:\.\d+)?)?\b", re.IGNORECASE),
    re.compile(r"\bGPL(?:[-v._ ]?\d+(?:\.\d+)?)?\b", re.IGNORECASE),
    re.compile(r"CC[- ]BY[- ]NC", re.IGNORECASE),
)

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def has_banned_license(license_text: str) -> str | None:
    """Return the matched banned license token if ``license_text`` violates policy, else None."""
    for pat in BANNED_LICENSE_PATTERNS:
        m = pat.search(license_text)
        if m is not None:
            return m.group(0)
    return None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _matches_json_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def validate_against_schema(
    instance: Any,
    schema: dict[str, Any],
    path: str = "$",
) -> list[str]:
    """Validate ``instance`` against the JSON Schema draft-2020-12 subset used in ``schemas/``."""
    errors: list[str] = []

    expected_type = schema.get("type")
    if expected_type is not None:
        allowed_types = [expected_type] if isinstance(expected_type, str) else list(expected_type)
        if not any(_matches_json_type(instance, t) for t in allowed_types):
            errors.append(
                f"{path}: expected type {allowed_types}, got {type(instance).__name__}"
            )
            return errors

    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}, got {instance!r}")

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: value {instance!r} not in allowed enum {schema['enum']!r}")

    if isinstance(instance, str) and "minLength" in schema:
        if len(instance) < int(schema["minLength"]):
            errors.append(
                f"{path}: string length {len(instance)} < minLength {schema['minLength']}"
            )

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: value {instance} < minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: value {instance} > maximum {schema['maximum']}")

    if isinstance(instance, dict):
        for req_key in schema.get("required", []):
            if req_key not in instance:
                errors.append(f"{path}: missing required key {req_key!r}")

        props: dict[str, Any] = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra_keys = sorted(set(instance.keys()) - set(props.keys()))
            for ek in extra_keys:
                errors.append(f"{path}: unexpected additional property {ek!r}")

        for key, subschema in props.items():
            if key in instance and isinstance(subschema, dict):
                errors.extend(validate_against_schema(instance[key], subschema, f"{path}.{key}"))

    if isinstance(instance, list) and "items" in schema and isinstance(schema["items"], dict):
        item_schema = schema["items"]
        for idx, item in enumerate(instance):
            errors.extend(validate_against_schema(item, item_schema, f"{path}[{idx}]"))

    return errors


def _verify_bundled_audio(
    *,
    audio_path_str: str,
    expected_sha256: Any,
    duration_sec: Any,
    repo_root: Path,
    context: str,
) -> list[str]:
    errors: list[str] = []
    rel_path = Path(audio_path_str)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        errors.append(f"{context}: audio_path must be a clean relative path, got {audio_path_str!r}")
        return errors

    root_resolved = repo_root.resolve()
    full_path = (root_resolved / rel_path).resolve()
    try:
        full_path.relative_to(root_resolved)
    except ValueError:
        errors.append(f"{context}: audio_path escapes repository root: {audio_path_str!r}")
        return errors

    if not full_path.is_file():
        errors.append(f"{context}: bundled audio file not found: {audio_path_str!r}")
        return errors

    if not isinstance(expected_sha256, str) or not _HEX64_RE.fullmatch(expected_sha256):
        errors.append(
            f"{context}: bundled audio_path {audio_path_str!r} requires a valid 64-hex sha256"
        )
    else:
        actual_sha = sha256_file(full_path)
        if actual_sha != expected_sha256:
            errors.append(
                f"{context}: sha256 mismatch for {audio_path_str!r}: "
                f"expected {expected_sha256}, got {actual_sha}"
            )

    if full_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(full_path), "rb") as wf:
                nchannels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                framerate = wf.getframerate()
                nframes = wf.getnframes()
            if nchannels < 1 or sampwidth != 2 or framerate <= 0 or nframes <= 0:
                errors.append(
                    f"{context}: invalid PCM16 WAV header in {audio_path_str!r} "
                    f"(ch={nchannels}, sw={sampwidth}, sr={framerate}, frames={nframes})"
                )
            elif isinstance(duration_sec, (int, float)) and not isinstance(duration_sec, bool):
                actual_dur = nframes / framerate
                if abs(actual_dur - float(duration_sec)) > 0.05:
                    errors.append(
                        f"{context}: WAV duration mismatch for {audio_path_str!r}: "
                        f"manifest={duration_sec}s, actual={actual_dur:.3f}s"
                    )
        except (wave.Error, OSError) as exc:
            errors.append(f"{context}: unreadable WAV file {audio_path_str!r}: {exc}")

    return errors


def validate_manifest_data(
    data: Any,
    *,
    manifest_name: str,
    repo_root: Path,
    manifest_schema: dict[str, Any],
) -> tuple[list[str], int]:
    """Validate a parsed manifest dictionary against schema, licenses, and bundled audio hashes."""
    errors = [f"{manifest_name}: {e}" for e in validate_against_schema(data, manifest_schema)]
    verified_audio = 0
    if not isinstance(data, dict):
        return errors, verified_audio

    lic = data.get("license")
    if isinstance(lic, str):
        if not lic.strip():
            errors.append(f"{manifest_name}: license must be non-empty")
        banned = has_banned_license(lic)
        if banned is not None:
            errors.append(f"{manifest_name}: banned license `{banned}` in `{lic}`")
        if data.get("redistribution_policy") == "bundled-cc0" and "cc0" not in lic.lower():
            errors.append(
                f"{manifest_name}: redistribution_policy is bundled-cc0 but license is `{lic}`"
            )

    for idx, src in enumerate(data.get("upstream_sources", [])):
        if not isinstance(src, dict):
            errors.append(f"{manifest_name}: upstream_sources[{idx}] must be an object")
            continue
        src_lic = src.get("license")
        if not isinstance(src_lic, str) or not src_lic.strip():
            errors.append(f"{manifest_name}: upstream_sources[{idx}] missing non-empty license")
        else:
            banned = has_banned_license(src_lic)
            if banned is not None:
                corpus = src.get("corpus", f"index-{idx}")
                errors.append(
                    f"{manifest_name}: upstream source `{corpus}` has banned license `{banned}` (`{src_lic}`)"
                )

    seen_ids: set[str] = set()
    for idx, item in enumerate(data.get("items", [])):
        if not isinstance(item, dict):
            continue
        item_id = item.get("id")
        ctx = f"{manifest_name}: items[{idx}] ({item_id})"
        if isinstance(item_id, str):
            if item_id in seen_ids:
                errors.append(f"{manifest_name}: duplicate item id {item_id!r}")
            seen_ids.add(item_id)

        if item.get("is_non_speech") is True and item.get("reference_text") != "":
            errors.append(f"{ctx}: non-speech probe must have empty reference_text")

        audio_path = item.get("audio_path")
        if audio_path is not None:
            if isinstance(audio_path, str):
                audio_errors = _verify_bundled_audio(
                    audio_path_str=audio_path,
                    expected_sha256=item.get("sha256"),
                    duration_sec=item.get("duration_sec"),
                    repo_root=repo_root,
                    context=ctx,
                )
                errors.extend(audio_errors)
                if not audio_errors:
                    verified_audio += 1

    return errors, verified_audio


def validate_scorecard_data(
    data: Any,
    *,
    scorecard_name: str,
    scorecard_schema: dict[str, Any],
) -> list[str]:
    """Validate a parsed scorecard dictionary against schema and zero-banned-license policy."""
    errors = [f"{scorecard_name}: {e}" for e in validate_against_schema(data, scorecard_schema)]
    if not isinstance(data, dict):
        return errors

    lic = data.get("license_tag")
    if isinstance(lic, str):
        if not lic.strip():
            errors.append(f"{scorecard_name}: license_tag must be non-empty")
        banned = has_banned_license(lic)
        if banned is not None:
            errors.append(f"{scorecard_name}: banned license `{banned}` in license_tag `{lic}`")

    m_sha = data.get("manifest_sha256")
    if isinstance(m_sha, str) and not _HEX64_RE.fullmatch(m_sha):
        errors.append(f"{scorecard_name}: manifest_sha256 must be a 64-char lowercase hex digest")

    # Anti-cheating served_model + Findings consistency checks.
    srv_status = data.get("served_model_status")
    srv_model = data.get("served_model")
    req_model = data.get("model_version")
    findings = data.get("findings")

    if srv_status == "confirmed":
        if not isinstance(srv_model, str) or not srv_model.strip():
            errors.append(
                f"{scorecard_name}: served_model_status='confirmed' requires a non-empty served_model"
            )
        elif (
            isinstance(req_model, str)
            and req_model.strip()
            and normalize_model_id(srv_model) != normalize_model_id(req_model)
        ):
            errors.append(
                f"{scorecard_name}: served_model_status='confirmed' conflicts with "
                f"model_version={req_model!r} vs served_model={srv_model!r}"
            )
    elif srv_status == "unconfirmed":
        if isinstance(srv_model, str) and srv_model.strip():
            errors.append(
                f"{scorecard_name}: served_model_status='unconfirmed' must have null/empty served_model"
            )
    elif srv_status == "mismatch":
        has_mismatch_finding = isinstance(findings, list) and any(
            isinstance(f, dict)
            and f.get("code") == "served_model_mismatch"
            and f.get("disqualifying") is True
            for f in findings
        )
        if not has_mismatch_finding:
            errors.append(
                f"{scorecard_name}: served_model_status='mismatch' requires a disqualifying "
                f"`served_model_mismatch` finding"
            )

    if isinstance(findings, list):
        for fidx, fobj in enumerate(findings):
            if not isinstance(fobj, dict):
                continue
            code = fobj.get("code")
            if code in DISQUALIFYING_FINDING_CODES and fobj.get("disqualifying") is not True:
                errors.append(
                    f"{scorecard_name}: findings[{fidx}] (`{code}`) must set disqualifying=true"
                )

    return errors


def validate_leaderboard_data(
    data: Any,
    *,
    leaderboard_name: str,
    scorecard_schema: dict[str, Any],
) -> list[str]:
    """Validate ``results/summary/leaderboard.json`` envelope and all embedded scorecard entries."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return [f"{leaderboard_name}: root must be an object"]

    if data.get("schema_version") != "0.1.0":
        errors.append(
            f"{leaderboard_name}: expected schema_version '0.1.0', got {data.get('schema_version')!r}"
        )
    if not isinstance(data.get("generated_at_utc"), str) or not data["generated_at_utc"].strip():
        errors.append(f"{leaderboard_name}: missing non-empty generated_at_utc")

    entry_count = data.get("entry_count")
    entries = data.get("entries")
    if not _matches_json_type(entry_count, "integer") or entry_count < 0:
        errors.append(f"{leaderboard_name}: entry_count must be a non-negative integer")
    if not isinstance(entries, list):
        errors.append(f"{leaderboard_name}: entries must be an array")
        return errors

    if isinstance(entry_count, int) and not isinstance(entry_count, bool) and entry_count != len(entries):
        errors.append(
            f"{leaderboard_name}: entry_count ({entry_count}) != len(entries) ({len(entries)})"
        )

    for idx, entry in enumerate(entries):
        entry_ctx = f"{leaderboard_name}.entries[{idx}]"
        errors.extend(
            validate_scorecard_data(
                entry,
                scorecard_name=entry_ctx,
                scorecard_schema=scorecard_schema,
            )
        )
        if isinstance(entry, dict) and is_scorecard_disqualified(entry):
            errors.append(
                f"{entry_ctx}: disqualified scorecard (`{entry.get('run_id', '?')}`) "
                f"must be quarantined in `findings_quarantine`, not ranked `entries`"
            )

    if "findings_quarantine" in data or "quarantined_count" in data:
        quarantined = data.get("findings_quarantine")
        q_count = data.get("quarantined_count")
        if not isinstance(quarantined, list):
            errors.append(f"{leaderboard_name}: findings_quarantine must be an array")
        else:
            if not _matches_json_type(q_count, "integer") or q_count != len(quarantined):
                errors.append(
                    f"{leaderboard_name}: quarantined_count ({q_count}) != len(findings_quarantine) ({len(quarantined)})"
                )
            for qidx, qentry in enumerate(quarantined):
                q_ctx = f"{leaderboard_name}.findings_quarantine[{qidx}]"
                errors.extend(
                    validate_scorecard_data(
                        qentry,
                        scorecard_name=q_ctx,
                        scorecard_schema=scorecard_schema,
                    )
                )
                if isinstance(qentry, dict) and not is_scorecard_disqualified(qentry):
                    errors.append(
                        f"{q_ctx}: clean scorecard without disqualifying finding should not be in `findings_quarantine`"
                    )
    return errors


@dataclass(frozen=True)
class VerificationReport:
    passed: bool
    checked_manifests: tuple[str, ...]
    checked_scorecards: tuple[str, ...]
    checked_leaderboards: tuple[str, ...]
    verified_audio_files: int
    errors: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["checked_manifests"] = list(self.checked_manifests)
        payload["checked_scorecards"] = list(self.checked_scorecards)
        payload["checked_leaderboards"] = list(self.checked_leaderboards)
        payload["errors"] = list(self.errors)
        return payload


def verify_repository(repo_root: Path) -> VerificationReport:
    """Validate all manifests, scorecards, leaderboard summaries, and bundled audio hashes."""
    root = repo_root.resolve()
    errors: list[str] = []
    checked_manifests: list[str] = []
    checked_scorecards: list[str] = []
    checked_leaderboards: list[str] = []
    verified_audio_files = 0

    manifest_schema_path = root / "schemas" / "manifest.schema.json"
    scorecard_schema_path = root / "schemas" / "scorecard.schema.json"
    if not manifest_schema_path.is_file():
        errors.append("schemas/manifest.schema.json is missing")
        manifest_schema: dict[str, Any] = {}
    else:
        manifest_schema = json.loads(manifest_schema_path.read_text(encoding="utf-8"))

    if not scorecard_schema_path.is_file():
        errors.append("schemas/scorecard.schema.json is missing")
        scorecard_schema: dict[str, Any] = {}
    else:
        scorecard_schema = json.loads(scorecard_schema_path.read_text(encoding="utf-8"))

    manifests_dir = root / "manifests"
    manifest_files = sorted(manifests_dir.glob("*.json")) if manifests_dir.is_dir() else []
    if not manifest_files:
        errors.append("manifests/: no manifest JSON files found")
    for mf in manifest_files:
        rel = mf.relative_to(root).as_posix()
        checked_manifests.append(rel)
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{rel}: invalid JSON: {exc}")
            continue
        mf_errors, audio_ok = validate_manifest_data(
            data,
            manifest_name=rel,
            repo_root=root,
            manifest_schema=manifest_schema,
        )
        errors.extend(mf_errors)
        verified_audio_files += audio_ok

    runs_dir = root / "results" / "runs"
    scorecard_files = sorted(runs_dir.glob("*/scorecard.json")) if runs_dir.is_dir() else []
    for sc in scorecard_files:
        rel = sc.relative_to(root).as_posix()
        checked_scorecards.append(rel)
        try:
            data = json.loads(sc.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{rel}: invalid JSON: {exc}")
            continue
        errors.extend(
            validate_scorecard_data(
                data,
                scorecard_name=rel,
                scorecard_schema=scorecard_schema,
            )
        )

    leaderboard_path = root / "results" / "summary" / "leaderboard.json"
    if leaderboard_path.is_file():
        rel = leaderboard_path.relative_to(root).as_posix()
        checked_leaderboards.append(rel)
        try:
            data = json.loads(leaderboard_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{rel}: invalid JSON: {exc}")
        else:
            errors.extend(
                validate_leaderboard_data(
                    data,
                    leaderboard_name=rel,
                    scorecard_schema=scorecard_schema,
                )
            )

    return VerificationReport(
        passed=len(errors) == 0,
        checked_manifests=tuple(checked_manifests),
        checked_scorecards=tuple(checked_scorecards),
        checked_leaderboards=tuple(checked_leaderboards),
        verified_audio_files=verified_audio_files,
        errors=tuple(errors),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify UtterBench manifests, scorecards, leaderboard, SHA-256 hashes, and licenses."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path.cwd(),
        help="Repository root directory (default: current working directory).",
    )
    args = parser.parse_args(argv)
    report = verify_repository(args.repo_root)
    print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    if not report.passed:
        print(f"[FAIL] {len(report.errors)} verification error(s) detected.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
