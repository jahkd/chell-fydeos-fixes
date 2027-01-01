#!/usr/bin/env python3
"""Audio fix and test tool: Google CHELL Chromebook on FydeOS (Intel AVS).

Run:  sudo python3 -I chell_audio.py [options]

  (no options)   guided: fix, then test each part and ask what you heard
  --auto         no questions, only quiet automatic checks
  --tones        with --auto, also play quiet test tones
  --check        report only, change nothing
  --tests        tests only
  --uninstall    remove the fix
  --no-tests     fix only
  --skip LIST    speakers,mic,headphones,headsetmic,hdmi,bluetooth
  --report FILE  report location (default: Downloads)
  --root DIR     sandbox: write files under DIR, touch no hardware

Answers during tests: y = worked, n = did not, s = skip, a = skip all.
Made for CHELL with FydeOS. On other machines it only reports.
Needs Python 3.5+ (included in FydeOS) and the system
tools xz, amixer, arecord, speaker-test, cras_test_client.
"""
import math, os, re, subprocess, sys, time   # standard library only

ORIG_SHA = "5f21330a2b894a0a0cd730ff62a8d935bf8c981cbd69d6e50431cde9b1390b6a"
MAXGAIN = "2147483647"
os.environ["PATH"] += ":/sbin:/usr/sbin:/bin:/usr/bin:/usr/local/bin"
os.environ["LC_ALL"] = "C"


def sh(*cmd, data=None, timeout=20):
    """Run a command; return (exit code, output). Never raises."""
    try:
        p = subprocess.run(cmd, input=data, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).decode(errors="replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


def read(path, default=""):
    try:
        with open(path, errors="replace") as f:
            return f.read().strip()
    except OSError:
        return default


def write(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), mode=0o755, exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    os.chmod(path, mode)
    os.chmod(os.path.dirname(path), 0o755)


def which(name):
    for d in os.environ["PATH"].split(":"):
        if os.access(os.path.join(d, name), os.X_OK):
            return os.path.join(d, name)
    return None


def entries(folder, pattern):
    try:
        return [os.path.join(folder, n) for n in sorted(os.listdir(folder))
                if re.match(pattern, n)]
    except OSError:
        return []


def copy(src, dst):
    with open(src, "rb") as f:
        write(dst, f.read())


def unxz(path):
    """Decompress with the xz program, or Python's lzma if xz is missing."""
    if which("xz"):
        p = subprocess.run(["xz", "-dc", path], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE)
        if p.returncode:
            raise ValueError("cannot decompress " + path)
        return p.stdout
    try:
        import lzma
    except ImportError:
        raise ValueError("neither xz nor Python lzma is available")
    with lzma.open(path) as f:
        return f.read()


def sha256(data):
    code, out = sh("sha256sum", data=data)
    return out.split()[0] if code == 0 else ""


def u32(data, at):
    return int.from_bytes(data[at:at + 4], "little")


# ------------------------------------------------------------ sound profiles
def block(name, body):
    return "%s {\n%s}\n" % (name, "".join("\t%s\n" % l for l in body))


def sequence(name, card, controls):
    lines = ["%s [" % name]
    if controls:
        lines.append('\tcdev "hw:%s"' % card)
        lines += ['\tcset "name=\'%s\' %s"' % c for c in controls]
    return lines + ["]"]


def device(name, card, values, on=(), off=()):
    body = ["Value {"] + ['\t%s "%s"' % v for v in values] + ["}"]
    body += sequence("EnableSequence", card, on) + sequence("DisableSequence", card, off)
    return block('SectionDevice."%s".0' % name, body)


def verb(card, controls, full):
    body = ["Value {", '\tFullySpecifiedUCM "1"', "}"] if full else []
    body += sequence("EnableSequence", card, controls) + sequence("DisableSequence", card, ())
    return block("SectionVerb", body)


def profiles(pcm):
    """pcm: {card: (playback_dev, capture_dev)} found on this system."""
    head = pcm.get("avsnau8825", (1, 1))
    mic = pcm.get("avsdmic", (None, 2))
    jack = "avs_nau8825 Headset Jack"
    return {
        "avs_ssm4567": verb("avsssm4567", [("DSP Volume", MAXGAIN)], False)
        + device("Speaker", "avsssm4567",
                 [("CoupledMixers", "Left Master,Right Master")]),
        "avs_nau8825": verb("avsnau8825", [("DAC Oversampling Rate", "128"),
                                           ("Frontend PGA Volume", "21")], True)
        + device("Headphone", "avsnau8825",
                 [("PlaybackPCM", "hw:avsnau8825,%d" % head[0]),
                  ("PlaybackMixerElem", "Headphone"),
                  ("JackDev", jack), ("JackSwitch", "2")],
                 [("Headphone Jack Switch", "on")], [("Headphone Jack Switch", "off")])
        + device("Mic", "avsnau8825",
                 [("CapturePCM", "hw:avsnau8825,%d" % head[1]),
                  ("CaptureMixerElem", "Mic"),
                  ("JackDev", jack), ("JackSwitch", "4")],
                 [("Headset Mic Switch", "on")], [("Headset Mic Switch", "off")]),
        "avs_dmic": verb("avsdmic", [("DMIC Volume", MAXGAIN)], True)
        + device("Internal Mic", "avsdmic",
                 [("CapturePCM", "hw:avsdmic,%d" % mic[1])]),
    }


# max_volume: 1/100 dB below the amplifier's +24 dB maximum, so 100% = 0 dB
CRAS_LIMIT = ("[Default]\n  volume_curve = simple_step\n  volume_step = 50\n"
              "  max_volume = -2400\n")


class Tool:
    def __init__(self, a):
        self.a = a
        self.root = a.root.rstrip("/")
        self.results = []
        self.skip = set(filter(None, a.skip.split(",")))
        self.skip_all = False
        self.limit_ok = False   # set only after the 0 dB limit is measured
        self.was_ro = False
        try:
            self.tty = open("/dev/tty", "r+b", buffering=0)
        except OSError:
            self.tty = None
        homes = ["/home/chronos/user"] + entries("/home/chronos", "u-")
        downloads = [h + "/MyFiles/Downloads" for h in homes
                     if os.path.isdir(h + "/MyFiles/Downloads")]
        path = a.report or os.path.join(downloads[0] if downloads else "/tmp",
                                        "chell-audio-report.txt")
        try:
            self.log = open(path, "w")
        except OSError:
            path = "/tmp/chell-audio-report.txt"
            self.log = open(path, "w")
        self.report = path
        cfg = sh("cros_config", "/audio/main", "cras-config-dir")
        cfg = cfg[1].strip() if cfg[0] == 0 else ""
        suf = sh("cros_config", "/audio/main", "ucm-suffix")
        self.suffix = "." + suf[1].strip() if suf[0] == 0 and suf[1].strip() else ""
        self.fw = "/lib/firmware/intel/avs"
        self.conf = self.root + "/etc/modprobe.d/snd-intel-dspcfg.conf"
        self.ucm = self.root + "/usr/share/alsa/ucm"
        self.crascfg = os.path.join(self.root + "/etc/cras", cfg, "avs_ssm4567")
        self.topology = self.root + self.fw + "/ssm4567-tplg.bin"
        self.shipped = self.fw + "/ssm4567-tplg.bin.xz"

    # ---------------- output and input
    def say(self, text=""):
        print(text, flush=True)
        self.log.write(text + "\n")
        self.log.flush()

    def head(self, text):
        self.say("\n== %s ==" % text)

    def result(self, name, status, detail):
        self.results.append((status, name, detail))
        self.say("  [%s] %s: %s" % (status, name, detail))

    def prompt(self, text):
        self.tty.write(text.encode())
        return self.tty.readline().decode(errors="replace").strip().lower()

    def ask(self, question):
        if self.a.auto or self.skip_all or not self.tty:
            return "s"
        while True:
            r = self.prompt(question + " [y/n/s/a] ")
            if r in ("y", "n", "s", "a"):
                self.log.write("  Q: %s -> %s\n" % (question.strip(), r))
                self.skip_all = self.skip_all or r == "a"
                return r

    def confirm(self, question):
        return True if self.a.auto else self.ask(question) == "y"

    def pause(self, text):
        if self.tty and not self.a.auto and not self.skip_all:
            self.prompt(text + "  Press Enter. ")

    # ---------------- detection
    def cards(self):
        return re.findall(r"^\s*\d+ \[(\S+)\s*\]", read("/proc/asound/cards"), re.M)

    def pcms(self):
        """{card id: (playback device, capture device)}"""
        out = {}
        for line in read("/proc/asound/pcm").splitlines():
            m = re.match(r"(\d+)-(\d+):", line.strip())
            if not m:
                continue
            card = read("/proc/asound/card%d/id" % int(m.group(1)))
            play, cap = out.get(card, (None, None))
            dev = int(m.group(2))
            if "playback" in line and play is None:
                play = dev
            if "capture" in line and cap is None:
                cap = dev
            out[card] = (play, cap)
        return {c: (p if p is not None else 1, q if q is not None else 1)
                for c, (p, q) in out.items()}

    def driver(self):
        return read("/sys/module/snd_intel_dspcfg/parameters/dsp_driver", "unknown")

    def root_options(self):
        return sh("findmnt", "-no", "OPTIONS", "/")[1].strip()

    def detect(self):
        osr = dict(l.split("=", 1) for l in
                   (read("/etc/os-release") + "\n" + read("/etc/lsb-release")).splitlines()
                   if "=" in l)
        self.product = read("/sys/class/dmi/id/product_name", "unknown")
        self.head("System")
        for k, v in (
                ("machine", read("/sys/class/dmi/id/sys_vendor") + " " + self.product),
                ("os", "%s %s" % (osr.get("PRETTY_NAME", "?"),
                                  osr.get("CHROMEOS_RELEASE_VERSION", ""))),
                ("kernel", os.uname().release),
                ("audio PCI", "%s %s" % (read("/sys/bus/pci/devices/0000:00:1f.3/vendor"),
                                         read("/sys/bus/pci/devices/0000:00:1f.3/device"))),
                ("driver", "dsp_driver=%s (4 = Intel AVS)" % self.driver()),
                ("root fs", self.root_options()),
                ("cards", " ".join(self.cards())),
                ("ucm dir", self.ucm), ("cras config", self.crascfg)):
            self.say("  %-12s %s" % (k, v))

    # ---------------- system changes
    def writable(self):
        if self.root or "rw" in self.root_options().split(","):
            return True
        self.say("  / is read-only; remounting read-write")
        if sh("mount", "-o", "remount,rw", "/")[0] == 0:
            self.was_ro = True
            return True
        self.say("  Could not remount. Rootfs verification may need removing:\n"
                 "  /usr/share/vboot/bin/make_dev_ssd.sh --remove_rootfs_verification\n"
                 "  then reboot. This tool does not do that for you.")
        return False

    def patched(self):
        """Return the shipped topology with one field changed: ops.info 257 -> 1."""
        d = bytearray(unxz(self.shipped))
        hits = [m.start() for m in re.finditer(rb"DSP Volume\0", d)
                if u32(d, m.start() - 4) == 1
                and all(u32(d, m.start() + k) == 257 for k in (48, 52, 56))]
        if len(hits) != 1:
            raise ValueError("topology differs from the one this fix was made for")
        at = hits[0] + 56
        d[at:at + 4] = (1).to_bytes(4, "little")
        self.say("  patched one field at offset %d (sha256 %s...)"
                 % (at, sha256(bytes(d))[:16]))
        return bytes(d)

    def set_driver_conf(self):
        old = read(self.conf)
        if old and not os.path.exists(self.conf + ".orig"):
            copy(self.conf, self.conf + ".orig")
        line = "options snd_intel_dspcfg dsp_driver=4"
        new, n = re.subn(r"^options snd_intel_dspcfg.*$", line, old, flags=re.M)
        write(self.conf, (new if n else (old + "\n" + line).lstrip()) + "\n")

    def restart_audio(self):
        if self.root:
            return
        if sh("restart", "cras")[0] != 0:
            self.say("  could not restart audio; reboot before testing")
        time.sleep(5)

    def temporary_load(self):
        self.head("Method 1: temporary load (gone after a reboot)")
        write("/tmp/fw/intel/avs/ssm4567-tplg.bin", self.patched())
        with open("/sys/module/firmware_class/parameters/path", "w") as f:
            f.write("/tmp/fw")
        sh("modprobe", "-r", "snd_soc_avs_ssm4567")
        sh("modprobe", "snd_soc_avs_ssm4567")
        time.sleep(3)
        if "avsssm4567" in self.cards():
            self.quiet_amps()
            self.result("temporary load", "PASS", "speaker card appeared")
            return True
        log = [l for l in sh("dmesg")[1].splitlines()
               if re.search("ssm4567|topology|widget", l, re.I)]
        self.say("\n".join(log[-12:]))
        self.result("temporary load", "FAIL", "no speaker card (kernel log above)")
        return False

    def quiet_amps(self):
        for c in ("Left Master", "Right Master"):
            sh("amixer", "-q", "-c", "avsssm4567", "sset", c, "--", "-30dB")

    def install(self):
        self.head("Install (permanent)")
        if not self.writable():
            return False
        try:
            data = self.patched()
            for card, body in profiles(self.pcms()).items():
                d = os.path.join(self.ucm, card + self.suffix)
                write("%s/%s%s.conf" % (d, card, self.suffix),
                      'SectionUseCase."HiFi" {\n\tFile "HiFi.conf"\n\tComment "Default"\n}\n')
                write(d + "/HiFi.conf", body)
            write(self.crascfg, CRAS_LIMIT)
            write(self.topology, data)   # kernel prefers this over the .xz
            self.set_driver_conf()
        except (OSError, ValueError) as e:
            self.result("install", "FAIL", str(e))
            return False
        os.sync()
        self.restart_audio()
        self.result("install", "PASS",
                    "topology, sound profiles, volume limit, driver setting")
        return True

    def uninstall(self):
        self.head("Uninstall")
        if not self.confirm("Remove the fix? Speakers and mic stop after a reboot."):
            return
        if not self.writable():
            return
        for f in (self.topology, self.crascfg):
            if os.path.exists(f):
                os.remove(f)
        for card in profiles({}):
            d = os.path.join(self.ucm, card + self.suffix)
            for f in entries(d, ".*[.]conf$"):
                os.remove(f)
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
        if os.path.exists(self.conf + ".orig"):
            copy(self.conf + ".orig", self.conf)
        os.sync()
        self.restart_audio()
        self.result("uninstall", "PASS", "removed; reboot to finish")

    def verify_files(self):
        self.head("Installed files")
        try:
            same = self.patched() == open(self.topology, "rb").read()
            sha = sha256(unxz(self.shipped))
        except (OSError, ValueError) as e:
            return self.result("topology", "FAIL", str(e))
        self.result("patched topology", "PASS" if same else "FAIL",
                    "matches a fresh patch" if same else "differs")
        self.result("shipped topology", "PASS" if sha == ORIG_SHA else "NOTE",
                    "unchanged original" if sha == ORIG_SHA else "a different version")
        for card, body in profiles(self.pcms()).items():
            path = os.path.join(self.ucm, card + self.suffix, "HiFi.conf")
            ok = read(path) == body.strip()
            self.result("profile " + card, "PASS" if ok else "FAIL",
                        "as expected" if ok else "missing or different")
        ok = read(self.crascfg) == CRAS_LIMIT.strip()
        self.result("volume limit file", "PASS" if ok else "FAIL", self.crascfg)
        ok = "dsp_driver=4" in "".join(
            l for l in read(self.conf).splitlines() if l.startswith("options"))
        self.result("driver setting", "PASS" if ok else "FAIL", "dsp_driver=4 saved")

    # ---------------- audio helpers
    def server(self):
        return sh("cras_test_client", "--dump_server_info")[1]

    def nodes(self, kind):
        """[(id, plugged, active)] for output nodes of one type."""
        text = self.server().split("Output Nodes:")[-1].split("Input Devices:")[0]
        out = []
        for line in text.splitlines():
            f = line.split()
            if len(f) > 6 and kind in f and f[1].endswith(":0"):
                out.append((f[1], f[4] == "yes", "*" in line))
        return out

    def node(self, kind, need_plugged=True):
        for ident, plugged, _ in self.nodes(kind):
            if plugged or not need_plugged:
                return ident
        return None

    def active_node(self):
        text = self.server().split("Output Nodes:")[-1].split("Input Devices:")[0]
        for line in text.splitlines():
            if "*" in line and len(line.split()) > 1:
                return line.split()[1]
        return None

    def volume(self):
        m = re.search(r"System Volume \(0-100\): (\d+)", self.server())
        return m.group(1) if m else None

    def cras(self, *args):
        sh("cras_test_client", *args)

    def gain_db(self, control):
        m = re.findall(r"\[(-?[\d.]+)dB\]",
                       sh("amixer", "-c", "avsssm4567", "sget", control)[1])
        return float(m[-1]) if m else None

    def tone(self, channel):
        """Play a quiet test tone; True if the player ran."""
        return sh("speaker-test", "-D", "default", "-c", "2", "-s", str(channel),
           "-t", "sine", "-f", "440", "-S", "20", "-l", "1", timeout=8)[0] == 0

    def startup_gain(self, name, card, control):
        """Report a gain as found, before any test touches it."""
        out = sh("amixer", "-c", card, "cget", "name=" + control)[1]
        m = re.search(r": values=(\d+)", out)
        ok = bool(m) and m.group(1) != "0"
        self.result(name, "PASS" if ok else "FAIL",
                    "gain was already set" if ok else
                    "gain was 0 or unreadable: startup profile did not apply")

    def jack(self, name):
        return ": values=on" in sh("amixer", "-c", "avsnau8825", "cget",
                                   "iface=CARD,name=%s" % name)[1]

    def level(self, card, dev, during=None):
        """Record 4 s, keep nothing. Returns (dBFS, percent non-zero) or None."""
        cmd = ["arecord", "-D", "hw:%s,%d" % (card, dev), "-f", "S16_LE", "-r",
               "48000", "-c", "2", "-d", "4", "-t", "raw", "-q"]
        p = None
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            if during:
                time.sleep(1)
                during()
            raw = p.communicate(timeout=15)[0]
        except (OSError, subprocess.TimeoutExpired):
            if p:
                p.kill()
            return None
        s = memoryview(raw[: len(raw) // 2 * 2]).cast("h")[48000:]  # skip start click
        if not s:
            return None
        mean = sum(s) / len(s)
        rms = math.sqrt(sum((x - mean) ** 2 for x in s) / len(s))
        db = 20 * math.log10(rms / 32768) if rms else -999.0
        return db, 100 * sum(1 for x in s if x) // len(s)

    # ---------------- tests
    def listen(self, name, node):
        old, vol = self.active_node(), self.volume()
        self.cras("--select_output", node)
        risky = name.startswith("speakers") and not self.limit_ok
        self.cras("--volume", "25" if risky else "45")
        try:
            if self.a.auto:
                if not self.a.tones:
                    return self.result(name, "SKIP", "listening test needs you")
                if not (self.tone(1) and self.tone(2)):
                    return self.result(name, "FAIL", "test tone could not be played")
                return self.result(name, "MANUAL", "tones played; nobody was asked")
            self.pause("  %s: a quiet tone plays LEFT, then RIGHT." % name)
            self.say("  left...")
            played = self.tone(1)
            self.say("  right...")
            if not (self.tone(2) and played):
                return self.result(name, "FAIL", "test tone could not be played")
            a = self.ask("  Did you hear it on BOTH sides?")
            if a == "n":
                self.say("  Method 2: one step louder, and reapply the gain.")
                self.cras("--volume", "45" if risky else "60")
                if name == "speakers":
                    sh("amixer", "-q", "-c", "avsssm4567", "cset",
                       "name=DSP Volume", MAXGAIN)
                self.tone(1)
                self.tone(2)
                a = self.ask("  Both sides now?")
            if a == "y":
                self.result(name, "PASS", "you heard left and right")
            elif a == "n":
                left = self.ask("  Did you hear the LEFT tone?")
                right = self.ask("  Did you hear the RIGHT tone?")
                self.result(name, "FAIL", "left=%s right=%s" % (left, right))
                self.say("  Push the plug fully in; try the headset on a phone.")
                if name == "headphones" and right == "n":
                    self.swap_test()
            else:
                self.result(name, "SKIP", "skipped")
        finally:
            if vol:
                self.cras("--volume", vol)
            if old:
                self.cras("--select_output", old)

    def swap_test(self):
        """Feed the left signal to the right ear to find where right is lost."""
        sh("amixer", "-q", "-c", "avsnau8825", "cset", "name=DACR Mux", "DACL")
        try:
            self.say("  Right ear now carries the left signal.")
            self.tone(1)
            a = self.ask("  Did the RIGHT ear play this time?")
        finally:
            sh("amixer", "-q", "-c", "avsnau8825", "cset", "name=DACR Mux", "DACR")
        if a == "y":
            self.say("  Earpiece and jack are fine: right is lost before the codec.")
        elif a == "n":
            self.say("  Still silent: suspect the headset, plug or jack.")

    def volume_limit(self, node):
        if any("RUNNING" in read(p) for p in
               [c + "/" + d + "/sub0/status" for c in entries("/proc/asound", "card[0-9]")
                for d in os.listdir(c) if re.match(r"pcm\d+p$", d)]):
            return self.result("volume limit", "SKIP",
                               "audio is playing; stop it and rerun --tests")
        old, vol = self.active_node(), self.volume()
        self.cras("--select_output", node)
        # A silent stream makes ChromeOS apply the volume, so it is safe to read.
        silent = subprocess.Popen(
            ["cras_test_client", "--playback_file", "/dev/zero", "--rate", "48000",
             "--num_channels", "2", "--duration_seconds", "4"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(1)
            self.cras("--volume", "100")
            time.sleep(1)
            left, right = self.gain_db("Left Master"), self.gain_db("Right Master")
        finally:
            self.cras("--volume", vol or "40")
            if old:
                self.cras("--select_output", old)
            try:
                silent.wait(timeout=10)
            except subprocess.TimeoutExpired:
                silent.kill()
        ok = None not in (left, right) and max(left, right) <= 0.5
        self.limit_ok = ok
        self.result("volume limit", "PASS" if ok else "FAIL",
                    "at 100%%: left %s dB, right %s dB" % (left, right)
                    + ("" if ok else " - keep volume at 50 or lower"))

    def test_mic(self, name, card, dev, control):
        x = self.level(card, dev)
        if control and (not x or x[1] < 50):
            self.say("  silent: method 2, reapply the gain while recording")

            def reapply():
                for v in (str(int(MAXGAIN) - 1), MAXGAIN):
                    sh("amixer", "-q", "-c", card, "cset", "name=" + control, v)
            x = self.level(card, dev, reapply)
        if not x or x[1] < 50:
            return self.result(name, "FAIL", "silence or device busy")
        a = "s"
        if not self.a.auto:
            a = self.ask("  A signal arrives. Does a recording in an app sound right?")
        detail = "signal %.1f dBFS" % x[0]
        if a == "n":
            return self.result(name, "FAIL", detail + " but sounds wrong")
        self.result(name, "PASS", detail + (", you confirmed it" if a == "y"
                                            else " (not listened to)"))

    def wanted(self, name, title):
        if self.skip_all or name in self.skip:
            self.result(name, "SKIP", "skipped")
            return False
        self.head(title)
        return True

    def tests(self):
        known = {"speakers", "mic", "headphones", "headsetmic", "hdmi", "bluetooth"}
        if self.skip - known:
            self.say("  unknown --skip names ignored: " + ", ".join(self.skip - known))
        if not which("cras_test_client"):
            return self.result("tests", "SKIP", "no cras_test_client")
        cards, pcm = self.cards(), self.pcms()
        if self.wanted("speakers", "Speakers"):
            node = self.node("INTERNAL_SPEAKER")
            if "avsssm4567" not in cards or not node:
                self.result("speakers", "FAIL", "no speaker card or output")
            else:
                self.result("speaker card", "PASS", "avs_ssm4567 present")
                self.startup_gain("speaker gain", "avsssm4567", "DSP Volume")
                self.volume_limit(node)
                self.listen("speakers", node)
        if self.wanted("mic", "Built-in microphone (level only; nothing is saved)"):
            if "avsdmic" not in cards:
                self.result("built-in mic", "FAIL", "no avs_dmic card")
            else:
                self.startup_gain("mic startup gain", "avsdmic", "DMIC Volume")
                sh("amixer", "-q", "-c", "avsdmic", "cset", "name=DMIC Volume", MAXGAIN)
                self.pause("  Talk near the screen for 4 seconds after this.")
                self.test_mic("built-in mic", "avsdmic", pcm["avsdmic"][1], "DMIC Volume")
        if self.wanted("headphones", "Headphones"):
            self.pause("  Plug in headphones now if you want them tested.")
            node = self.node("HEADPHONE")
            if self.jack("Headphone Jack") and node:
                self.listen("headphones", node)
            else:
                self.result("headphones", "SKIP", "nothing plugged in")
        if self.wanted("headsetmic", "Headset microphone"):
            if "avsnau8825" in cards and self.jack("Headset Mic Jack"):
                sh("amixer", "-q", "-c", "avsnau8825", "cset",
                   "name=Headset Mic Switch", "on")
                self.pause("  Talk into the headset mic for 4 seconds after this.")
                self.test_mic("headset mic", "avsnau8825", pcm["avsnau8825"][1], None)
            else:
                self.result("headset mic", "SKIP", "no headset mic plugged in")
        for name, kind, title, hint in (
                ("hdmi", "HDMI", "HDMI / DisplayPort audio",
                 "Connect a display with speakers if you have one."),
                ("bluetooth", "BLUETOOTH", "Bluetooth audio",
                 "Turn Bluetooth on and connect a speaker or headset if you have one.")):
            if not self.wanted(name, title):
                continue
            self.pause("  " + hint)
            if name == "bluetooth" and not entries("/sys/class/bluetooth", "hci"):
                self.result(name, "FAIL", "no adapter found")
                continue
            node = self.node(kind)
            if node:
                self.listen(name, node)
            else:
                self.result(name, "SKIP", "no device connected")

    # ---------------- main
    def run(self):
        a = self.a
        self.say("chell-audio report, %s"
                 % time.strftime("%Y-%m-%d %H:%M"))
        self.detect()
        cards = self.cards()
        if any(c.startswith("sklnau8825") for c in cards):
            self.say("ChromeOS's own CHELL audio driver is in use. Nothing to fix.")
            return 0
        if self.product != "Chell":
            self.say("\nNot a CHELL: no changes. Audio kernel log follows.")
            log = [l for l in sh("dmesg")[1].splitlines()
                   if re.search("snd|avs|sof|topology", l, re.I)]
            self.say("\n".join(log[-30:]))
            return 0
        if not os.path.exists(self.shipped):
            self.say("ERROR: %s is missing; this OS differs from FydeOS v23.2"
                     % self.shipped)
            return 1
        if a.check:
            self.head("Check only")
            try:
                self.patched()
                self.result("patch", "PASS", "can be applied")
            except (OSError, ValueError) as e:
                self.result("patch", "FAIL", str(e))
            ok = "avsssm4567" in cards
            self.result("speaker card", "PASS" if ok else "FAIL",
                        "present" if ok else "absent")
            return 0
        if a.uninstall:
            self.uninstall()
            return 0
        if a.tests:
            self.tests()
            return 0
        if self.root:
            self.say("(sandbox: files go under %s, no hardware actions)" % self.root)
            self.install()
            self.verify_files()
            return 0
        if self.driver() != "4":
            self.head("Step 1: switch to the Intel AVS driver")
            if self.confirm("Save dsp_driver=4? Then reboot and run this again.") \
                    and self.writable():
                self.set_driver_conf()
                self.result("driver setting", "PASS", "saved. REBOOT and run again.")
                return 3
            return 1
        if "avsssm4567" not in cards:
            if not (self.confirm("Try the speaker fix temporarily first?")
                    and self.temporary_load()):
                return 1
            if not a.auto:
                node = self.node("INTERNAL_SPEAKER")
                if node:
                    self.listen("speakers (temporary)", node)
        if self.confirm("Make the fix permanent (writes to system folders)?"):
            if not self.install():
                return 1
            self.verify_files()
        if not a.no_tests:
            self.tests()
        self.head("Last step")
        self.say("  Reboot (start at low volume), then run again with --tests.")
        self.say("  Also close the lid, reopen it and run --tests once more.")
        return 0

    def finish(self):
        if self.results:
            self.head("Summary")
            for status, name, detail in self.results:
                self.say("  %-7s %-20s %s" % (status, name, detail))
        if self.was_ro:
            os.sync()
            ok = sh("mount", "-o", "remount,ro", "/")[0] == 0
            self.say("\n/ %s" % ("returned to read-only" if ok else "left read-write"))
        self.log.close()
        sh("chown", "chronos:chronos-access", self.report)
        print("\nReport saved to " + self.report)


class Args:
    """Small option parser, so argparse is not needed."""
    def __init__(self, argv):
        self.auto = self.tones = self.check = self.tests = False
        self.uninstall = self.no_tests = False
        self.skip = self.report = self.root = ""
        rest = list(argv)
        while rest:
            word = rest.pop(0)
            name, eq, value = word[2:].partition("=")
            name = name.replace("-", "_")
            if word in ("-h", "--help"):
                print(__doc__)
                sys.exit(0)
            if not word.startswith("--") or not hasattr(self, name):
                sys.exit("unknown option: %s (try --help)" % word)
            if isinstance(getattr(self, name), bool):
                setattr(self, name, True)
            else:
                if not eq and not rest:
                    sys.exit("%s needs a value" % word)
                setattr(self, name, value if eq else rest.pop(0))


def main():
    a = Args(sys.argv[1:])
    if os.geteuid() != 0:
        if which("sudo") and os.path.isfile(sys.argv[0]):
            print("Root is needed; asking sudo...")
            os.execvp("sudo", ["sudo", sys.executable, "-I",
                               os.path.abspath(sys.argv[0])] + sys.argv[1:])
        sys.exit("This needs root and sudo is not available (developer mode needed).")
    tool = Tool(a)
    code = 1
    try:
        code = tool.run()
    except KeyboardInterrupt:
        tool.say("\nstopped by user")
    finally:
        tool.finish()
    sys.exit(code)


if __name__ == "__main__":
    main()
