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
from test_dotdrift import dotdrift, inst, kinds, lists
from test_install import InstallBase

TOOL = _env.ROOT / "bin/.local/bin/hwprofil"
_loader = importlib.machinery.SourceFileLoader("hwprofil", str(TOOL))
_spec = importlib.util.spec_from_loader("hwprofil", _loader)
hwprofil = importlib.util.module_from_spec(_spec)
_loader.exec_module(hwprofil)


class FakeSys:
    """Baut die Teile von /sys und /proc nach, die hwprofil liest."""

    def __init__(self, root: Path):
        self.root = root

    def write(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text + "\n")

    def cpu(self, vendor: str, model: str) -> "FakeSys":
        self.write("proc/cpuinfo", f"processor\t: 0\nvendor_id\t: {vendor}\nmodel name\t: {model}\n\n"
                                   f"processor\t: 1\nvendor_id\t: {vendor}\nmodel name\t: {model}")
        return self

    def pci(self, slot: str, cls: str, vendor: str, driver: str = "", boot: bool = False) -> "FakeSys":
        d = f"sys/bus/pci/devices/{slot}"
        self.write(f"{d}/class", cls)
        self.write(f"{d}/vendor", vendor)
        self.write(f"{d}/device", "0x1234")
        if boot:
            self.write(f"{d}/boot_vga", "1")
        if driver:
            (self.root / f"sys/bus/pci/drivers/{driver}").mkdir(parents=True, exist_ok=True)
            (self.root / d / "driver").symlink_to(f"../../../bus/pci/drivers/{driver}")
        return self

    def battery(self, name: str, threshold: bool = False, scope: str = "") -> "FakeSys":
        d = f"sys/class/power_supply/{name}"
        self.write(f"{d}/type", "Battery")
        self.write(f"{d}/model_name", "01AV419")
        if scope:
            self.write(f"{d}/scope", scope)
        if threshold:
            self.write(f"{d}/charge_control_end_threshold", "80")
        return self

    def mains(self) -> "FakeSys":
        self.write("sys/class/power_supply/AC/type", "Mains")
        return self

    def backlight(self, name: str) -> "FakeSys":
        self.write(f"sys/class/backlight/{name}/max_brightness", "100")
        return self

    def connector(self, name: str) -> "FakeSys":
        self.write(f"sys/class/drm/{name}/status", "connected")
        return self

    def dmi(self, vendor: str, product: str, version: str = "") -> "FakeSys":
        self.write("sys/class/dmi/id/sys_vendor", vendor)
        self.write("sys/class/dmi/id/product_name", product)
        self.write("sys/class/dmi/id/product_version", version)
        return self


def t470(fs: FakeSys) -> FakeSys:
    return (fs.cpu("GenuineIntel", "Intel(R) Core(TM) i5-7300U CPU @ 2.60GHz")
            .pci("0000:00:02.0", "0x030000", "0x8086", "i915", boot=True)
            .pci("0000:00:1f.3", "0x040300", "0x8086", "snd_hda_intel")
            .battery("BAT0", threshold=True).battery("BAT1", threshold=True).mains()
            .backlight("intel_backlight").backlight("acpi_video0")
            .connector("card1").connector("card1-eDP-1").connector("card1-HDMI-A-1").connector("card1-DP-1")
            .dmi("LENOVO", "20HD000MGE", "ThinkPad T470"))


def amd_nvidia_desktop(fs: FakeSys) -> FakeSys:
    return (fs.cpu("AuthenticAMD", "AMD Ryzen 7 5800X 8-Core Processor")
            .pci("0000:01:00.0", "0x030000", "0x10de", "nvidia", boot=True)
            .pci("0000:01:00.1", "0x040300", "0x10de", "snd_hda_intel")
            .battery("hidpp_battery_0", scope="Device")        # Funkmaus – kein Laptop-Akku
            .connector("card0-DP-1").connector("card0-HDMI-A-1")
            .dmi("Micro-Star International Co., Ltd.", "MS-7C91", "1.0"))


def amd_laptop(fs: FakeSys) -> FakeSys:
    return (fs.cpu("AuthenticAMD", "AMD Ryzen 7 7840U")
            .pci("0000:c1:00.0", "0x030000", "0x1002", "amdgpu", boot=True)
            .battery("BAT1").mains()
            .backlight("acpi_video0").backlight("amdgpu_bl1")
            .connector("card1-eDP-1")
            .dmi("Framework", "Laptop 13 (AMD Ryzen 7040Series)", "A7"))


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


class InstallHw(InstallBase):
    def test_pakete_fuer_die_hardware(self):
        t470(FakeSys(Path(self.root) / "hw"))
        self.env["HWPROFIL_ROOT"] = str(self.root / "hw")
        out = self.ok("--packages")
        self.assertIn("Pakete für diese Hardware (cpu-intel gpu-intel akku akku-ladegrenze", out)
        hw = [c for c in self.log("sudo") if c.startswith("pacman -S --needed --noconfirm intel-ucode")]
        self.assertEqual(hw, ["pacman -S --needed --noconfirm intel-ucode intel-media-driver vulkan-intel "
                              "lib32-vulkan-intel"])

    def test_ohne_merkmale(self):
        self.env["HWPROFIL_ROOT"] = str(self.root / "leer")
        out = self.ok("--packages")
        self.assertIn("Pakete für diese Hardware (keine Merkmale erkannt)", out)


if __name__ == "__main__":
    unittest.main()
