#!/usr/bin/env python3
"""Arch-Probe: Neuaufbau-Teile gegen ein echtes Arch Linux prüfen – ohne VM, ohne root, ohne Docker.

Holt das offizielle Arch-Bootstrap-Archiv (sha256 gegen die Prüfsummen des Spiegels), entpackt es nach
~/.cache/dotfiles-archprobe und betritt es per `unshare` (User-Namespace: im Container ist man root, außen nichts).
Dort laufen echtes pacman mit dem Schlüsselbund von Arch und der pacman.conf aus system/ (inkl. multilib).

  archprobe.py rootfs [--neu]     Rootfs anlegen/aktualisieren (Download ~130 MB, einmalig)
  archprobe.py shell [befehl …]   im Container eine Shell bzw. einen Befehl starten
  archprobe.py pakete [--json]    packages/pkglist.txt mit echtem pacman auflösen (fehlende Namen, Konflikte),
                                  packages/aur.txt gegen das AUR (fehlt, verwaist, inzwischen in den Repos)

Exit: 0 alles gut, 1 Befund, 2 Probe nicht möglich (kein Netz, keine User-Namespaces) – Tests überspringen dann.
Cache-Ort: $ARCHPROBE_CACHE (Standard ~/.cache/dotfiles-archprobe), Spiegel: $ARCHPROBE_MIRROR.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = Path(os.environ.get("ARCHPROBE_CACHE") or Path.home() / ".cache/dotfiles-archprobe")
MIRROR = os.environ.get("ARCHPROBE_MIRROR", "https://geo.mirror.pkgbuild.com").rstrip("/")
TARBALL = "archlinux-bootstrap-x86_64.tar.zst"
AUR_RPC = "https://aur.archlinux.org/rpc/v5/info"
RFS = CACHE / "root/root.x86_64"


class ProbeUnmoeglich(Exception):
    """Umgebung erlaubt die Probe nicht (Exit 2)."""


def log(msg: str) -> None:
    print(f"\033[1;34m::\033[0m {msg}", file=sys.stderr, flush=True)


def listed(path: Path) -> list[str]:
    """Paketnamen einer Liste (Kommentare und Leerzeilen raus, wie install.sh/dotdrift)."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out.append(line)
    return out


# ── Rootfs ────────────────────────────────────────────────────────
def _download(url: str, dst: Path) -> None:
    tmp = dst.with_suffix(dst.suffix + ".part")
    try:
        with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise ProbeUnmoeglich(f"Download fehlgeschlagen: {url} ({e})") from e
    tmp.replace(dst)


def expected_sha(sums: str, name: str = TARBALL) -> str:
    for line in sums.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            return parts[0].lower()
    raise ProbeUnmoeglich(f"{name} fehlt in sha256sums.txt des Spiegels")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def userns_ok() -> bool:
    if not shutil.which("unshare"):
        return False
    return subprocess.run(["unshare", "-Ur", "true"], capture_output=True).returncode == 0


def pacman_conf_for_probe(text: str) -> str:
    """pacman.conf aus system/ für den Container: Download-Benutzer und Sandbox gehen im User-Namespace nicht
    (dort gibt es nur uid 0) – alles andere (Repos inkl. multilib, SigLevel) bleibt wie auf dem Rechner."""
    out = []
    for line in text.splitlines():
        if re.match(r"\s*DownloadUser\s*=", line):
            line = "#" + line + "   # archprobe: im User-Namespace gibt es nur root"
        out.append(line)
    text = "\n".join(out) + "\n"
    return text.replace("[options]\n", "[options]\nDisableSandboxFilesystem\nDisableSandboxSyscalls\n", 1)


def build_rootfs(neu: bool = False) -> None:
    if not userns_ok():
        raise ProbeUnmoeglich("unshare -Ur geht hier nicht (User-Namespaces aus?)")
    (CACHE / "dl").mkdir(parents=True, exist_ok=True)
    sums_path = CACHE / "dl/sha256sums.txt"
    log(f"Prüfsummen von {MIRROR}")
    _download(f"{MIRROR}/iso/latest/sha256sums.txt", sums_path)
    want = expected_sha(sums_path.read_text())
    tar = CACHE / "dl" / TARBALL
    if not tar.exists() or sha256(tar) != want:
        log(f"Lade {TARBALL} (~130 MB)")
        _download(f"{MIRROR}/iso/latest/{TARBALL}", tar)
        if sha256(tar) != want:
            tar.unlink()
            raise ProbeUnmoeglich("sha256 des Bootstrap-Archivs stimmt nicht – Download verworfen")
    stamp = CACHE / "root/.archprobe-sha256"
    if not neu and stamp.exists() and stamp.read_text().strip() == want and RFS.is_dir():
        log("Rootfs aktuell")
    else:
        log("Entpacke Rootfs")
        if (CACHE / "root").exists():
            # Dateien gehören (außen) uns, sind aber evtl. schreibgeschützt: im Namespace als „root“ löschen
            subprocess.run(["unshare", "-Ur", "rm", "-rf", str(CACHE / "root")], check=False)
        (CACHE / "root").mkdir(parents=True)
        r = subprocess.run(["unshare", "-Ur", "tar", "--zstd", "-xf", str(tar), "-C", str(CACHE / "root"),
                            "--no-same-owner", "--no-same-permissions"], capture_output=True, text=True)
        if not RFS.is_dir():
            raise ProbeUnmoeglich(f"Entpacken fehlgeschlagen: {r.stderr.strip()[-400:]}")
        stamp.write_text(want + "\n")
    # Konfiguration bei jedem Lauf neu: pacman.conf aus dem Repo, ein fester Spiegel
    (RFS / "etc/pacman.d/mirrorlist").write_text(f"Server = {MIRROR}/$repo/os/$arch\n")
    conf = (ROOT / "system/pacman/pacman.conf").read_text(encoding="utf-8")
    (RFS / "etc/pacman.conf").write_text(pacman_conf_for_probe(conf))
    if not (RFS / "etc/pacman.d/gnupg/trustdb.gpg").exists():
        log("Schlüsselbund von Arch einrichten")
        r = enter("pacman-key --init && pacman-key --populate archlinux", capture=True)
        if r.returncode:
            raise ProbeUnmoeglich(f"pacman-key fehlgeschlagen: {r.stdout[-400:]}")


# ── Container betreten ────────────────────────────────────────────
_ENTER = r'''
R=$1; shift
mount --rbind "$R" "$R"
mount --rbind /dev "$R/dev"
mount -t proc proc "$R/proc"
mount --rbind /sys "$R/sys" 2>/dev/null || true
mount -t tmpfs tmpfs "$R/tmp"
for b in ${ARCHPROBE_BIND:-}; do mkdir -p "$R${b#*:}"; mount --rbind "${b%%:*}" "$R${b#*:}"; done
cp -L /etc/resolv.conf "$R/etc/resolv.conf" 2>/dev/null || true
exec /usr/sbin/chroot "$R" /usr/bin/env -i PATH=/usr/local/sbin:/usr/local/bin:/usr/bin HOME=/root \
    TERM="${TERM:-dumb}" LANG=C.UTF-8 /bin/bash -c "$@"
'''


def enter(cmd: str, capture: bool = False, stdin: str | None = None,
          binds: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Befehl (bash -c) im Container als root ausführen. binds: Pfad außen → Pfad innen."""
    if not RFS.is_dir():
        raise ProbeUnmoeglich("kein Rootfs – erst: archprobe.py rootfs")
    chroot = shutil.which("chroot") or "/usr/sbin/chroot"
    env = dict(os.environ)
    env["ARCHPROBE_BIND"] = " ".join(f"{a}:{b}" for a, b in (binds or {}).items())
    script = _ENTER.replace("/usr/sbin/chroot", chroot)
    return subprocess.run(["unshare", "-Urmpf", "--mount-proc", "bash", "-c", script, "_", str(RFS), cmd],
                          env=env, text=True, input=stdin,
                          stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.STDOUT if capture else None)


# ── Paketlisten ───────────────────────────────────────────────────
def parse_pacman_errors(out: str) -> dict[str, list[str]]:
    """Fehlerzeilen von `pacman -Sp` sortieren: fehlende Namen und Konflikte."""
    res: dict[str, list[str]] = {"fehlt": [], "konflikt": [], "sonst": []}
    for line in out.splitlines():
        line = line.strip()
        m = re.match(r"error: target not found: (\S+)", line)
        if m:
            res["fehlt"].append(m.group(1))
        elif re.match(r":: (\S+) and (\S+) are in conflict", line) or "conflicting dependencies" in line \
                or re.match(r"::.*conflict", line):
            res["konflikt"].append(line.lstrip(": "))
        elif line.startswith("error:") and "reopen stdin" not in line and "failed to prepare transaction" not in line:
            res["sonst"].append(line[len("error:"):].strip())
    return res


def resolve_repo(pkgs: list[str]) -> dict:
    """pkglist mit echtem pacman auflösen. Bei fehlenden Namen bricht pacman ab, bevor es Konflikte prüft –
    deshalb danach ein zweiter Lauf ohne die fehlenden."""
    r = enter("pacman -Sy --noconfirm >/dev/null 2>&1 || { echo 'error: pacman -Sy fehlgeschlagen'; exit 3; }",
              capture=True)
    if r.returncode:
        raise ProbeUnmoeglich("pacman -Sy im Container fehlgeschlagen (Netz?)")
    cmd = "pacman -Sp --noconfirm --print-format '%n %r %v' -"
    r = enter(cmd, capture=True, stdin="\n".join(pkgs) + "\n")
    errs = parse_pacman_errors(r.stdout)
    if errs["fehlt"]:
        rest = [p for p in pkgs if p not in errs["fehlt"]]
        r = enter(cmd, capture=True, stdin="\n".join(rest) + "\n")
        e2 = parse_pacman_errors(r.stdout)
        errs["konflikt"] += e2["konflikt"]
        errs["sonst"] += e2["sonst"]
    ziele = [ln.split()[0] for ln in r.stdout.splitlines() if re.match(r"^[a-z0-9@._+-]+ [a-z0-9-]+ \S+$", ln)]
    errs["ziele"] = len(ziele)
    # pacman -Sp prüft keine Konflikte (erst die echte Installation) – selbst aus „Conflicts With“ ausrechnen
    if ziele:
        info = enter("LANG=C pacman -Si -", capture=True, stdin="\n".join(ziele) + "\n")
        errs["konflikt"] += find_conflicts(parse_si(info.stdout))
    errs["ok"] = r.returncode == 0 and not any(errs[k] for k in ("fehlt", "konflikt", "sonst"))
    return errs


_DEP = re.compile(r"^([^<>=:]+)(?:(<=|>=|<|>|=)(.+))?$")


def parse_si(out: str) -> dict[str, dict]:
    """`pacman -Si` → {name: {"version", "provides": [(name, ver|None)], "conflicts": [(name, op, ver)]}}."""
    pkgs: dict[str, dict] = {}
    cur: dict | None = None
    key = None
    for line in out.splitlines():
        m = re.match(r"^(\S[^:]*?)\s*: (.*)$", line)
        if m:
            key, val = m.group(1), m.group(2)
        elif line.startswith(" ") and key:
            val = line.strip()
        else:
            key = None
            continue
        if key == "Name" and m:
            cur = pkgs.setdefault(val.strip(), {"version": "", "provides": [], "conflicts": []})
            continue
        if cur is None or val.strip() == "None":
            continue
        if key == "Version":
            cur["version"] = val.strip()
        elif key in ("Provides", "Conflicts With"):
            for dep in val.split():
                d = _DEP.match(dep)
                if not d:
                    continue
                if key == "Provides":
                    cur["provides"].append((d.group(1), d.group(3)))
                else:
                    cur["conflicts"].append((d.group(1), d.group(2), d.group(3)))
    return pkgs


def _satisfies(cmp: int, op: str) -> bool:
    return {"<": cmp < 0, "<=": cmp <= 0, ">": cmp > 0, ">=": cmp >= 0, "=": cmp == 0}[op]


def find_conflicts(pkgs: dict[str, dict], vercmp=None) -> list[str]:
    """Paare der aufgelösten Pakete, von denen eins das andere (Name oder provides) ausschließt.
    Versionierte Konflikte (`mdadm<4.3`) zählen nur, wenn die Version wirklich passt (vercmp wie pacman)."""
    owners: dict[str, list[tuple[str, str | None]]] = {}
    for n, p in pkgs.items():
        owners.setdefault(n, []).append((n, p["version"]))
        for prov, ver in p["provides"]:
            owners.setdefault(prov, []).append((n, ver))
    pending = []   # (paar, version, op, grenze)
    out = set()
    for n, p in pkgs.items():
        for c, op, ver in p["conflicts"]:
            for other, have in owners.get(c, ()):
                if other == n:
                    continue
                pair = " ↔ ".join(sorted((n, other)))
                if op is None:
                    out.add(pair)
                elif have:
                    pending.append((pair, have, op, ver))
    if pending:
        results = (vercmp or vercmp_container)([(h, v) for _, h, _, v in pending])
        for (pair, _, op, _), r in zip(pending, results):
            if _satisfies(r, op):
                out.add(pair)
    return sorted(out)


def vercmp_container(pairs: list[tuple[str, str]]) -> list[int]:
    r = enter("while read -r a b; do vercmp \"$a\" \"$b\"; done", capture=True,
              stdin="".join(f"{a} {b}\n" for a, b in pairs))
    return [int(x) for x in r.stdout.split()]


def sync_names(names: list[str]) -> set[str]:
    """Welche Namen gibt es (auch als provides) in den Repos des Containers?"""
    r = enter("for p in $(cat); do pacman -Sp --print-format %n \"$p\" >/dev/null 2>&1 && echo \"$p\"; done",
              capture=True, stdin="\n".join(names) + "\n")
    return set(r.stdout.split())


def aur_info(names: list[str]) -> dict[str, dict]:
    if not names:
        return {}
    q = urllib.parse.urlencode([("arg[]", n) for n in names])
    try:
        with urllib.request.urlopen(f"{AUR_RPC}?{q}", timeout=30) as r:
            data = json.load(r)
    except (OSError, ValueError) as e:
        raise ProbeUnmoeglich(f"AUR nicht erreichbar ({e})") from e
    return {p["Name"]: p for p in data.get("results", [])}


def check_aur(names: list[str], info: dict[str, dict], in_repos: set[str]) -> dict:
    res: dict[str, list[str]] = {"fehlt": [], "verwaist": [], "veraltet": [], "in_repos": []}
    for n in names:
        p = info.get(n)
        if p is None:
            res["fehlt"].append(n)
            continue
        if p.get("Maintainer") is None:
            res["verwaist"].append(n)
        if p.get("OutOfDate"):
            res["veraltet"].append(n)
    res["in_repos"] = sorted(n for n in names if n in in_repos and n != "yay")
    res["ok"] = not res["fehlt"] and not res["in_repos"]
    return res


def cmd_pakete(as_json: bool) -> int:
    build_rootfs()
    repo = listed(ROOT / "packages/pkglist.txt")
    aur = listed(ROOT / "packages/aur.txt")
    log(f"pkglist.txt: {len(repo)} Pakete mit pacman auflösen")
    r = resolve_repo(repo)
    log(f"aur.txt: {len(aur)} Pakete gegen das AUR")
    a = check_aur(aur, aur_info(aur), sync_names(aur))
    result = {"repo": r, "aur": a, "ok": r["ok"] and a["ok"]}
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print_pakete(result)
    return 0 if result["ok"] else 1


def print_pakete(res: dict) -> None:
    def ok(s): print(f"\033[32m✓\033[0m {s}")
    def bad(s): print(f"\033[31m✗\033[0m {s}")
    def warn(s): print(f"\033[33m⚠\033[0m {s}")
    r, a = res["repo"], res["aur"]
    if r["ok"]:
        ok(f"pkglist.txt löst sich auf ({r['ziele']} Pakete mit Abhängigkeiten, ohne Konflikte)")
    for n in r["fehlt"]:
        bad(f"pkglist.txt: „{n}“ gibt es in den Repos nicht (umbenannt, ins AUR gewandert, entfernt?)")
    for c in r["konflikt"]:
        bad(f"pkglist.txt: Konflikt – {c}")
    for s in r["sonst"]:
        bad(f"pacman: {s}")
    for n in a["fehlt"]:
        bad(f"aur.txt: „{n}“ gibt es im AUR nicht (mehr)")
    for n in a["in_repos"]:
        bad(f"aur.txt: „{n}“ gibt es inzwischen in den offiziellen Repos → nach pkglist.txt verschieben")
    for n in a["verwaist"]:
        warn(f"aur.txt: „{n}“ ist verwaist (kein Maintainer)")
    for n in a["veraltet"]:
        warn(f"aur.txt: „{n}“ ist als veraltet markiert")
    if a["ok"] and not a["verwaist"] and not a["veraltet"]:
        ok("aur.txt: alle Pakete im AUR gepflegt")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("rootfs"); p.add_argument("--neu", action="store_true")
    p = sub.add_parser("shell"); p.add_argument("befehl", nargs=argparse.REMAINDER)
    p = sub.add_parser("pakete"); p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "rootfs":
            build_rootfs(a.neu)
            return 0
        if a.cmd == "shell":
            build_rootfs()
            return enter(" ".join(a.befehl) or "exec bash -i").returncode
        if a.cmd == "pakete":
            return cmd_pakete(a.json)
    except ProbeUnmoeglich as e:
        print(f"archprobe: Probe nicht möglich: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
