# CHELL FydeOS fixes

[![Release](https://img.shields.io/github/v/release/jahkd/chell-fydeos-fixes)](https://github.com/jahkd/chell-fydeos-fixes/releases/latest)
[![License: MIT](https://img.shields.io/github/license/jahkd/chell-fydeos-fixes)](LICENSE)

Fixes for the **HP Chromebook 13 G1** (board name **CHELL**) running **FydeOS**.

The first fix brings back sound: speakers, built-in microphone, headphones and headset microphone. It is one Python script, and it needs no custom kernel.

| Part | Before | After the fix |
|---|---|---|
| Speakers | No sound card | Works, also after a reboot |
| Built-in microphone | Silence | Works, also after a reboot |
| Speaker volume | Could reach +24 dB | Limited to 0 dB |
| Headphones and headset microphone | Switched off, fake devices listed | Works |

Checked on: Intel Core m3-6Y30, FydeOS v23.2, kernel 6.12.54.

> [!WARNING]
> The speaker amplifiers can go 24 dB above their normal level, and loud playback could damage the speakers. Keep the system volume at 50 or lower until you install the fix and its volume limit.

## Install

You need a shell where `sudo` works. The script writes to system folders.

1. Download the script and its checksum:

   ```sh
   cd ~/MyFiles/Downloads
   curl -fLO https://github.com/jahkd/chell-fydeos-fixes/releases/latest/download/chell_audio.py
   curl -fLO https://github.com/jahkd/chell-fydeos-fixes/releases/latest/download/SHA256SUMS
   sha256sum -c SHA256SUMS
   ```

2. Look at your machine first. This does not install the fix:

   ```sh
   sudo python3 -I chell_audio.py --check
   ```

3. Apply the fix. The script then tests each part with you:

   ```sh
   sudo python3 -I chell_audio.py
   ```

On a fresh FydeOS install, the script first switches the audio driver and asks you to reboot. Run it again after the reboot.

Answer the questions with `y` (worked), `n` (did not work), `s` (skip) or `a` (skip all). The script saves a report as `chell-audio-report.txt` in Downloads.

A system update can undo the fix. If the sound goes away after an update, run the script again.

## Options

| Option | What it does |
|---|---|
| `--check` | Looks only, and does not install the fix |
| `--auto` | No questions, quiet automatic checks |
| `--auto --tones` | Automatic, with short test tones |
| `--tests` | Tests only |
| `--skip speakers,mic,headphones,headsetmic,hdmi,bluetooth` | Skips the tests you name |
| `--no-tests` | Installs the fix without tests |
| `--report FILE` | Saves the report to another place |
| `--root DIR` | Dry run that writes into a folder instead of the system |
| `--uninstall` | Removes the fix |

## Which systems

| System | What the script does |
|---|---|
| FydeOS on CHELL | Installs the fix |
| ChromeOS on CHELL | Stops when it finds Google's own audio setup |
| Any other computer | Reports what it finds and does not install the fix |

## What it changes

- **Speaker topology:** writes a fixed copy beside the file that FydeOS ships. The shipped file stays as it is.
- **Sound profiles:** adds profiles for the speakers, the headset chip and the microphone.
- **Volume limit:** adds a file that limits the speakers to 0 dB.
- **Audio driver:** selects Intel AVS, and keeps a copy of the old setting.

`--uninstall` removes these files and restores the old driver setting.

## More

- [How I found and fixed each problem](docs/audio.md), with logs and troubleshooting.
- Did it work on your CHELL, or not? [Open an issue](https://github.com/jahkd/chell-fydeos-fixes/issues/new/choose) and add the report. Read it first, and remove anything you do not want to share.
- [Changelog](CHANGELOG.md): what each release contains.
- [How to contribute](CONTRIBUTING.md): reports and changes to the script.
- [Support](SUPPORT.md): where to get help.
- [Security policy](SECURITY.md): report a vulnerability privately.
- [Code of conduct](CODE_OF_CONDUCT.md): how we treat each other here.

## Maintainer

[Jahanzaib Durrani](https://jahanzaibdurrani.com) makes and maintains this project.

Website: [jahanzaibdurrani.com](https://jahanzaibdurrani.com). Email: [me@jahanzaibdurrani.com](mailto:me@jahanzaibdurrani.com). GitHub: [jahkd](https://github.com/jahkd). LinkedIn: [jakd](https://www.linkedin.com/in/jakd).

## License

[MIT](LICENSE). Do whatever you want with it: use it, change it, share it or sell it. Keep the copyright line with my name and the license text in your copy. This project is not connected with HP, Google or FydeOS. Use it at your own risk.
