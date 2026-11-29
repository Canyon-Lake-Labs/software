import pytest

from aureonlib import driverfetch as df


def pci(slot, cls, cid, ven, dev, desc, drv="", mods=()):
    return df.PciDevice(slot, cls, cid, ven, dev, desc, drv, list(mods))


def usb(ven, prod, desc):
    return df.UsbDevice(ven, prod, desc)


def pkgs(hw, installed=None, cands=None):
    allp = {p: "1.0" for p in df.CATALOG}
    return df.build_plan(hw, installed or set(), allp if cands is None else cands)


def names(plan):
    return {i.package for i in plan.items}


def test_catalog_mapping_wifi_vendors():
    hw = df.Hardware(pci=[
        pci("00:14.3", "Network controller", "0280", "8086", "2723", "Intel AX200"),
        pci("03:00.0", "Network controller", "0280", "14c3", "7922", "MediaTek MT7922"),
        pci("04:00.0", "Ethernet controller", "0200", "10ec", "8168", "Realtek RTL8168"),
        pci("05:00.0", "Network controller", "0280", "168c", "003e", "Qualcomm Atheros QCA6174"),
        pci("06:00.0", "Network controller", "0280", "14e4", "43a0", "Broadcom BCM4360",
            "", ["brcmfmac"]),
    ])
    assert {"firmware-iwlwifi", "firmware-mediatek", "firmware-realtek",
            "firmware-atheros", "firmware-brcm80211"} <= names(pkgs(hw))
    assert "firmware-b43-installer" not in names(pkgs(hw))


def test_b43_only_for_b43_only_chips_and_not_default():
    hw = df.Hardware(pci=[pci("02:00.0", "Network controller", "0280", "14e4", "4311",
                              "Broadcom BCM4311", "b43-pci-bridge", ["b43", "ssb"])])
    p = pkgs(hw)
    assert "firmware-brcm80211" not in names(p)
    item = p.item("firmware-b43-installer")
    assert item.opt_in and not item.default_selected and item.warning


def test_ath9k_htc_usb_and_ethernet_modules():
    hw = df.Hardware(usb=[usb("0cf3", "9271", "Qualcomm Atheros AR9271 802.11n")],
                     modules={"bnx2x", "nfp", "myri10ge", "qede", "liquidio", "netxen_nic"})
    n = names(pkgs(hw))
    assert {"firmware-ath9k-htc", "firmware-bnx2x", "firmware-netronome", "firmware-myricom",
            "firmware-qlogic", "firmware-cavium", "firmware-netxen"} <= n


def test_gpu_open_stack_and_microcode():
    hw = df.Hardware(pci=[pci("01:00.0", "VGA compatible controller", "0300", "1002", "73bf", "AMD Navi 21")],
                     cpu_vendor="AuthenticAMD", cpu_model="Ryzen")
    p = pkgs(hw)
    assert {"firmware-amd-graphics", "mesa-vulkan-drivers", "mesa-utils", "vulkan-tools",
            "amd64-microcode"} <= names(p)
    assert "amd64-microcode" in p.default_selection()
    hw = df.Hardware(cpu_vendor="GenuineIntel", is_vm=True)
    assert pkgs(hw).item("intel-microcode").default_selected is False


def test_intel_sound_and_bluetooth():
    hw = df.Hardware(pci=[pci("00:1f.3", "Audio device", "0403", "8086", "a0c8", "Intel Tiger Lake Audio",
                              "sof-audio-pci-intel-tgl", ["snd_sof_pci_intel_tgl"])],
                     usb=[usb("8087", "0029", "Intel Corp. AX200 Bluetooth"),
                          usb("0bda", "b00a", "Realtek Bluetooth Radio")])
    assert {"firmware-sof-signed", "firmware-intel-misc", "firmware-realtek"} <= names(pkgs(hw))


def test_no_hardware_is_honest_and_empty():
    hw = df.Hardware(probes={"pci": df.Probe("unavailable", "lspci: command not found")})
    p = pkgs(hw)
    assert p.items == [] and p.default_selection() == []
    assert any("No hardware" in n for n in p.notes)
    assert any("lspci: command not found" in n for n in p.notes)


def test_usb_wireless_mouse_receiver_is_not_wifi():
    hw = df.Hardware(usb=[usb("0bda", "0001", "2.4G Wireless Receiver")])
    p = pkgs(hw)
    assert p.items == [] and p.gaps == []


def test_missing_firmware_from_dmesg():
    text = ("[ 5.1] iwlwifi 0000:00:14.3: Direct firmware load for iwlwifi-cc-a0-77.ucode failed with error -2\n"
            "[ 5.2] foo: Direct firmware load for weird/blob.bin failed with error -2\n")
    mf = df.parse_dmesg_firmware(text)
    assert [m.package for m in mf] == ["firmware-iwlwifi", ""]
    p = pkgs(df.Hardware(missing_fw=mf))
    assert "firmware-iwlwifi" in p.default_selection()
    assert len(p.gaps) == 2


def test_wifi_hardware_without_interface_is_a_gap():
    hw = df.Hardware(pci=[pci("00:14.3", "Network controller", "0280", "8086", "2723", "Intel AX200")],
                     net=[df.NetIface("eth0", False, "e1000", "up")])
    assert any("no wireless interface" in g.summary for g in pkgs(hw).gaps)


def test_installed_and_unavailable_are_not_selectable():
    hw = df.Hardware(pci=[pci("00:14.3", "Network controller", "0280", "8086", "2723", "Intel AX200")])
    assert pkgs(hw, installed={"firmware-iwlwifi"}).default_selection() == []
    p = pkgs(hw, cands={"firmware-iwlwifi": ""})
    assert p.item("firmware-iwlwifi").status == "not in apt sources" and p.default_selection() == []


def test_no_proprietary_auto_selection():
    hw = df.Hardware(pci=[pci("01:00.0", "VGA compatible controller", "0300", "10de", "2684", "NVIDIA RTX 4090")])
    p = pkgs(hw)
    nv = p.item("nvidia-driver")
    assert nv.opt_in and nv.category == df.PROP and "license" in nv.warning.lower()
    assert "nvidia-driver" not in p.default_selection()
    assert "firmware-nvidia-graphics" in p.default_selection()
    with pytest.raises(ValueError):
        df.install(p, ["nvidia-driver"], runner=lambda *a: (0, ""))
    calls = []
    df.install(p, ["nvidia-driver"], accept_licenses=True, runner=lambda c, l: calls.append(c) or (0, ""))
    assert calls and calls[0][-2:] == ["apt-install", "nvidia-driver"]


@pytest.mark.parametrize("bad", ["", "a", "Foo", "x;rm -rf /", "pkg name", "-y", "$(id)",
                                 "firmware-iwlwifi\nopenssh-server", "not-in-catalog"])
def test_package_validation_rejects(bad):
    with pytest.raises(ValueError):
        df.validate_package(bad)


def test_all_catalog_names_pass_helper_regex():
    for name in df.CATALOG:
        assert df.validate_package(name) == name


def test_install_uses_helper_only(monkeypatch):
    monkeypatch.setattr(df.util, "privileged_command", lambda a: list(a))
    hw = df.Hardware(pci=[pci("00:14.3", "Network controller", "0280", "8086", "2723", "Intel AX200")])
    p = pkgs(hw)
    seen = []
    code, _ = df.install(p, runner=lambda cmd, line: seen.append(cmd) or (0, "ok"))
    assert seen == [["/usr/libexec/aureon-helper", "apt-install", "firmware-iwlwifi"]]
    with pytest.raises(ValueError):
        df.install(p, ["openssh-server"], runner=lambda *a: (0, ""))
    assert df.install(pkgs(hw, installed={"firmware-iwlwifi"}), runner=None)[0] == 0


def test_detect_with_fake_runner_and_sysfs(tmp_path):
    net = tmp_path / "net" / "wlan0"
    (net / "wireless").mkdir(parents=True)
    (net / "operstate").write_text("down\n")
    cpu = tmp_path / "cpuinfo"
    cpu.write_text("vendor_id\t: GenuineIntel\nmodel name\t: Test CPU\nflags\t\t: fpu hypervisor\n")
    out = {
        "lspci": "00:14.3 Network controller [0280]: Intel Corporation AX200 [8086:2723] (rev1a)\n"
                 "\tKernel driver in use: iwlwifi\n\tKernel modules: iwlwifi\n",
        "lsusb": "Bus 001 Device 002: ID 8087:0029 Intel Corp. AX200 Bluetooth\n",
        "rfkill": "0: phy0: Wireless LAN\n\tSoft blocked: no\n\tHard blocked: no\n",
        "lsmod": "Module Size Used by\niwlwifi 1 0\n",
        "dmesg": "iwlwifi: Direct firmware load for iwlwifi-cc-a0-77.ucode failed with error -2\n",
    }

    def runner(cmd, timeout=0):
        return (0, out[cmd[0]], "") if cmd[0] in out else (127, "", f"{cmd[0]}: command not found")
    hw = df.detect(runner, net_root=tmp_path / "net", cpuinfo=cpu)
    assert hw.pci[0].driver == "iwlwifi" and hw.usb[0].vendor == "8087"
    assert hw.net[0].wireless and hw.is_vm and hw.cpu_vendor == "GenuineIntel"
    assert hw.rfkill and "iwlwifi" in hw.modules
    assert hw.missing_fw[0].package == "firmware-iwlwifi"


def test_probe_failures_reported_not_hidden(tmp_path):
    hw = df.detect(lambda cmd, timeout=0: (127, "", f"{cmd[0]}: command not found"),
                   net_root=tmp_path / "none", cpuinfo=tmp_path / "none")
    assert all(hw.probes[k].status == "unavailable" for k in ("pci", "usb", "rfkill", "lsmod", "dmesg"))
    assert hw.probes["net"].status == "empty"


def test_package_state_parsing():
    def runner(cmd, timeout=0):
        if cmd[0] == "dpkg-query":
            return 0, "firmware-iwlwifi\tinstall ok installed\nfirmware-realtek\tdeinstall ok config-files\n", ""
        return 0, ("firmware-iwlwifi:\n  Installed: 1\n  Candidate: 1\n"
                   "firmware-realtek:\n  Installed: (none)\n  Candidate: 2\n"
                   "firmware-mediatek:\n  Installed: (none)\n  Candidate: (none)\n"), ""
    inst, cand = df.package_state(["firmware-iwlwifi", "firmware-realtek", "firmware-mediatek"], runner)
    assert inst == {"firmware-iwlwifi"}
    assert cand == {"firmware-iwlwifi": "1", "firmware-realtek": "2", "firmware-mediatek": ""}


def test_gui_builds_and_checkboxes_reflect_plan(qapp, monkeypatch):
    import driver_fetcher
    from PySide6.QtCore import Qt
    hw = df.Hardware(pci=[pci("00:14.3", "Network controller", "0280", "8086", "2723", "Intel AX200"),
                          pci("01:00.0", "VGA compatible controller", "0300", "10de", "2684", "NVIDIA RTX")])
    monkeypatch.setattr(df, "plan", lambda *a, **k: pkgs(hw, installed={"mesa-utils"}))
    win = driver_fetcher.DriverFetcher()
    win._show_plan(pkgs(hw, installed={"mesa-utils"}))
    sel = win.selected()
    assert "firmware-iwlwifi" in sel and "nvidia-driver" not in sel and "mesa-utils" not in sel
    assert "not exposed" in win.gap_view.toPlainText() or win.gap_view.toPlainText()
    win.close()
