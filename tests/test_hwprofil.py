"""hwprofil: Hardware-Erkennung aus einem nachgebauten /sys und /proc (T470, AMD-Desktop mit NVIDIA, AMD-Laptop),
Merkmale von Hand, Pakete aus packages/hw/, und wie install.sh --packages und dotdrift pakete sie nutzen."""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _env
from test_dotdoctor import dotdoctor
from test_dotdrift import dotdrift, inst, kinds, lists
from test_install import InstallBase
from hwfake import FakeSys, amd_laptop, amd_nvidia_desktop, t470

TOOL = _env.ROOT / "bin/.local/bin/hwprofil"
_loader = importlib.machinery.SourceFileLoader("hwprofil", str(TOOL))
_spec = importlib.util.spec_from_loader("hwprofil", _loader)
hwprofil = importlib.util.module_from_spec(_spec)
_loader.exec_module(hwprofil)


class Detect(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        self.fs = FakeSys(self.base / "root")
        self.conf = self.base / "config/hwprofil/merkmale"
        self.patch(ROOT=str(self.base / "root"), CONFIG=self.conf, STATE=self.base / "state/hwprofil/profil.json")

    def patch(self, **kw):
        for k, v in kw.items():
            old = getattr(hwprofil, k)
            setattr(hwprofil, k, v)
            self.addCleanup(setattr, hwprofil, k, old)

    def test_t470(self):
        p = t470(self.fs) and hwprofil.detect()
        self.assertEqual(p["merkmale"], ["cpu-intel", "gpu-intel", "akku", "akku-ladegrenze", "bildschirm-intern",
                                         "helligkeit", "thinkpad"])
        self.assertEqual(p["modell"], "LENOVO ThinkPad T470")
        self.assertEqual(p["bildschirm_intern"], "eDP-1")
        self.assertEqual(p["helligkeit"], "intel_backlight")     # nicht die ACPI-Firmware-Schnittstelle
        self.assertEqual([g["treiber"] for g in p["gpus"]], ["i915"])   # Soundkarte zählt nicht
        self.assertEqual([b["name"] for b in p["akkus"]], ["BAT0", "BAT1"])

    def test_desktop_amd_nvidia(self):
        p = amd_nvidia_desktop(self.fs) and hwprofil.detect()
        self.assertEqual(p["merkmale"], ["cpu-amd", "gpu-nvidia"])   # Maus-Akku macht keinen Laptop
        self.assertEqual(p["bildschirm_intern"], "")
        self.assertEqual(p["helligkeit"], "")

    def test_amd_laptop_nimmt_treiber_backlight(self):
        p = amd_laptop(self.fs) and hwprofil.detect()
        self.assertEqual(p["merkmale"], ["cpu-amd", "gpu-amd", "akku", "bildschirm-intern", "helligkeit"])
        self.assertEqual(p["helligkeit"], "amdgpu_bl1")

    def test_hybrid_haupt_gpu_zuerst(self):
        self.fs.cpu("GenuineIntel", "i7").pci("0000:01:00.0", "0x030200", "0x10de", "nvidia") \
            .pci("0000:00:02.0", "0x030000", "0x8086", "i915", boot=True)
        p = hwprofil.detect()
        self.assertEqual([g["hersteller"] for g in p["gpus"]], ["intel", "nvidia"])
        self.assertEqual(p["merkmale"], ["cpu-intel", "gpu-intel", "gpu-nvidia"])

    def test_leeres_system(self):
        p = hwprofil.detect()
        self.assertEqual(p["merkmale"], [])
        self.assertEqual(p["modell"], "?")

    def test_von_hand(self):
        amd_nvidia_desktop(self.fs)
        self.conf.parent.mkdir(parents=True)
        self.conf.write_text("# eGPU wird nicht erkannt\n+gpu-amd\n-gpu-nvidia  # Treiber von Hand\n+quatsch\n")
        p = hwprofil.detect()
        self.assertEqual(p["merkmale"], ["cpu-amd", "gpu-amd"])
        self.assertEqual(p["erkannt"], ["cpu-amd", "gpu-nvidia"])
        self.assertEqual(p["von_hand"], {"plus": ["gpu-amd"], "minus": ["gpu-nvidia"], "unbekannt": ["+quatsch"]})

    def test_pakete_je_merkmal_ohne_doppelte(self):
        hw = {"cpu-intel": ["intel-ucode"], "gpu-intel": ["vulkan-intel", "mesa-utils"], "gpu-amd": ["mesa-utils"]}
        self.assertEqual(hwprofil.packages_for(["cpu-intel", "gpu-intel", "gpu-amd", "akku"], hw),
                         ["intel-ucode", "vulkan-intel", "mesa-utils"])

    def test_repo_listen_passen_zu_merkmalen(self):
        hw = hwprofil.hw_lists(_env.ROOT)
        self.assertTrue(hw, "packages/hw/ fehlt")
        self.assertEqual(sorted(set(hw) - set(hwprofil.MERKMALE)), [], "Liste ohne passendes Merkmal")
        self.assertIn("intel-ucode", hw["cpu-intel"])
        # GPU-Pakete gehören nicht (mehr) in die allgemeine Liste
        repo = set(dotdrift.read_list(_env.ROOT / "packages/pkglist.txt"))
        self.assertEqual(sorted(repo & {p for v in hw.values() for p in v}), [])

    def test_speichern(self):
        t470(self.fs)
        path = hwprofil.save(hwprofil.detect())
        self.assertEqual(json.loads(path.read_text())["bildschirm_intern"], "eDP-1")


class Cli(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        t470(FakeSys(self.base / "root"))
        self.env = {**os.environ, "HWPROFIL_ROOT": str(self.base / "root"), "XDG_CONFIG_HOME": str(self.base / "c"),
                    "XDG_STATE_HOME": str(self.base / "s"), "DOTFILES_REPO": str(_env.ROOT)}

    def run_tool(self, *args):
        return subprocess.run([sys.executable, str(TOOL), *args], env=self.env, capture_output=True, text=True)

    def test_anzeige(self):
        r = self.run_tool()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ThinkPad T470", r.stdout)
        self.assertIn("BAT1 01AV419 – Ladegrenze einstellbar", r.stdout)

    def test_merkmale_hat_pakete(self):
        self.assertIn("akku-ladegrenze", self.run_tool("merkmale").stdout.split())
        self.assertEqual(self.run_tool("hat", "thinkpad").returncode, 0)
        self.assertEqual(self.run_tool("hat", "gpu-nvidia").returncode, 1)
        self.assertEqual(self.run_tool("hat", "gpu-voodoo").returncode, 2)
        pkgs = self.run_tool("pakete").stdout.split()
        self.assertIn("intel-ucode", pkgs)
        self.assertIn("vulkan-intel", pkgs)
        self.assertNotIn("nvidia-utils", pkgs)
        self.assertEqual(self.run_tool("quatsch").returncode, 2)

    def test_json_und_speichern(self):
        self.assertEqual(json.loads(self.run_tool("--json").stdout)["helligkeit"], "intel_backlight")
        r = self.run_tool("speichern")
        self.assertTrue((self.base / "s/hwprofil/profil.json").exists(), r.stderr)


class DotdriftHw(unittest.TestCase):
    HW = {"cpu-intel": ["intel-ucode"], "gpu-nvidia": ["nvidia-utils"], "gpu-intel": ["vulkan-intel"]}

    def test_hw_pakete_sind_nicht_neu(self):
        found, _ = dotdrift.package_drift(lists(["git"]), inst(["git", "intel-ucode", "nvidia-utils"], flatpak=[]),
                                          [], self.HW, {"cpu-intel"})
        self.assertEqual(found, [])     # auch nvidia-utils: bekannt, nur nicht für diesen Rechner vorgesehen

    def test_fehlt_nur_fuer_eigene_merkmale(self):
        found, _ = dotdrift.package_drift(lists(["git"]), inst(["git"], flatpak=[]), [], self.HW,
                                          {"cpu-intel", "gpu-intel"})
        self.assertEqual(kinds(found), [("fehlt", "intel-ucode", "hw/cpu-intel.txt"),
                                        ("fehlt", "vulkan-intel", "hw/gpu-intel.txt")])

    def test_write_laesst_hw_listen_in_ruhe(self):
        found, _ = dotdrift.package_drift(lists(["git"]), inst(["git", "neu"], flatpak=[]), [], self.HW, {"cpu-intel"})
        new = dotdrift.updated_lists(lists(["git"]), found)
        self.assertEqual(new["pkglist.txt"], ["git", "neu"])
        self.assertEqual(sorted(new), ["aur.txt", "flatpak.txt", "pkglist.txt"])


class DotdoctorHw(unittest.TestCase):
    HW = {"cpu-intel": ["intel-ucode"], "gpu-intel": ["intel-media-driver", "vulkan-intel"],
          "gpu-nvidia": ["nvidia-utils"]}

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        self.dri = self.base / "dri"
        self.dri.mkdir()
        (self.dri / "iHD_drv_video.so").touch()
        for k, v in {"ROOT": str(self.base / "sys"), "CONFIG": self.base / "conf"}.items():
            old = getattr(hwprofil, k)
            setattr(hwprofil, k, v)
            self.addCleanup(setattr, hwprofil, k, old)

    def find(self, prof, saved="gleich", installed=("intel-ucode", "intel-media-driver", "vulkan-intel")):
        saved = prof if saved == "gleich" else saved
        return dotdoctor.hardware_findings(prof, saved, None if installed is None else set(installed), self.HW,
                                           self.dri)

    def test_t470_alles_gut(self):
        t470(FakeSys(self.base / "sys"))
        found = self.find(hwprofil.detect())
        self.assertEqual([f[0] for f in found], ["ok", "ok"], found)
        self.assertIn("LENOVO ThinkPad T470: cpu-intel gpu-intel", found[0][1])

    def test_fehlende_pakete_mit_befehl(self):
        t470(FakeSys(self.base / "sys"))
        found = self.find(hwprofil.detect(), installed=("vulkan-intel",))
        warn = [f for f in found if f[0] == "warn"]
        self.assertEqual(len(warn), 1)
        self.assertIn("intel-media-driver, intel-ucode", warn[0][1])
        self.assertIn("sudo pacman -S --needed intel-media-driver intel-ucode", warn[0][2])
        self.assertIn("grub-mkconfig", warn[0][2])

    def test_umzug_auf_neue_hardware(self):
        t470(FakeSys(self.base / "alt"))
        hwprofil.ROOT = str(self.base / "alt")
        saved = hwprofil.detect()
        hwprofil.ROOT = str(self.base / "sys")
        amd_nvidia_desktop(FakeSys(self.base / "sys"))
        found = self.find(hwprofil.detect(), saved=saved, installed=None)
        msgs = [f[1] for f in found if f[0] == "warn"]
        self.assertTrue(any("Hardware hat sich seit dem letzten Hyprland-Start geändert (neu: cpu-amd gpu-nvidia, weg:"
                            in m for m in msgs), msgs)
        self.assertTrue(any("VA-API-Treiber nvidia fehlt" in m for m in msgs), msgs)

    def test_ohne_profil_und_gpu_ohne_treiber(self):
        FakeSys(self.base / "sys").cpu("AuthenticAMD", "x").pci("0000:01:00.0", "0x030000", "0x10de")
        found = self.find(hwprofil.detect(), saved=None, installed=())
        msgs = " | ".join(f[1] for f in found if f[0] == "warn")
        self.assertIn("kein gespeichertes Hardware-Profil", msgs)
        self.assertIn("Grafik nvidia (0000:01:00.0) ohne Kerneltreiber", msgs)
        self.assertIn("Pakete für diese Hardware fehlen: nvidia-utils", msgs)

    def test_nouveau_statt_nvidia(self):
        FakeSys(self.base / "sys").pci("0000:01:00.0", "0x030000", "0x10de", "nouveau")
        found = self.find(hwprofil.detect(), installed=None)
        self.assertIn("NVIDIA läuft mit nouveau", " ".join(f[1] for f in found))


class InstallHw(InstallBase):
    def stdin_lists(self) -> list[list[str]]:
        return [p.read_text().split() for p in sorted(self.home.glob("pacman-stdin.*"))]

    def test_pakete_fuer_die_hardware_in_einer_transaktion(self):
        out = self.ok("--packages")      # InstallBase: T470
        self.assertIn("+ 4 für diese Hardware: cpu-intel gpu-intel akku akku-ladegrenze", out)
        calls = [c for c in self.log("sudo") if c.startswith("pacman -S ")]
        self.assertEqual(calls, ["pacman -S --needed --noconfirm -"], "pkglist und Hardware: genau ein pacman-Aufruf")
        (pkgs,) = self.stdin_lists()
        repo = dotdrift.read_list(self.repo / "packages/pkglist.txt")
        self.assertEqual(pkgs, repo + ["intel-ucode", "intel-media-driver", "vulkan-intel", "lib32-vulkan-intel"])

    def test_system_ohne_ladegrenze_ueberspringt_akkudatei(self):
        amd_nvidia_desktop(FakeSys(Path(self.root) / "desktop"))
        self.env["HWPROFIL_ROOT"] = str(self.root / "desktop")
        out = self.ok("--system")
        self.assertIn("übersprungen: /etc/tmpfiles.d/battery-thresholds.conf (nur mit Merkmal akku-ladegrenze", out)
        self.assertFalse((self.root / "etc/tmpfiles.d/battery-thresholds.conf").exists())
        self.assertFalse(any("tmpfiles" in c for c in self.log("sudo")))
        self.assertTrue((self.root / "etc/nftables.conf").exists())      # alles andere wie immer

    def test_system_mit_ladegrenze(self):
        self.ok("--system")      # InstallBase: T470
        self.assertTrue((self.root / "etc/tmpfiles.d/battery-thresholds.conf").exists())
        self.assertIn("systemd-tmpfiles --create /etc/tmpfiles.d/battery-thresholds.conf", self.log("sudo"))

    def test_dotdrift_etc_folgt_der_hardware(self):
        self.ok("--system")
        etc = dotdrift.etc_drift(self.repo / "system", str(self.root), str(self.home), {"cpu-amd"})
        self.assertEqual(etc, [])
        (self.root / "etc/tmpfiles.d/battery-thresholds.conf").unlink()
        self.assertEqual(dotdrift.etc_drift(self.repo / "system", str(self.root), str(self.home), {"cpu-amd"}), [])
        missing = dotdrift.etc_drift(self.repo / "system", str(self.root), str(self.home), {"akku-ladegrenze"})
        self.assertEqual([(i["kind"], i["name"]) for i in missing],
                         [("fehlt", "/etc/tmpfiles.d/battery-thresholds.conf")])
        # Hardware unbekannt (hwprofil läuft nicht) → wie früher alles prüfen
        self.assertEqual(len(dotdrift.etc_drift(self.repo / "system", str(self.root), str(self.home), None)), 1)

    def test_ohne_merkmale(self):
        self.env["HWPROFIL_ROOT"] = str(self.root / "leer")
        out = self.ok("--packages")
        self.assertIn("+ 0 für diese Hardware: keine Merkmale erkannt", out)
        (pkgs,) = self.stdin_lists()
        self.assertEqual(pkgs, dotdrift.read_list(self.repo / "packages/pkglist.txt"))


if __name__ == "__main__":
    unittest.main()
