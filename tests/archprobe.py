#!/usr/bin/env python3
"""Arch-Probe: Neuaufbau-Teile gegen ein echtes Arch Linux prüfen – ohne VM, ohne root, ohne Docker.

Holt das offizielle Arch-Bootstrap-Archiv (sha256 gegen die Prüfsummen des Spiegels), entpackt es nach
~/.cache/dotfiles-archprobe und betritt es per `unshare` (User-Namespace: im Container ist man root, außen nichts).
Dort laufen echtes pacman mit dem Schlüsselbund von Arch und der pacman.conf aus system/ (inkl. multilib).

  archprobe.py rootfs [--neu]     Rootfs anlegen/aktualisieren (Download ~130 MB, einmalig)
  archprobe.py system             install.sh --system in einer Wegwerf-Kopie (zweimal: ändert der zweite Lauf
                                  nichts?), danach /etc mit den echten Programmen: nft -c, sshd -t, PAM-Module,
                                  sysctl-Schlüssel, Dienste aus system/UNITS aktiviert, systemd-analyze verify
  archprobe.py home               install.sh als Benutzer in leerem $HOME (zweimal: ändert nichts?), Sammelordner
                                  (~/.local …) bleiben echte Ordner, systemd-analyze verify der User-Units,
                                  dotdoctor/dotdrift/abnahme/… auf dem frischen System ohne Absturz
  archprobe.py bootstrap [--voll] bootstrap.sh als frischer Benutzer per Pipe (wie curl | bash) mit Klon von einer
                                  file://-URL: echtes pacman für git/base-devel, wartet auf Neustart; zweiter Aufruf
                                  (--ohne-daten) schließt ab, status zeigt alles erledigt. Ohne --voll mit
                                  --nur-links; --voll installiert die ganze pkglist.txt (~3 GB, Paket-Cache bleibt),
                                  AUR/Flatpak nur als Attrappe
  archprobe.py alles [--voll] [--bericht DATEI]   alle Proben nacheinander, optional als Markdown-Bericht
  archprobe.py shell [befehl …]   im Container eine Shell bzw. einen Befehl starten
  archprobe.py pakete [--json]    packages/pkglist.txt mit echtem pacman auflösen (fehlende Namen, Konflikte),
                                  packages/aur.txt gegen das AUR (fehlt, verwaist, inzwischen in den Repos),
                                  packages/flatpak.txt gegen Flathub
  archprobe.py befehle [--json]   packages/befehle.txt gegen die Dateilisten der Repos (pacman -F): liefert das
                                  genannte Paket den Befehl, und wird es mit pkglist.txt installiert?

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
import urllib.error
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
          binds: dict[str, str] | None = None, root: Path | None = None) -> subprocess.CompletedProcess:
    """Befehl (bash -c) im Container als root ausführen. binds: Pfad außen → Pfad innen."""
    root = root or RFS
    if not root.is_dir():
        raise ProbeUnmoeglich("kein Rootfs – erst: archprobe.py rootfs")
    chroot = shutil.which("chroot") or "/usr/sbin/chroot"
    env = dict(os.environ)
    env["ARCHPROBE_BIND"] = " ".join(f"{a}:{b}" for a, b in (binds or {}).items())
    script = _ENTER.replace("/usr/sbin/chroot", chroot)
    return subprocess.run(["unshare", "-Urmpf", "--mount-proc", "bash", "-c", script, "_", str(root), cmd],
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
    errs["pakete"] = ziele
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


FLATHUB = "https://flathub.org/api/v2"


def _flathub(kind: str, app: str) -> dict | None:
    try:
        with urllib.request.urlopen(f"{FLATHUB}/{kind}/{urllib.parse.quote(app)}", timeout=30) as r:
            return json.load(r) or {}
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise ProbeUnmoeglich(f"Flathub antwortet {e.code}") from e
    except (OSError, ValueError) as e:
        raise ProbeUnmoeglich(f"Flathub nicht erreichbar ({e})") from e


def check_flatpak(ids: list[str], lookup=_flathub) -> dict:
    """fehlt: Flathub kennt die App nicht; eol: noch installierbar, aber nicht mehr im Katalog (eingestellt)."""
    res: dict = {"fehlt": [], "eol": []}
    for i in ids:
        if lookup("summary", i) is None:
            res["fehlt"].append(i)
        elif lookup("appstream", i) is None:
            res["eol"].append(i)
    return res


def hw_lists() -> dict[str, list[str]]:
    """packages/hw/<merkmal>.txt (hwprofil) – Pakete je Hardware-Merkmal."""
    return {p.stem: listed(p) for p in sorted((ROOT / "packages/hw").glob("*.txt"))}


def check_hw(repo: list[str], base: dict, hw: dict[str, list[str]], resolve=None) -> dict[str, dict]:
    """pkglist.txt zusammen mit jeder packages/hw/-Liste auflösen (so installiert install.sh sie) und einmal mit
    allen zusammen (Hybrid-Laptop: Intel + NVIDIA). Gemeldet wird nur, was die hw-Liste neu hineinbringt."""
    resolve = resolve or resolve_repo
    combos = {f"hw/{m}.txt": pkgs for m, pkgs in hw.items()}
    if len(hw) > 1:
        combos["hw/ alle zusammen"] = [p for pkgs in hw.values() for p in pkgs]
    out = {}
    for name, pkgs in combos.items():
        r = resolve(repo + [p for p in pkgs if p not in repo])
        own = set(pkgs)
        res = {"fehlt": [n for n in r["fehlt"] if n in own],
               "konflikt": [c for c in r["konflikt"] if c not in base.get("konflikt", [])],
               "ziele": r["ziele"] - base.get("ziele", 0)}
        res["ok"] = not res["fehlt"] and not res["konflikt"]
        out[name] = res
    return out


def cmd_pakete(as_json: bool) -> int:
    build_rootfs()
    repo = listed(ROOT / "packages/pkglist.txt")
    aur = listed(ROOT / "packages/aur.txt")
    log(f"pkglist.txt: {len(repo)} Pakete mit pacman auflösen")
    r = resolve_repo(repo)
    log(f"aur.txt: {len(aur)} Pakete gegen das AUR")
    a = check_aur(aur, aur_info(aur), sync_names(aur))
    flat = listed(ROOT / "packages/flatpak.txt")
    log(f"flatpak.txt: {len(flat)} Apps gegen Flathub")
    f = check_flatpak(flat)
    r = {k: v for k, v in r.items() if k != "pakete"}
    log(f"packages/hw/: {len(hw_lists())} Listen je Hardware-Merkmal zusammen mit pkglist.txt auflösen")
    hw = check_hw(repo, r, hw_lists())
    result = {"repo": r, "hw": hw, "aur": a, "flatpak": f,
              "ok": r["ok"] and a["ok"] and not f["fehlt"] and all(x["ok"] for x in hw.values())}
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
    for name, h in res.get("hw", {}).items():
        for n in h["fehlt"]:
            bad(f"{name}: „{n}“ gibt es in den Repos nicht")
        for c in h["konflikt"]:
            bad(f"{name}: Konflikt mit pkglist.txt – {c}")
        if h["ok"]:
            ok(f"{name} löst sich mit pkglist.txt auf (+{h['ziele']} Pakete)")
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
    for n in res["flatpak"]["fehlt"]:
        bad(f"flatpak.txt: „{n}“ gibt es auf Flathub nicht (mehr)")
    for n in res["flatpak"]["eol"]:
        warn(f"flatpak.txt: „{n}“ ist auf Flathub eingestellt (installierbar, aber nicht mehr im Katalog)")
    if not res["flatpak"]["fehlt"] and not res["flatpak"]["eol"]:
        ok("flatpak.txt: alle Apps auf Flathub")


# ── befehle.txt gegen die Dateilisten der Repos ─────────────────
def file_owners(paths: list[str]) -> dict[str, set[str]]:
    """`pacman -F` über die Dateidatenbank: Pfad (ohne führenden /) → Pakete, die ihn liefern."""
    r = enter("pacman -Fy >/dev/null 2>&1 || exit 3; xargs pacman -F --machinereadable", capture=True,
              stdin="\n".join(paths) + "\n")
    if r.returncode == 3:
        raise ProbeUnmoeglich("pacman -Fy im Container fehlgeschlagen (Netz?)")
    out: dict[str, set[str]] = {}
    for line in r.stdout.splitlines():
        f = line.split("\0")
        if len(f) == 4:
            out.setdefault(f[3], set()).add(f[1])
    return out


def command_path(cmd: str) -> list[str]:
    """Wo ein Befehl aus befehle.txt liegen kann (relativ zu /, wie pacman -F ihn kennt)."""
    if cmd.startswith("/"):
        return [cmd.lstrip("/")]
    return [f"usr/bin/{cmd}", f"usr/sbin/{cmd}"]


def check_befehle(entries: dict[str, tuple[str, str]], owners: dict[str, set[str]], closure: set[str],
                  aur: set[str], flatpak: set[str]) -> dict:
    """Jeder Befehl: liefert das genannte Paket die Datei wirklich, und kommt es mit pkglist (+Abhängigkeiten) rein?"""
    res: dict[str, list[str]] = {"falsches_paket": [], "nicht_installiert": [], "unbekannt": [], "hinweis": []}
    for cmd, (pkg, _via) in sorted(entries.items()):
        found = set().union(*(owners.get(p, set()) for p in command_path(cmd)))
        if pkg in aur or pkg in flatpak:
            if found and pkg in aur:
                res["hinweis"].append(f"{cmd}: gibt es inzwischen auch in den offiziellen Repos "
                                      f"({', '.join(sorted(found))}), installiert wird {pkg} aus dem AUR")
            continue
        if not found:
            res["unbekannt"].append(f"{cmd}: keine Datei /{command_path(cmd)[0]} in den Repos ({pkg})")
        elif pkg not in found:
            res["falsches_paket"].append(f"{cmd}: kommt aus {', '.join(sorted(found))}, nicht aus {pkg}")
        elif not found & closure:
            res["nicht_installiert"].append(f"{cmd}: {pkg} wird mit pkglist.txt nicht installiert "
                                            f"(auch nicht als Abhängigkeit)")
    res["ok"] = not any(v for k, v in res.items() if k != "hinweis")
    return res


def cmd_befehle(as_json: bool) -> int:
    sys.path.insert(0, str(ROOT / "tests"))
    import befehle  # noqa: E402  (liegt neben diesem Skript)
    build_rootfs()
    entries = befehle.read_list()
    repo = listed(ROOT / "packages/pkglist.txt")
    log(f"pkglist.txt auflösen, befehle.txt: {len(entries)} Befehle gegen die Dateilisten der Repos")
    # Was nach dem Neuaufbau da ist: das Grundsystem (Bootstrap ≈ pacstrap base) + pkglist mit Abhängigkeiten
    closure = set(resolve_repo(repo)["pakete"]) | set(enter("pacman -Qq", capture=True).stdout.split())
    paths = sorted({p for c in entries for p in command_path(c)})
    res = check_befehle(entries, file_owners(paths), closure,
                        set(listed(ROOT / "packages/aur.txt")), set(listed(ROOT / "packages/flatpak.txt")))
    if as_json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        if res["ok"]:
            print(f"\033[32m✓\033[0m befehle.txt: alle {len(entries)} Befehle kommen aus dem genannten Paket, "
                  "und das wird installiert")
        for k in ("falsches_paket", "nicht_installiert", "unbekannt"):
            for m in res[k]:
                print(f"\033[31m✗\033[0m befehle.txt: {m}")
        for m in res["hinweis"]:
            print(f"\033[33m⚠\033[0m befehle.txt: {m}")
    return 0 if res["ok"] else 1


# ── install.sh --system in einer Wegwerf-Kopie des Rootfs ───────
WORK = CACHE / "work"
PKG_CACHE = CACHE / "pkg"
REPO_IN = "/home/jason/Workspace/Github/dotfiles"
# Programme, mit denen die Dateien aus system/ geprüft werden, und was install.sh selbst braucht
# (diffutils: install.sh vergleicht mit cmp – nicht in base, kommt auf dem Rechner mit pkglist.txt)
SYSTEM_TOOLS = ["nftables", "openssh", "stow", "git", "python", "greetd", "greetd-regreet", "gnome-keyring", "diffutils"]
# sudo im Container: man ist dort schon root. Besitzer setzen (install -o/-g) geht im User-Namespace mit nur einer
# uid nicht – die Optionen werden protokolliert und weggelassen, alles andere läuft echt.
SUDO_SHIM = """#!/bin/bash
printf '%s\\n' "$*" >> /var/log/archprobe-sudo.log
[[ $1 == -v ]] && exit 0
if [[ $1 == install ]]; then
    args=(); skip=0
    for a in "${@:2}"; do
        if (( skip )); then skip=0; continue; fi
        case $a in -o|-g) skip=1 ;; -o*|-g*) ;; *) args+=("$a") ;; esac
    done
    exec install "${args[@]}"
fi
exec "$@"
"""


def _rm_tree(p: Path) -> None:
    if p.exists():
        subprocess.run(["unshare", "-Ur", "rm", "-rf", str(p)], check=False)


def fresh_work(repo_in: str = REPO_IN) -> Path:
    """Wegwerf-Kopie des Rootfs (das Rootfs selbst bleibt sauber), Arbeitsstand des Repos darin als frischer Klon."""
    _rm_tree(WORK)
    r = subprocess.run(["unshare", "-Ur", "cp", "-a", str(RFS), str(WORK)], capture_output=True, text=True)
    if r.returncode:
        raise ProbeUnmoeglich(f"Kopie des Rootfs fehlgeschlagen: {r.stderr[-300:]}")
    PKG_CACHE.mkdir(parents=True, exist_ok=True)
    dst = WORK / repo_in.lstrip("/")
    dst.mkdir(parents=True)
    files = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                           capture_output=True, text=True, check=True).stdout.split("\0")
    for f in filter(None, files):
        src = ROOT / f
        if src.is_file() or src.is_symlink():
            (dst / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst / f, follow_symlinks=False)
    git = ["git", "-C", str(dst), "-c", "user.email=probe@archprobe", "-c", "user.name=archprobe"]
    subprocess.run(git[:3] + ["init", "-q"], check=True)
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-qm", "archprobe"], check=True)
    sudo = WORK / "usr/local/bin/sudo"
    sudo.write_text(SUDO_SHIM)
    sudo.chmod(0o755)
    return WORK


def wenter(cmd: str, **kw) -> subprocess.CompletedProcess:
    kw.setdefault("capture", True)
    cmd = "mkdir -p /tmp/xdg-jason; " + cmd   # /tmp ist je Aufruf ein frisches tmpfs
    return enter(cmd, root=WORK, binds={str(PKG_CACHE): "/var/cache/pacman/pkg"}, **kw)


def manifest() -> list[tuple[str, str, str]]:
    out = []
    for line in (ROOT / "system/MANIFEST").read_text(encoding="utf-8").splitlines():
        f = line.split()
        if f and not f[0].startswith("#"):
            out.append((f[0], f[1], f[2]))
    return out


def units() -> list[tuple[str, str]]:
    out = []
    for line in (ROOT / "system/UNITS").read_text(encoding="utf-8").splitlines():
        f = line.split("#", 1)[0].split()
        if f:
            out.append((f[0], f[1]))
    return out


def pam_modules(text: str) -> set[str]:
    return set(re.findall(r"\b(pam_[\w-]+\.so)\b", "\n".join(l.split("#", 1)[0] for l in text.splitlines())))


def install_changes(out: str) -> list[str]:
    """Zeilen, in denen install.sh etwas unter /etc neu anlegt oder ändert."""
    return [l.strip() for l in out.splitlines() if re.match(r"\s*(neu|aktualisiert): /", l)]


def cmd_system() -> int:
    build_rootfs()
    log("Wegwerf-Kopie des Rootfs mit dem Arbeitsstand des Repos")
    fresh_work()
    sys_units = [u for lvl, u in units() if lvl == "system"]
    owners = file_owners([f"usr/lib/systemd/system/{u}" for u in sys_units])
    pkgs = sorted(set(SYSTEM_TOOLS) | set().union(*owners.values()))
    log(f"Pakete im Container: {' '.join(pkgs)}")
    r = wenter(f"pacman -S --needed --noconfirm {' '.join(pkgs)}")
    if r.returncode:
        print(r.stdout[-2000:])
        raise ProbeUnmoeglich("Pakete für die System-Probe ließen sich nicht installieren")
    befunde: list[tuple[str, str]] = []   # (ok|bad|warn, text)

    def add(kind: str, text: str) -> None:
        befunde.append((kind, text))

    run_install = (f"useradd -U jason 2>/dev/null; cd {REPO_IN} && "
                   "HOME=/home/jason USER=jason LANG=C.UTF-8 ./install.sh --system 2>&1")
    log("install.sh --system (1. Lauf)")
    r1 = wenter(run_install)
    if r1.returncode:
        add("bad", f"install.sh --system bricht ab (Exit {r1.returncode}):\n" + r1.stdout[-1500:])
    else:
        add("ok", f"install.sh --system läuft durch ({len(install_changes(r1.stdout))} Dateien nach /etc)")
        log("install.sh --system (2. Lauf)")
        r2 = wenter(run_install)
        changed = install_changes(r2.stdout)
        if r2.returncode or changed:
            add("bad", "zweiter Lauf von install.sh --system ändert noch etwas: " + "; ".join(changed or [r2.stdout[-500:]]))
        else:
            add("ok", "zweiter Lauf ändert nichts (idempotent)")

    # Dateien aus system/ mit den echten Programmen prüfen
    log("Systemdateien mit den echten Programmen prüfen")
    checks = {
        "nft -c -f /etc/nftables.conf": "unshare -n nft -c -f /etc/nftables.conf 2>&1",
        "sshd -t (mit sshd_config.d/10-haertung.conf)": "ssh-keygen -A >/dev/null && sshd -t 2>&1",
    }
    for name, cmd in checks.items():
        r = wenter(cmd)
        add("ok" if r.returncode == 0 else "bad", name + ("" if r.returncode == 0 else ":\n" + r.stdout.strip()[-800:]))

    have = set(wenter("ls /usr/lib/security").stdout.split())
    for src, dst, _ in manifest():
        if src.startswith("pam.d/"):
            text = (ROOT / "system" / src).read_text(encoding="utf-8")
            inc = re.findall(r"^\s*\w+\s+(?:include|substack)\s+(\S+)", text, re.M)
            missing_inc = [i for i in inc if wenter(f"test -f /etc/pam.d/{i}").returncode]
            missing = sorted(pam_modules(text) - have)
            if missing or missing_inc:
                add("bad", f"{dst}: PAM-Module fehlen {missing} / eingebundene Dateien fehlen {missing_inc}")
            else:
                add("ok", f"{dst}: alle PAM-Module und eingebundenen Dateien vorhanden")

    keys = []
    for src, _, _ in manifest():
        if src.startswith("sysctl/"):
            for line in (ROOT / "system" / src).read_text(encoding="utf-8").splitlines():
                line = line.split("#", 1)[0].strip()
                if "=" in line:
                    keys.append(line.split("=", 1)[0].strip().lstrip("-"))
    r = wenter("for k in $(cat); do [ -e /proc/sys/${k//.//} ] || echo $k; done", stdin="\n".join(keys) + "\n")
    unknown = r.stdout.split()
    if unknown:
        add("warn", f"sysctl: Schlüssel, die dieser Kernel nicht kennt (Kernel der Box, nicht von Arch): {unknown}")
    else:
        add("ok", f"sysctl: alle {len(keys)} Schlüssel gibt es")

    # Dienste: aktiviert? systemd-analyze verify mit den echten Programmen
    for u in sys_units:
        st = wenter(f"systemctl is-enabled {u} 2>&1").stdout.strip()
        add("ok" if st == "enabled" else "bad", f"system {u}: {st or '?'}")
    r = wenter("systemd-analyze verify --man=no " + " ".join(f"/usr/lib/systemd/system/{u}" for u in sys_units) + " 2>&1")
    # Meldungen zu fremden Units (z. B. vom Grundsystem) und zu fehlendem Bus/Boot im Container ausblenden
    noise = ("Failed to connect", "not booted", "Running in chroot", "/run/systemd", "Read-only file system")
    lines = [l for l in r.stdout.splitlines()
             if l.strip() and not any(n in l for n in noise) and any(u.split(".")[0] in l for u in sys_units)]
    add("bad" if lines else "ok", "systemd-analyze verify (system/UNITS)" + (":\n" + "\n".join(lines) if lines else ""))
    sudo_log = wenter("cat /var/log/archprobe-sudo.log 2>/dev/null").stdout
    owners_set = [l for l in dict.fromkeys(sudo_log.splitlines()) if l.startswith("install") and (" -o " in l or " -g " in l)]
    if owners_set:
        add("warn", "Besitzer nicht gesetzt (geht im Namespace nicht, nur protokolliert): " + "; ".join(owners_set))
    _rm_tree(WORK)
    return print_befunde(befunde)


# ── install.sh als Benutzer + eigene Werkzeuge auf dem frischen System ──
# Nur lesende Aufrufe: dürfen auf einem frischen System Befunde melden (Exit 1), aber nicht abstürzen
FRESH_CMDS = ["dotdoctor", "dotdoctor --json", "dotdrift --json", "abnahme kurz", "wallthemes state", "fontgen state",
              "nightlight state", "sysupdate --check --json", "hwprofil", "hwprofil speichern"]
CRASH = re.compile(r"Traceback \(most recent call last\)|command not found|unbound variable|syntax error|"
                   r"No such file or directory|: line \d+: ")
XDG_DIRS = [".config", ".local", ".local/share", ".local/state"]
ENV_J = "HOME=/home/jason USER=jason LANG=C.UTF-8 XDG_RUNTIME_DIR=/tmp/xdg-jason"


def crash_lines(out: str) -> list[str]:
    return [l.strip() for l in out.splitlines() if CRASH.search(l)]


def snapshot_cmd() -> str:
    """Alle Einträge unter ~ außer dem Repo selbst, mit Linkziel und Inhaltsprüfsumme."""
    return ("cd /home/jason && find . -path ./Workspace -prune -o -print0 | sort -z | "
            "xargs -0 -I{} sh -c 'if [ -L \"{}\" ]; then echo \"{} -> $(readlink \"{}\")\"; "
            "elif [ -f \"{}\" ]; then echo \"{} $(md5sum < \"{}\")\"; else echo \"{} /\"; fi'")


def cmd_home() -> int:
    build_rootfs()
    log("Wegwerf-Kopie des Rootfs mit dem Arbeitsstand des Repos")
    fresh_work()
    r = wenter(f"pacman -S --needed --noconfirm {' '.join(SYSTEM_TOOLS)} && useradd -U jason")
    if r.returncode:
        print(r.stdout[-2000:])
        raise ProbeUnmoeglich("Pakete/Benutzer für die Home-Probe ließen sich nicht einrichten")
    befunde: list[tuple[str, str]] = []
    add = lambda kind, text: befunde.append((kind, text))  # noqa: E731

    log("install.sh als Benutzer in leerem $HOME (zweimal)")
    r1 = wenter(f"cd {REPO_IN} && {ENV_J} ./install.sh 2>&1")
    if r1.returncode:
        add("bad", f"install.sh bricht ab (Exit {r1.returncode}):\n" + r1.stdout[-1500:])
    else:
        add("ok", "install.sh verlinkt in leeres $HOME (echtes stow von Arch)")
        before = wenter(snapshot_cmd()).stdout
        r2 = wenter(f"cd {REPO_IN} && {ENV_J} ./install.sh 2>&1")
        after = wenter(snapshot_cmd()).stdout
        if r2.returncode or before != after:
            diff = sorted(set(before.splitlines()) ^ set(after.splitlines()))
            add("bad", "zweiter Lauf von install.sh ändert ~: " + "; ".join(diff[:10] or [r2.stdout[-400:]]))
        else:
            add("ok", f"zweiter Lauf ändert nichts in ~ ({len(after.splitlines())} Einträge)")
    links = [d for d in XDG_DIRS if wenter(f"test -L /home/jason/{d}").returncode == 0]
    if links:
        add("bad", f"Sammelordner sind Links ins Repo (Programme schrieben ins Repo): {links}")
    else:
        add("ok", f"Sammelordner bleiben echte Ordner ({', '.join('~/' + d for d in XDG_DIRS)})")

    log("User-Units: systemd-analyze verify")
    r = wenter(f"cd /home/jason/.config/systemd/user && {ENV_J} systemd-analyze verify --man=no --user "
               "$(ls *.service *.timer *.socket 2>/dev/null | grep -v '@') 2>&1")
    noise = ("Failed to connect", "not booted", "/run/systemd", "Read-only file system")
    lines = [l for l in r.stdout.splitlines() if l.strip() and not any(n in l for n in noise)]
    add("bad" if lines else "ok", "systemd-analyze verify (eigene User-Units)" + (":\n" + "\n".join(lines) if lines else ""))

    log("Eigene Werkzeuge auf dem frischen System")
    for c in FRESH_CMDS:
        r = wenter(f"cd /home/jason && {ENV_J} PATH=/home/jason/.local/bin:/usr/local/bin:/usr/bin timeout 120 {c} 2>&1")
        problems = crash_lines(r.stdout)
        if r.returncode not in (0, 1, 10):
            problems.append(f"Exit {r.returncode}")
        if "--json" in c and not problems:
            try:
                json.loads(r.stdout[r.stdout.index("{"):] if "{" in r.stdout else r.stdout)
            except ValueError:
                problems.append("keine gültige JSON-Ausgabe")
        add("bad" if problems else "ok", f"{c}: " + ("; ".join(dict.fromkeys(problems))[:600] if problems
                                                    else f"läuft (Exit {r.returncode})"))
    _rm_tree(WORK)
    return print_befunde(befunde)


# ── bootstrap.sh wie per curl | bash ─────────────────────────────
SRC_IN = "/srv/dotfiles"   # „GitHub“: Arbeitsstand als Git-Repo, bootstrap.sh klont per file://
# --voll: AUR (makepkg läuft nicht als root) und Flatpak (GB-Downloads) nur protokollieren
LOG_SHIM = """#!/bin/bash
printf '%s\\n' "$*" >> /var/log/archprobe-{name}.log
"""
ENV_BOOT = (f"{ENV_J} DOTFILES_URL=file://{SRC_IN} BOOTSTRAP_ALS_ROOT=1 "
            "PATH=/home/jason/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/bin")


def cmd_bootstrap(voll: bool) -> int:
    build_rootfs()
    log("Wegwerf-Kopie des Rootfs, Repo als „GitHub“ unter " + SRC_IN)
    fresh_work(SRC_IN)
    if voll:
        for name in ("yay", "flatpak"):
            f = WORK / "usr/local/bin" / name
            f.write_text(LOG_SHIM.replace("{name}", name))
            f.chmod(0o755)
    r = wenter("useradd -U jason && mkdir -p /home/jason")
    if r.returncode:
        raise ProbeUnmoeglich("Benutzer im Container ließ sich nicht anlegen: " + r.stdout[-300:])
    befunde: list[tuple[str, str]] = []
    add = lambda kind, text: befunde.append((kind, text))  # noqa: E731
    args = "--ja" + ("" if voll else " --nur-links")
    log(f"1. Aufruf: cat bootstrap.sh | bash -s -- {args}" + (" (ganze pkglist.txt, dauert)" if voll else ""))
    r1 = wenter(f"cd /home/jason && cat {SRC_IN}/bootstrap.sh | {ENV_BOOT} bash -s -- {args} 2>&1")
    out1 = r1.stdout
    if r1.returncode:
        add("bad", f"1. Aufruf bricht ab (Exit {r1.returncode}):\n" + out1[-2000:])
    elif "Schlüsselbund" not in out1:
        add("bad", "1. Aufruf endet nicht mit dem Hinweis auf Neustart/Login vor dem Schritt daten:\n" + out1[-800:])
    else:
        add("ok", "1. Aufruf (per Pipe wie curl | bash): pruefen → grundpakete → repo → installieren, "
                  "wartet dann auf Neustart/Login")
    for c in crash_lines(out1):
        add("bad", f"1. Aufruf: {c}")
    have = wenter("pacman -Q git base-devel").returncode == 0
    add("ok" if have else "bad", "grundpakete: git und base-devel mit echtem pacman installiert" if have
        else "grundpakete: git/base-devel fehlen danach")
    if voll:
        missing = wenter(f"pacman -T $(grep -v '^\\s*#' {SRC_IN}/packages/pkglist.txt)").stdout.split()
        add("bad" if missing else "ok", "pkglist.txt mit echtem pacman installiert" +
            (f" – fehlt: {missing}" if missing else " (ohne Datei-Konflikte, alle Hooks liefen)"))
        aur = wenter("cat /var/log/archprobe-yay.log 2>/dev/null").stdout.strip()
        add("ok" if aur else "bad", "AUR-Teil aufgerufen (Attrappe): yay " + (aur.splitlines()[0] if aur else "fehlt"))

    log("2. Aufruf nach „Neustart“ (ohne Sitzung: --ohne-daten), dann status")
    r2 = wenter(f"cd /home/jason && {ENV_BOOT} bash {REPO_IN}/bootstrap.sh --ja --ohne-daten 2>&1")
    if r2.returncode:
        add("bad", f"2. Aufruf bricht ab (Exit {r2.returncode}):\n" + r2.stdout[-1500:])
    else:
        add("ok", "2. Aufruf macht beim Schritt daten weiter und schließt ab (dotdoctor läuft)")
    for c in crash_lines(r2.stdout):
        add("bad", f"2. Aufruf: {c}")
    st = wenter(f"cd /home/jason && {ENV_BOOT} bash {REPO_IN}/bootstrap.sh status 2>&1").stdout
    open_steps = re.findall(r"·\x1b\[0m (\w+)\s+offen|· (\w+)\s+offen", st)
    if open_steps:
        add("bad", f"bootstrap.sh status zeigt offene Schritte: {open_steps}")
    else:
        add("ok", "bootstrap.sh status: alle Schritte erledigt")
    for c in crash_lines(st):
        add("bad", f"status: {c}")
    links = [d for d in XDG_DIRS if wenter(f"test -L /home/jason/{d}").returncode == 0]
    if links:
        add("bad", f"Sammelordner sind Links ins Repo: {links}")
    _rm_tree(WORK)
    return print_befunde(befunde)


# ── alles + Bericht ───────────────────────────────────────────────
PROBEN = ["pakete", "befehle", "system", "home", "bootstrap"]
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def bericht(results: list[tuple[str, int, str]], stand: str) -> str:
    """Markdown-Bericht (für PR-Kommentare/Issues): je Probe Status und Befundzeilen (✓/⚠/✗)."""
    sym = {0: "✓", 1: "✗", 2: "–"}
    lines = [f"## Arch-Probe – {stand}", "", "| Probe | Ergebnis |", "|---|---|"]
    for name, rc, _ in results:
        lines.append(f"| `{name}` | {sym.get(rc, '✗')} {('grün', 'Befund', 'nicht möglich')[min(rc, 2)]} |")
    for name, rc, out in results:
        lines += ["", f"### {name}", ""]
        body = [l for l in ANSI.sub("", out).splitlines() if l[:1] in "✓⚠✗" or l.startswith("archprobe:")]
        extra = [l for l in ANSI.sub("", out).splitlines() if l.startswith(("   ", "/", "nftables", "dotdoctor"))]
        lines += [f"- {l}" for l in body] or ["- (keine Ausgabe)"]
        if rc == 1 and extra:
            lines += ["", "```", *extra[:40], "```"]
    return "\n".join(lines) + "\n"


def cmd_alles(voll: bool, md: str | None) -> int:
    results = []
    for p in PROBEN:
        log(f"── {p} ──")
        args = [p] + (["--voll"] if voll and p == "bootstrap" else [])
        r = subprocess.run([sys.executable, __file__, *args], capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        if r.returncode == 2:
            sys.stdout.write(r.stderr)
        results.append((p, r.returncode, r.stdout + (r.stderr if r.returncode == 2 else "")))
    stand = subprocess.run(["git", "-C", str(ROOT), "describe", "--always", "--dirty"], capture_output=True,
                           text=True).stdout.strip() or "?"
    text = bericht(results, f"Repo-Stand {stand}")
    if md:
        Path(md).write_text(text, encoding="utf-8")
        log(f"Bericht: {md}")
    rcs = {rc for _, rc, _ in results}
    return 1 if rcs - {0, 2} else (2 if 2 in rcs else 0)


def print_befunde(befunde: list[tuple[str, str]]) -> int:
    fail = 0
    for kind, text in befunde:
        sym = {"ok": "\033[32m✓\033[0m", "bad": "\033[31m✗\033[0m", "warn": "\033[33m⚠\033[0m"}[kind]
        print(f"{sym} {text}")
        fail |= kind == "bad"
    return 1 if fail else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("rootfs"); p.add_argument("--neu", action="store_true")
    p = sub.add_parser("shell"); p.add_argument("befehl", nargs=argparse.REMAINDER)
    p = sub.add_parser("pakete"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("befehle"); p.add_argument("--json", action="store_true")
    sub.add_parser("system")
    sub.add_parser("home")
    p = sub.add_parser("bootstrap"); p.add_argument("--voll", action="store_true")
    p = sub.add_parser("alles"); p.add_argument("--voll", action="store_true")
    p.add_argument("--bericht", metavar="DATEI", help="Markdown-Bericht schreiben")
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
        if a.cmd == "befehle":
            return cmd_befehle(a.json)
        if a.cmd == "system":
            return cmd_system()
        if a.cmd == "home":
            return cmd_home()
        if a.cmd == "bootstrap":
            return cmd_bootstrap(a.voll)
        if a.cmd == "alles":
            return cmd_alles(a.voll, a.bericht)
    except ProbeUnmoeglich as e:
        print(f"archprobe: Probe nicht möglich: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
