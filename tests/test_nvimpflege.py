"""nvimpflege: Plugins gegen lazy-lock.json, Mason, Rechtschreibung (bin/.local/bin/nvimpflege).

Wichtig ist, dass ein abweichender oder fehlender Plugin-Stand als Befund kommt (sonst startet der frische Rechner
mit anderen Plugins als das Repo), der Vertreter von darknord kein Fehlalarm ist und restore eine kaputte
Rechtschreib-Antwort nicht als .spl ablegt.
"""
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import _env

TOOL = _env.ROOT / "bin/.local/bin/nvimpflege"
_loader = importlib.machinery.SourceFileLoader("nvimpflege", str(TOOL))
nvimpflege = importlib.util.module_from_spec(importlib.util.spec_from_loader("nvimpflege", _loader))
_loader.exec_module(nvimpflege)

A, B, C = "a" * 40, "b" * 40, "c" * 40


def plugin(lazy: Path, name: str, commit: str, als_ref: bool = False, packed: bool = False) -> None:
    git = lazy / name / ".git"
    git.mkdir(parents=True)
    if not als_ref:
        (git / "HEAD").write_text(commit + "\n")
        return
    (git / "HEAD").write_text("ref: refs/heads/main\n")
    if packed:
        (git / "packed-refs").write_text(f"# pack-refs\n{commit} refs/heads/main\n")
    else:
        (git / "refs/heads").mkdir(parents=True)
        (git / "refs/heads/main").write_text(commit + "\n")


class StandTest(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp())
        self.config, self.data, self.repo = t / "config/nvim", t / "data/nvim", t / "repo"
        (self.config / "lua/plugins").mkdir(parents=True)
        (self.config / "ftplugin").mkdir()
        self.repo.mkdir()
        self.lock({"lazy.nvim": A, "darknord.nvim": B, "nord.nvim": C, "foo.nvim": B})
        (self.config / "lua/plugins/mason.lua").write_text(
            'return { opts = { ensure_installed = {\n  "lua-language-server",\n  -- "stylua",\n  "gopls", -- Go\n} } }\n')
        (self.config / "ftplugin/markdown.lua").write_text('vim.opt_local.spelllang = "de,en"\n')
        # Rechtschreibung aus dem nvim-Runtime nicht mitzählen
        p = mock.patch.object(nvimpflege, "spell_orte", lambda c, d: [d / "site/spell"])
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(nvimpflege.shutil, "which", lambda n: "/usr/bin/" + n)   # npm, tree-sitter … da
        p.start()
        self.addCleanup(p.stop)

    def lock(self, eintraege):
        (self.config / "lazy-lock.json").write_text(json.dumps(
            {n: {"branch": "main", "commit": c} for n, c in eintraege.items()}))

    def stand(self):
        return nvimpflege.stand(self.config, self.data, self.repo)

    def test_alles_auf_dem_lock_stand(self):
        lazy = self.data / "lazy"
        plugin(lazy, "lazy.nvim", A)
        plugin(lazy, "nord.nvim", C, als_ref=True)          # darknord fehlt, Vertreter ist da → kein Befund
        plugin(lazy, "foo.nvim", B, als_ref=True, packed=True)
        for m in ("lua-language-server", "gopls"):
            (self.data / "mason/packages" / m).mkdir(parents=True)
        for s in ("de", "en"):
            (self.data / "site/spell").mkdir(parents=True, exist_ok=True)
            (self.data / f"site/spell/{s}.utf-8.spl").write_bytes(b"VIMspell")
        s = self.stand()
        self.assertTrue(s["ok"], s["befunde"])
        self.assertEqual(s["plugins"]["ok"], 3)
        self.assertEqual(s["hinweise"], [])
        self.assertEqual(s["mason"]["soll"], ["lua-language-server", "gopls"])   # auskommentiertes stylua nicht

    def test_fehlend_und_abweichend_sind_befunde(self):
        lazy = self.data / "lazy"
        plugin(lazy, "lazy.nvim", B)                        # anderer Commit
        plugin(lazy, "darknord.nvim", B)
        s = self.stand()
        self.assertFalse(s["ok"])
        text = "\n".join(s["befunde"])
        self.assertIn("1 Plugins fehlen: foo.nvim", text)
        self.assertIn(f"lazy.nvim {B[:7]} statt {A[:7]}", text)
        self.assertNotIn("nord.nvim,", text)

    def test_nichts_installiert(self):
        s = self.stand()
        self.assertEqual(s["befunde"], ["Plugins noch nicht installiert → nvimpflege restore"])
        self.assertFalse(any("Mason" in h for h in s["hinweise"]))     # Mason erst nach den Plugins anmahnen
        self.assertTrue(any("de.utf-8.spl, en.utf-8.spl" in h for h in s["hinweise"]))

    def test_ohne_lock(self):
        (self.config / "lazy-lock.json").unlink()
        s = self.stand()
        self.assertFalse(s["ok"])
        self.assertIn("keine lazy-lock.json", s["befunde"][0])

    def test_lock_im_repo_geaendert(self):
        # Config als stow-Link ins Repo: Änderung am Lock (Lazy update) ist ein Hinweis, kein Befund
        cfg = self.repo / "nvim/.config/nvim"
        cfg.parent.mkdir(parents=True)
        os.rename(self.config, cfg)
        self.config.symlink_to(cfg)
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(git[:3] + ["init", "-q"], check=True)
        subprocess.run(git + ["add", "."], check=True)
        subprocess.run(git + ["commit", "-qm", "x"], check=True)
        self.assertFalse(self.stand()["lock_geaendert"])
        self.lock({"lazy.nvim": B})
        plugin(self.data / "lazy", "lazy.nvim", B)
        s = self.stand()
        self.assertTrue(s["ok"])
        self.assertTrue(s["lock_geaendert"])
        self.assertTrue(any("nicht committet" in h for h in s["hinweise"]))


class VoraussetzungenTest(unittest.TestCase):
    def test_nur_fuer_fehlende_werkzeuge(self):
        ohne = {"npm", "tree-sitter"}
        which = lambda n: None if n in ohne else "/usr/bin/" + n   # noqa: E731
        v = nvimpflege.voraussetzungen(["gopls", "prettier", "html-lsp"], ["prettier", "html-lsp"], which)
        self.assertEqual([(x["befehl"], x["werkzeuge"]) for x in v],
                         [("npm", ["prettier", "html-lsp"]), ("tree-sitter", [])])
        self.assertIn("Mason kann prettier, html-lsp nicht installieren", v[0]["folge"])
        # alles installiert: fehlendes npm ist egal, Treesitter bleibt
        v = nvimpflege.voraussetzungen(["prettier"], [], which)
        self.assertEqual([x["befehl"] for x in v], ["tree-sitter"])


class AntwortAttrappe(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class RestoreTest(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp())
        self.config, self.data = t / "config/nvim", t / "data/nvim"
        self.config.mkdir(parents=True)
        (self.config / "lazy-lock.json").write_text(json.dumps({"lazy.nvim": {"commit": A}}))
        (self.config / "ftplugin").mkdir()
        (self.config / "ftplugin/markdown.lua").write_text('vim.opt_local.spelllang = "de"\n')
        p = mock.patch.dict(os.environ, {"NVIMPFLEGE_CONFIG": str(self.config), "NVIMPFLEGE_DATA": str(self.data)})
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(nvimpflege, "spell_orte", lambda c, d: [d / "site/spell"])
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(nvimpflege.shutil, "which", lambda n: "/usr/bin/" + n)
        p.start()
        self.addCleanup(p.stop)
        self.aufrufe = []

    def run_fake(self, cmd, **kw):
        self.aufrufe.append((cmd, kw["env"]))
        if "+Lazy! restore" in cmd:
            plugin(self.data / "lazy", "lazy.nvim", A)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def test_restore_holt_plugins_und_spell(self):
        url = []

        def oeffne(u, timeout):
            url.append(u)
            return AntwortAttrappe(b"VIMspell\x32rest")
        out = io.StringIO()
        with redirect_stdout(out):
            rc = nvimpflege.restore(False, True, self.run_fake, oeffne)
        self.assertEqual(rc, 0, out.getvalue())
        self.assertEqual(url, ["https://ftp.nluug.nl/pub/vim/runtime/spell/de.utf-8.spl"])
        self.assertTrue((self.data / "site/spell/de.utf-8.spl").read_bytes().startswith(b"VIMspell"))
        cmd, env = self.aufrufe[0]
        self.assertIn("let g:loaded_spellfile_plugin = 1", cmd)      # headless darf nie auf „Download? [y/N]“ warten
        self.assertEqual(env["NVIM_PROBE"], "1")                     # Mason/Treesitter nicht nebenbei
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")

    def test_kaputte_spell_antwort_wird_nicht_abgelegt(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = nvimpflege.restore(False, True, self.run_fake, lambda u, timeout: AntwortAttrappe(b"<html>"))
        self.assertEqual(rc, 1)
        self.assertFalse((self.data / "site/spell/de.utf-8.spl").exists())
        spell = self.data / "site/spell"
        self.assertEqual(list(spell.iterdir()) if spell.exists() else [], [])   # keine Reste

    def test_probe_aendert_nichts(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = nvimpflege.restore(True, False, self.run_fake, None)
        self.assertEqual(rc, 0)
        self.assertEqual(self.aufrufe, [])
        self.assertIn("[probe] Plugins auf den Stand", out.getvalue())
        self.assertIn("de", out.getvalue())


class ProbeAttrappe:
    """Statt tests/nvim_probe.py: kein nvim, Ergebnis vorgegeben."""
    class ProbeUnmoeglich(Exception):
        pass

    def __init__(self, ok):
        self.ok, self.gepruefte = ok, []

    def netz(self):
        return True

    def umgebung(self, tmp, nord):
        return {"XDG_CONFIG_HOME": str(tmp / "config")}

    def probe(self, config, lock):
        self.gepruefte.append(json.loads(lock.read_text()))
        return {"ok": self.ok, "befunde": [] if self.ok else ["Error detected: kaputt"], "warnungen": []}


class UpdateTest(unittest.TestCase):
    """update übernimmt den neuen Lock nur nach bestandener Probe und sichert den alten; zurueck holt ihn wieder."""

    def setUp(self):
        t = Path(tempfile.mkdtemp())
        self.repo_lock = t / "repo/lazy-lock.json"           # Ziel des stow-Links
        self.repo_lock.parent.mkdir()
        self.repo_lock.write_text(json.dumps({"a.nvim": {"commit": A}}))
        self.config = t / "config/nvim"
        self.config.mkdir(parents=True)
        (self.config / "lazy-lock.json").symlink_to(self.repo_lock)
        self.state = t / "state"
        env = {"NVIMPFLEGE_CONFIG": str(self.config), "NVIMPFLEGE_DATA": str(t / "data"),
               "NVIMPFLEGE_STATE": str(self.state), "NVIMPFLEGE_REPO": str(t / "repo")}
        for p in (mock.patch.dict(os.environ, env), mock.patch.object(nvimpflege.shutil, "which", lambda n: "/x/" + n),
                  mock.patch.object(nvimpflege, "restore", lambda *a, **k: 0)):
            p.start()
            self.addCleanup(p.stop)

    def lazy_update(self, neu):
        def run(cmd, **kw):
            self.assertIn("+Lazy! update", cmd)
            lock = Path(kw["env"]["XDG_CONFIG_HOME"]) / "nvim/lazy-lock.json"
            self.assertFalse(lock.is_symlink())                 # Kopie, nie die Repo-Datei
            lock.write_text(json.dumps(neu))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return run

    def update(self, ok, neu, nur_pruefen=False):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = nvimpflege.update(nur_pruefen, self.lazy_update(neu), ProbeAttrappe(ok))
        return rc, out.getvalue()

    def test_bestandene_probe_wird_uebernommen_und_zurueck_geht(self):
        rc, out = self.update(True, {"a.nvim": {"commit": B}, "n.nvim": {"commit": C}})
        self.assertEqual(rc, 0, out)
        self.assertIn(f"a.nvim: {A[:7]} → {B[:7]}", out)
        self.assertIn("n.nvim: neu", out)
        self.assertTrue((self.config / "lazy-lock.json").is_symlink())    # Link bleibt, Inhalt neu
        self.assertEqual(nvimpflege.lies_lock(self.repo_lock), {"a.nvim": B, "n.nvim": C})
        self.assertEqual(len(nvimpflege.sicherungen()), 1)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(nvimpflege.zurueck(False), 0)
        self.assertEqual(nvimpflege.lies_lock(self.repo_lock), {"a.nvim": A})
        self.assertEqual(nvimpflege.sicherungen(), [])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(nvimpflege.zurueck(False), 1)                  # keine Sicherung mehr

    def test_gescheiterte_probe_aendert_nichts(self):
        vorher = self.repo_lock.read_text()
        rc, out = self.update(False, {"a.nvim": {"commit": B}})
        self.assertEqual(rc, 1)
        self.assertIn("bleibt unverändert", out)
        self.assertEqual(self.repo_lock.read_text(), vorher)
        self.assertEqual(nvimpflege.sicherungen(), [])
        self.assertEqual(len(list(self.state.glob("abgelehnt-*.json"))), 1)

    def test_probe_option_und_nichts_neu(self):
        vorher = self.repo_lock.read_text()
        rc, out = self.update(True, {"a.nvim": {"commit": B}}, nur_pruefen=True)
        self.assertEqual((rc, self.repo_lock.read_text()), (0, vorher))
        rc, out = self.update(True, {"a.nvim": {"commit": A}})
        self.assertEqual(rc, 0)
        self.assertIn("nichts zu übernehmen", out)


class DotdoctorTest(unittest.TestCase):
    """Abschnitt „Neovim“ in dotdoctor: alles nur ⚠, Zusammenfassung bei gutem Stand."""

    @classmethod
    def setUpClass(cls):
        lo = importlib.machinery.SourceFileLoader("dotdoctor_nvim", str(_env.ROOT / "bin/.local/bin/dotdoctor"))
        cls.dd = importlib.util.module_from_spec(importlib.util.spec_from_loader("dotdoctor_nvim", lo))
        lo.exec_module(cls.dd)

    def test_befunde_und_zusammenfassung(self):
        gut = {"nvim": True, "befunde": [], "hinweise": [], "plugins": {"ok": 62},
               "mason": {"soll": ["a", "b"], "fehlt": []}, "rechtschreibung": {"soll": ["de", "en"], "fehlt": []}}
        self.assertEqual(self.dd.nvim_findings(gut),
                         [("ok", "Neovim: 62 Plugins auf dem Lock-Stand, Mason 2/2, Rechtschreibung de, en", "")])
        schlecht = dict(gut, befunde=["2 Plugins fehlen: x, y → nvimpflege restore"], hinweise=["Mason …"])
        f = self.dd.nvim_findings(schlecht)
        self.assertEqual([z[0] for z in f], ["warn", "warn"])
        self.assertEqual(self.dd.aktion_fuer("Neovim", f[0][1]), "nvim-restore")
        self.assertEqual(self.dd.nvim_findings({"nvim": False})[0][0], "ok")


class CliTest(unittest.TestCase):
    def test_aufrufe(self):
        for argv, rc in ((["--help"], 0), (["--falsch"], 2), (["restore", "--json"], 2), (["weg"], 2),
                         (["--probe"], 2), (["update", "--json"], 2), (["zurueck", "--ohne-mason"], 2)):
            with self.subTest(argv=argv), redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(nvimpflege.main(argv), rc)


if __name__ == "__main__":
    unittest.main()
