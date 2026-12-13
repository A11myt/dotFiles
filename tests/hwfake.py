"""Nachgebautes /sys und /proc für hwprofil (HWPROFIL_ROOT): T470, AMD-Desktop mit NVIDIA, AMD-Laptop."""
from pathlib import Path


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
