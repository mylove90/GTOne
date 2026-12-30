#!/usr/bin/env python3
"""Add framework_patched_xos16.jar to the pixelos-a16 package set's packaging pins.

Only packaging metadata is touched (never a profile, choice, gate or root-script rule):
  - PackageSets.kt: PIXELOS_A16 only (LINEAGE_A16 and INFINITYX_A16 share aospA16 and stay untouched)
  - oneos_root.sh:  the `pixelos-a16)` set_files echo line only (SET_PIXELOS itself stays untouched)
  - packages/pixelos-a16.guards.txt, pixelos-a16.sha256, sizes.txt, remote.txt
  - core/model/src/test/resources/packages/pixelos-a16.{guards.txt,sha256}: the classpath mirror
    copies PackageSetsTest reads via Bundles.text("packages/<id>...") — byte-identical upstream

Usage: scripts/update-xos16-set.py <sha256> <bytes> <source>
  source example: gh:mylove90/GTOne:xos16-cam
Idempotent: re-running replaces this jar's entry everywhere with the new hash/size/source.
"""
import hashlib
import re
import sys
from pathlib import Path

JAR = "framework_patched_xos16.jar"
TAG_COMMENT = "    // gt30pro: XOS 16 camera codes (framework_patched_xos16.jar) alongside One UI 8/8.5 jars; only this set carries it."
RECEIVE_MAX = 268_435_456
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
SHA_LINE = re.compile(r"^([0-9a-fA-F]{64}) [ *](\S+)$")
NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._+-]*$")
SRC_PART = r"(gh:(?:[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+:)?[a-z0-9][a-z0-9.-]{0,39}|sf|[A-Za-z0-9_-]{20,80})"
REMOTE_LINE = re.compile(r"^([0-9a-f]{64}) (" + SRC_PART + r"(," + SRC_PART + r"){0,15})$")
SIZE_LINE = re.compile(r"^([0-9a-f]{64}) ([0-9]+)$")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_sha_list(text: str, label: str):
    entries = {}
    problems = []
    for i, raw in enumerate(text.split("\n"), 1):
        line = raw[:-1] if raw.endswith("\r") else raw
        if not line or line.startswith("#"):
            continue
        m = SHA_LINE.match(line)
        if not m:
            problems.append(f"{label}:{i}: not '<sha256>  <name>'")
            continue
        name = m.group(2)
        if not NAME_RE.match(name):
            problems.append(f"{label}:{i}: bad flat name {name!r}")
        if name in entries:
            problems.append(f"{label}:{i}: {name} listed twice")
        entries[name] = m.group(1).lower()
    if problems:
        raise SystemExit("sha list parse failed:\n  " + "\n  ".join(problems))
    return entries


def update_package_sets(path: Path, nbytes: int) -> None:
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    idx = [i for i, l in enumerate(lines) if l.startswith("    val PIXELOS_A16 = ")]
    if len(idx) != 1:
        raise SystemExit(f"expected exactly one PIXELOS_A16 line, found {len(idx)}")
    i = idx[0]
    end = i + 1
    # Consume a previous run's `.let { base -> ... }` block and our comment line so re-runs stay idempotent.
    while end < len(lines) and (lines[end].startswith("        base.copy(") or lines[end] == "    }"):
        end += 1
    start = i
    if start > 0 and lines[start - 1] == TAG_COMMENT:
        start -= 1
    m = re.match(r"    val PIXELOS_A16 = (aospA16\(.*?\))", lines[i])
    if not m:
        raise SystemExit(f"unexpected PIXELOS_A16 declaration: {lines[i]!r}")
    block = [
        TAG_COMMENT,
        f"    val PIXELOS_A16 = {m.group(1)}.let {{ base ->",
        f'        base.copy(files = base.files + PackageFile("{JAR}", FileRole.GUARD_JAR), approxBytes = base.approxBytes + {nbytes}L)',
        "    }",
    ]
    lines[start:end] = block
    new_text = "\n".join(lines)
    if new_text.count(f'PackageFile("{JAR}", FileRole.GUARD_JAR)') != 1:
        raise SystemExit("PackageSets.kt: JAR role line count != 1")
    for other in ("LINEAGE_A16", "INFINITYX_A16", "PIXELOS"):
        for l in new_text.split("\n"):
            if l.startswith(f"    val {other} = ") and JAR in l:
                raise SystemExit(f"{other} must not carry {JAR}")
    path.write_text(new_text, encoding="utf-8", newline="\n")


def update_set_files(path: Path) -> set:
    text = path.read_text(encoding="utf-8")
    if text.count("\nONEOS_A17_ON_A16=0\n") != 1 or text.count("\nONEOS_AOSP_ON_A16=0\n") != 1:
        raise SystemExit("oneos_root.sh: ONEOS_A17_ON_A16=0 / ONEOS_AOSP_ON_A16=0 lines must each occur once")
    pat = re.compile(r'^        pixelos-a16\) echo "\$SET_PIXELOS ([^"]*)" ;;$', re.M)
    ms = list(pat.finditer(text))
    if len(ms) != 1:
        raise SystemExit(f"expected one pixelos-a16 set_files line, found {len(ms)}")
    words = [w for w in ms[0].group(1).split(" ") if w]
    words = [w for w in words if w != JAR] + [JAR]
    new_line = f'        pixelos-a16) echo "$SET_PIXELOS {" ".join(words)}" ;;'
    path.write_text(text[:ms[0].start()] + new_line + text[ms[0].end():], encoding="utf-8", newline="\n")

    # Resolve the set's word set the same way StageAuditTest does (SET_PIXELOS + inline words).
    mvar = re.search(r'^SET_PIXELOS="([^"]*)"$', text, re.M)
    if not mvar:
        raise SystemExit("SET_PIXELOS variable not found in oneos_root.sh")
    resolved = set(mvar.group(1).split(" ") + words)
    # Unchanged neighbours: SET_PIXELOS itself and pixelos-a16's siblings must not name the jar.
    if JAR in mvar.group(1).split(" "):
        raise SystemExit("SET_PIXELOS must not contain the XOS16 jar")
    return resolved


def update_guards(path: Path, sha: str):
    raw = path.read_text(encoding="utf-8")
    if "\r" in raw:
        raise SystemExit("guards.txt has CRLF; expected LF")
    kept = []
    for line in raw.split("\n"):
        if line == "":
            continue
        if not line.startswith("#"):
            parts = line.split()
            if len(parts) == 2 and parts[1] == JAR:
                continue
        kept.append(line)
    kept.append(f"{sha}  {JAR}")
    new_raw = "\n".join(kept) + "\n"
    path.write_text(new_raw, encoding="utf-8", newline="\n")
    return new_raw.encode("utf-8")


def update_set_sha(path: Path, sha: str, guards_sha: str) -> list:
    raw = path.read_text(encoding="utf-8")
    if "\r" in raw:
        raise SystemExit("pixelos-a16.sha256 has CRLF; expected LF")
    out = []
    for line in raw.split("\n"):
        if line == "":
            continue
        if not line.startswith("#"):
            m = SHA_LINE.match(line)
            if not m:
                raise SystemExit(f"bad line in pixelos-a16.sha256: {line!r}")
            name = m.group(2)
            if name == JAR:
                continue
            if name == "guards.txt":
                line = f"{guards_sha}  guards.txt"
        out.append(line)
    out.append(f"{sha}  {JAR}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    return parse_sha_list(path.read_text(encoding="utf-8"), "pixelos-a16.sha256")


def update_sizes(path: Path, pairs: list) -> dict:
    raw = path.read_text(encoding="utf-8")
    comments, entries = [], {}
    for line in raw.split("\n"):
        if not line or line.startswith("#"):
            if line.startswith("#"):
                comments.append(line)
            continue
        m = SIZE_LINE.match(line)
        if not m:
            raise SystemExit(f"bad sizes.txt line: {line!r}")
        entries[m.group(1)] = int(m.group(2))
    for sha, nbytes in pairs:
        entries[sha] = nbytes
    text = "".join(l + "\n" for l in comments) + "".join(f"{k} {entries[k]}\n" for k in sorted(entries))
    path.write_text(text, encoding="utf-8", newline="\n")
    return entries


def update_remote(path: Path, pairs: list, source: str) -> dict:
    if not source.startswith("gh:"):
        raise SystemExit("expected a gh:<owner>/<repo>:<tag> source")
    parts = source[3:].split(":")
    if len(parts) != 2 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", parts[0]) \
            or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,39}", parts[1]):
        raise SystemExit(f"source {source!r} does not match SetDownloader.url's gh:<owner>/<repo>:<tag> grammar")

    raw = path.read_text(encoding="utf-8")
    comments, entries = [], {}
    for line in raw.split("\n"):
        if not line:
            continue
        if line.startswith("#"):
            comments.append(line)
            continue
        if not REMOTE_LINE.match(line):
            raise SystemExit(f"existing remote.txt line failed build.gradle.kts regex: {line!r}")
        h, s = line.split(" ", 1)
        entries[h] = s
    for sha in pairs:
        entries[sha] = source
    for line in (f"{k} {v}" for k, v in entries.items()):
        if not REMOTE_LINE.match(line):
            raise SystemExit(f"remote.txt line failed build.gradle.kts regex after update: {line!r}")
    text = "".join(l + "\n" for l in comments) + "".join(f"{k} {entries[k]}\n" for k in sorted(entries))
    path.write_text(text, encoding="utf-8", newline="\n")
    return entries


def main() -> int:
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    sha, size_s, source = sys.argv[1].strip().lower(), sys.argv[2].strip(), sys.argv[3].strip()
    if not SHA_RE.match(sha):
        raise SystemExit(f"bad sha256: {sha!r}")
    if not size_s.isdigit():
        raise SystemExit(f"bad size: {size_s!r}")
    nbytes = int(size_s)
    if not (1 <= nbytes <= RECEIVE_MAX):
        raise SystemExit(f"size {nbytes} outside 1..{RECEIVE_MAX}")

    root = Path(__file__).resolve().parent.parent
    ps_path = root / "app-android/core/model/src/main/kotlin/com/fahadali/oneos/core/model/PackageSets.kt"
    sh_path = root / "app-android/app/src/full/assets/root/oneos_root.sh"
    pk = root / "app-android/packages"
    guards_path = pk / "pixelos-a16.guards.txt"
    sha_path = pk / "pixelos-a16.sha256"
    sizes_path = pk / "sizes.txt"
    remote_path = pk / "remote.txt"

    # Base invariants before editing (attached base passes PackagesTest for pixelos-a16).
    base_shas = parse_sha_list(sha_path.read_text(encoding="utf-8"), "pixelos-a16.sha256")
    base_guard_entries = parse_sha_list(guards_path.read_text(encoding="utf-8"), "pixelos-a16.guards.txt")
    first_run = JAR not in base_shas

    # Test-resource mirrors must be byte-identical to packages/ before editing (upstream keeps them equal).
    tres_dir = root / "app-android/core/model/src/test/resources/packages"
    tres_guards = tres_dir / "pixelos-a16.guards.txt"
    tres_sha = tres_dir / "pixelos-a16.sha256"
    for mp, mpkg in ((tres_guards, guards_path), (tres_sha, sha_path)):
        if not mp.is_file() or mp.read_bytes() != mpkg.read_bytes():
            raise SystemExit(f"mirror {mp} is missing or differs from {mpkg}; refusing to touch non-mirrored fixtures")

    update_package_sets(ps_path, nbytes)
    set_files_words = update_set_files(sh_path)
    guards_bytes = update_guards(guards_path, sha)
    guards_sha = sha256_hex(guards_bytes)
    shas = update_set_sha(sha_path, sha, guards_sha)

    # Mirror the two updated files byte-for-byte for PackageSetsTest (Bundles.text -> classpath).
    tres_guards.write_bytes(guards_path.read_bytes())
    tres_sha.write_bytes(sha_path.read_bytes())
    if tres_guards.read_bytes() != guards_path.read_bytes() or tres_sha.read_bytes() != sha_path.read_bytes():
        raise SystemExit("test-resource mirrors not byte-identical after copy")
    guards_nbytes = len(guards_bytes)
    # OneOsFilesTask (packSets=false, no out/ folder) resolves EVERY name in <set>.sha256 through sizes.txt and
    # remote.txt by its sha256 — including guards.txt, whose hash changes when the new guard jar line is added.
    # CI hosts BOTH the jar (asset <sha>) and the updated guards.txt (asset <guards_sha>) on the same release.
    sizes = update_sizes(sizes_path, [(sha, nbytes), (guards_sha, guards_nbytes)])
    remote = update_remote(remote_path, [sha, guards_sha], source)

    # Verify cross-file invariants (mirrors PackagesTest + StageAuditTest + OneOsFilesTask).
    assert shas.get("guards.txt") == guards_sha, "guards.txt hash in pixelos-a16.sha256 does not match its file"
    guard_entries = parse_sha_list(guards_bytes.decode("utf-8"), "pixelos-a16.guards.txt")
    expected_guarded = set(base_guard_entries) | {JAR}
    if set(guard_entries) != expected_guarded:
        raise SystemExit(f"guards.txt guard names mismatch: diff {set(guard_entries) ^ expected_guarded}")
    for name, h in guard_entries.items():
        if shas.get(name) != h:
            raise SystemExit(f"guards.txt hash for {name} differs from pixelos-a16.sha256")
    bare = [l.split()[1] for l in guards_bytes.decode("utf-8").splitlines() if l.startswith("#") and len(l.split()) > 1]
    bad_comments = [w for w in bare if w in shas]
    if bad_comments:
        raise SystemExit(f"guards.txt comments have filenames as second word: {bad_comments}")

    if set(shas) != set_files_words:
        raise SystemExit(f"set_files words != pixelos-a16.sha256 names: diff {set(shas) ^ set_files_words}")
    if first_run and len(shas) != len(base_shas) + 1:
        raise SystemExit(f"expected {len(base_shas) + 1} set files, got {len(shas)}")
    if set(shas.values()) - set(sizes):
        raise SystemExit(f"hashes missing from sizes.txt: {set(shas.values()) - set(sizes)}")
    if set(shas.values()) - set(remote):
        raise SystemExit(f"hashes missing from remote.txt: {set(shas.values()) - set(remote)}")
    for line in sizes_path.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            m = SIZE_LINE.match(line)
            if not m or not (1 <= int(m.group(2)) <= RECEIVE_MAX):
                raise SystemExit(f"invalid sizes.txt line after update: {line!r}")

    canonical = "".join(f"{shas[k]}  {k}\n" for k in sorted(shas))
    print(f"OK: {JAR} pinned in pixelos-a16 (only):")
    print(f"  jar sha256    : {sha} ({nbytes} B)")
    print(f"  guards sha256 : {guards_sha} ({guards_nbytes} B) — host pixelos-a16.guards.txt as release asset {guards_sha}")
    print(f"  source        : {source}")
    print(f"  files  : {len(shas)} in pixelos-a16 (packages/ + test/resources/packages/ mirrors byte-identical)")
    print(f"  set pin: {sha256_hex(canonical.encode('utf-8'))} (BuildConfig.SET_PIXELOS_A16_SHA256)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
