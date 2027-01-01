# Getting sound back on a CHELL Chromebook running FydeOS

*Speakers, built-in microphone, headphones and headset mic on an HP Chromebook 13 G1 (board name CHELL).*

## The short version

| Part | Symptom | Cause | Fix | State |
|---|---|---|---|---|
| Speakers | No sound card at all | This kernel rejects one field in the speaker topology file | Change that field (`257` to `1`) | Works, also after a reboot |
| Built-in mic | Pure silence | `DMIC Volume` was 0 | Set it at startup | Works, also after a reboot |
| Speaker volume | Could reach +24 dB | No sound profile | Profile plus a 0 dB limit | Measured working |
| Headphones, headset mic | Switches off, fake devices listed | No sound profile | Profile for the headset chip | Works |

The fix needs no custom kernel.

**Speaker safety:** these amplifiers can go 24 dB above their normal level. Until you install the volume limit, keep the system volume at 50 or lower. Loud playback could damage the speakers.

To install the fix, see the [README](../README.md). This page explains how I found and fixed each problem. The script is [`chell_audio.py`](../chell_audio.py).

## The machine

```console
$ cat /sys/class/dmi/id/sys_vendor /sys/class/dmi/id/product_name; uname -r; grep -E 'PRETTY_NAME' /etc/os-release; grep CHROMEOS_RELEASE_DESCRIPTION /etc/lsb-release; grep -m1 'model name' /proc/cpuinfo
Google
Chell
6.12.54-01180-gb4e10020ba49-dirty
PRETTY_NAME=Fyde OS
CHROMEOS_RELEASE_DESCRIPTION=16700.56.23.84 (Release Build v23.2) stable-channel amd64-fydeos_iris-io
model name	: Intel(R) Core(TM) m3-6Y30 CPU @ 0.90GHz
```

```console
$ lspci -nn | grep -i audio
00:1f.3 Multimedia audio controller [0401]: Intel Corporation Sunrise Point-LP HD Audio [8086:9d70] (rev 21)
```

```console
$ ls /sys/bus/i2c/devices | grep -E '10508825|INT343B'
i2c-10508825:00
i2c-INT343B:00
i2c-INT343B:01
```

`10508825` is the NAU8825 headset codec. The two `INT343B` devices are the SSM4567 speaker amplifiers.

## 1. The driver

FydeOS ships with the legacy HDA driver selected. This is the file as it was:
```console
$ cat /etc/modprobe.d/snd-intel-dspcfg.conf.orig
# Bind Intel audio to the legacy HDA driver (snd_hda_intel) instead of SOF.
#
# FydeOS v22.1 (kernel 6.6) was built without SOF, so Intel laptops always got
# the "HDA Intel PCH" card that CRAS has a UCM for. Kernel 6.12 builds SOF, and
# snd_intel_dspcfg then picks it on TGL/ADL/RPL/MTL machines with DMICs or
# SoundWire; the resulting sof-hda-dsp / sof-soundwire cards have no usable
# UCM, so speakers and HDMI/DP audio go silent (e.g. Dell XPS 17 9730).
#
# A device that needs SOF can still override this from the kernel command line
# with snd_intel_dspcfg.dsp_driver=3 (command-line options win over this file).
options snd_intel_dspcfg dsp_driver=1
```

Values are 0 automatic, 1 legacy HDA, 2 SST, 3 SOF, 4 Intel AVS. After switching:

```console
$ grep ^options /etc/modprobe.d/snd-intel-dspcfg.conf; cat /sys/module/snd_intel_dspcfg/parameters/dsp_driver
options snd_intel_dspcfg dsp_driver=4
4
```

With AVS active, the headset, mic and HDMI cards appeared, but no speaker card.

## 2. The speaker error

From the kernel log before the fix:

```
[  234.914092] avs_ssm4567 avs_ssm4567.1: ASoC: invalid widget control type 257:257:257
[  234.914100] avs_ssm4567 avs_ssm4567.1: ASoC: failed to load widget ssp%dp_fe
[  234.914103] avs_ssm4567 avs_ssm4567.1: ASoC: topology: could not load header: -22
[  234.914107] snd_soc_avs 0000:00:1f.3: load topology "intel/avs/ssm4567-tplg.bin" failed: -22
[  234.914439] snd_soc_avs 0000:00:1f.3: ASoC: error at snd_soc_component_probe on avs_ssm4567.1-platform: -22
[  234.914455] avs_ssm4567 avs_ssm4567.1: ASoC: failed to instantiate card -22
[  234.919175] avs_ssm4567 avs_ssm4567.1: probe with driver avs_ssm4567 failed with error -22
```

The shipped topology file was identical to the upstream linux-firmware copy, so it was not corrupt:

```console
$ xz -dc /lib/firmware/intel/avs/ssm4567-tplg.bin.xz | sha256sum
5f21330a2b894a0a0cd730ff62a8d935bf8c981cbd69d6e50431cde9b1390b6a  -
```

Decoded with `alsatplg -d`, the `DSP Volume` control has `get`, `put` and `info` all set to `257`.

The error prints those three numbers. The difference is in how the two kernels read them:

- The [ChromeOS 6.12 parser](https://chromium.googlesource.com/chromiumos/third_party/kernel/+/refs/heads/chromeos-6.12/sound/soc/soc-topology.c) chooses the control type from `ops.info`, and does not know `257`.
- [Mainline Linux](https://raw.githubusercontent.com/torvalds/linux/master/sound/soc/soc-topology.c) chooses it from `hdr.type`, which says "mixer".
- The [AVS driver](https://chromium.googlesource.com/chromiumos/third_party/kernel/+/refs/heads/chromeos-6.12/sound/soc/intel/avs/topology.c) registers `257` with `get` and `put` only.

Setting `info` to `1` (standard volume) satisfies this kernel, while `get` and `put` still go to AVS. The whole change:

```
size original=3740 patched=3740
offset 1717: 0x01 -> 0x00
```

The script writes the patched file as `ssm4567-tplg.bin` beside the original `.xz`. The kernel tries the uncompressed name first, so the shipped file does not change.

The sound cards after the fix:

```console
$ cat /proc/asound/cards
 0 [hdaudioB0D2    ]: hdaudioB0D2 - hdaudioB0D2
                      Google-Chell-1.0
 1 [avsnau8825     ]: avs_nau8825 - avs_nau8825
                      Google-Chell-1.0
 2 [avsprobemb     ]: avs_probe_mb - avs_probe_mb
                      Google-Chell-1.0
 3 [avsssm4567     ]: avs_ssm4567 - avs_ssm4567
                      Google-Chell-1.0
 4 [avsdmic        ]: avs_dmic - avs_dmic
                      Google-Chell-1.0
```

```console
$ cat /proc/asound/pcm
00-01: HDMI1 (*) :  : playback 1
00-02: HDMI2 (*) :  : playback 1
00-03: HDMI3 (*) :  : playback 1
01-01: Headset (*) :  : playback 1 : capture 1
03-01: Built-in Speakers (*) :  : playback 1
04-02: Digital Microphone (*) :  : capture 1
```

Card numbers changed between boots on this machine, so the profiles refer to cards by name.

## 3. Card present, still silent

`DSP Volume` read `0`. After setting it to maximum and raising the amplifiers from their very low test level, sound came out.

## 4. Volume limit

Without a profile, ChromeOS drove only the left amplifier, up to +24 dB. FydeOS still ships the old CHELL profile `sklnau8825adi`, which ties the two together:

```console
$ grep -B2 -A3 CoupledMixers /usr/share/alsa/ucm/sklnau8825adi/HiFi.conf
SectionDevice."Speaker".0 {
	Value {
		CoupledMixers "Left Master,Right Master"
	}

	EnableSequence [
```

The new card has a different name, so it needs its own copy, plus a limit:

```console
$ cat /usr/share/alsa/ucm/avs_ssm4567/HiFi.conf; cat /etc/cras/avs_ssm4567
SectionVerb {
	EnableSequence [
		cdev "hw:avsssm4567"
		cset "name='DSP Volume' 2147483647"
	]
	DisableSequence [
	]
}
SectionDevice."Speaker".0 {
	Value {
		CoupledMixers "Left Master,Right Master"
	}
	EnableSequence [
	]
	DisableSequence [
	]
}
[Default]
  volume_curve = simple_step
  volume_step = 50
  max_volume = -2400
```

`max_volume` is in hundredths of a dB below the hardware maximum, so `-2400` turns +24 dB into 0 dB. In a manual check at 100% system volume both amplifiers read 0.09 dB.

## 5. Built-in microphone

Recordings contained only zeros. The `DMIC Volume` control was `0`. Raising it did not help on my first tries. A later recording had signal. It worked again after a reboot with the profile installed.

The log also showed this, which turned out to be a distraction:

```
[ 5994.298294] snd_soc_avs 0000:00:1f.3: no DMIC ep_blob found
[ 5994.298300] snd_soc_avs 0000:00:1f.3: module-type create failed: -2
[ 5994.298303] snd_soc_avs 0000:00:1f.3: error creating module -2
[ 5994.298454] snd_soc_avs 0000:00:1f.3: create path failed: -2
[ 5994.298459] snd_soc_avs 0000:00:1f.3: ASoC: error at snd_soc_dai_hw_params on DMIC Pin: -2
[ 5994.298467]  DMIC: ASoC: error at __soc_pcm_hw_params on DMIC: -2
```

The firmware table (NHLT) only describes 2-channel microphone formats, and this error most likely came from a 4-channel recording attempt:

```
DMIC: 2 channels, 48000 Hz, 16-bit container
DMIC: 2 channels, 48000 Hz, 32-bit container
```

## 6. Headphones and headset mic

Both headset switches were off, and ChromeOS listed a speaker and an internal mic on the headset chip that do not exist. A profile for `avs_nau8825` fixes both.

My first headset played only on the left. To find out where the right side was lost, I sent the left signal to the right ear:

```sh
amixer -c avsnau8825 cset name='DACR Mux' DACL    # test
amixer -c avsnau8825 cset name='DACR Mux' DACR    # put it back
```

Then a check on a phone showed the headset itself was faulty. A second headset played on both sides and its mic worked. Check your headset on another device first.

## Automated run on this machine

Real output from `sudo python3 -I chell_audio.py --auto --tones`:

```
chell-audio report, 2027-01-01 20:28

== System ==
  machine      Google Chell
  os           Fyde OS 16700.56.23.84
  kernel       6.12.54-01180-gb4e10020ba49-dirty
  audio PCI    0x8086 0x9d70
  driver       dsp_driver=4 (4 = Intel AVS)
  root fs      ro,relatime,seclabel
  cards        hdaudioB0D2 avsnau8825 avsprobemb avsssm4567 avsdmic
  ucm dir      /usr/share/alsa/ucm
  cras config  /etc/cras/avs_ssm4567

== Install (permanent) ==
  / is read-only; remounting read-write
  patched one field at offset 1716 (sha256 d26ee08d8e1179e0...)
  [PASS] install: topology, sound profiles, volume limit, driver setting

== Installed files ==
  patched one field at offset 1716 (sha256 d26ee08d8e1179e0...)
  [PASS] patched topology: matches a fresh patch
  [PASS] shipped topology: unchanged original
  [PASS] profile avs_ssm4567: as expected
  [PASS] profile avs_nau8825: as expected
  [PASS] profile avs_dmic: as expected
  [PASS] volume limit file: /etc/cras/avs_ssm4567
  [PASS] driver setting: dsp_driver=4 saved

== Speakers ==
  [PASS] speaker card: avs_ssm4567 present
  [PASS] speaker gain: gain was already set
  [SKIP] volume limit: audio is playing; stop it and rerun --tests
  [MANUAL] speakers: tones played; nobody was asked

== Built-in microphone (level only; nothing is saved) ==
  [PASS] mic startup gain: gain was already set
  [PASS] built-in mic: signal -52.2 dBFS (not listened to)

== Headphones ==
  [SKIP] headphones: nothing plugged in

== Headset microphone ==
  [SKIP] headset mic: no headset mic plugged in

== HDMI / DisplayPort audio ==
  [SKIP] hdmi: no device connected

== Bluetooth audio ==
  [SKIP] bluetooth: no device connected

== Last step ==
  Reboot (start at low volume), then run again with --tests.
  Also close the lid, reopen it and run --tests once more.

== Summary ==
  PASS    install              topology, sound profiles, volume limit, driver setting
  PASS    patched topology     matches a fresh patch
  PASS    shipped topology     unchanged original
  PASS    profile avs_ssm4567  as expected
  PASS    profile avs_nau8825  as expected
  PASS    profile avs_dmic     as expected
  PASS    volume limit file    /etc/cras/avs_ssm4567
  PASS    driver setting       dsp_driver=4 saved
  PASS    speaker card         avs_ssm4567 present
  PASS    speaker gain         gain was already set
  SKIP    volume limit         audio is playing; stop it and rerun --tests
  MANUAL  speakers             tones played; nobody was asked
  PASS    mic startup gain     gain was already set
  PASS    built-in mic         signal -52.2 dBFS (not listened to)
  SKIP    headphones           nothing plugged in
  SKIP    headset mic          no headset mic plugged in
  SKIP    hdmi                 no device connected
  SKIP    bluetooth            no device connected

/ returned to read-only
```

The script skipped the volume-limit check in this run because audio was playing. "MANUAL" means that the script played tones and did not ask about them.

## If something goes wrong

| Symptom | Try |
|---|---|
| No speaker card | `sudo python3 -I chell_audio.py` again. A system update can undo the fix |
| "topology differs from the one this fix was made for" | Your version ships a different file. The tool does not patch it |
| `/` cannot be remounted | Rootfs verification may block this. Read about `make_dev_ssd.sh` before you remove it |
| Speakers silent but card present | Check `DSP Volume` and the system volume |
| Mic silent | Check `DMIC Volume`. Pick the built-in mic in ChromeOS |
| One side of headphones silent | Push the plug fully in. Try the headset on a phone |

## Good to know

- After the laptop wakes from sleep, you can check the sound again with `--tests --skip hdmi,bluetooth`.
- The original CHELL profile applied a speaker equaliser (`speaker_eq`). This fix does not include it, so the speakers may sound thinner than under ChromeOS.
- Run `--tests` right after a reboot to check that the startup profile sets the gain.

## References

- [Linux Intel AVS documentation](https://docs.kernel.org/sound/soc/intel/avs.html)
- [linux-firmware repository](https://kernel.googlesource.com/pub/scm/linux/kernel/git/firmware/linux-firmware/)
- [chromebook-linux-audio](https://github.com/WeirdTreeThing/chromebook-linux-audio)
