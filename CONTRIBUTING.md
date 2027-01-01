# How to contribute

Reports from other CHELL Chromebooks and fixes are welcome. Report a security problem privately, as [SECURITY.md](SECURITY.md) describes.

The [code of conduct](CODE_OF_CONDUCT.md) applies to everyone who takes part.

## Report a result or a problem

Open an [issue](https://github.com/jahkd/chell-fydeos-fixes/issues/new/choose) and add `chell-audio-report.txt`. Read the report first, and remove anything that you do not want to share.

## Change the script

1. Fork the repo and make a branch with one topic.
2. Change `chell_audio.py`. Keep it as one file that uses only the Python standard library.
3. Run it in a folder, so that it does not change your system:

   ```sh
   sudo python3 -I chell_audio.py --root /tmp/chell-test
   ```

4. Run it on a CHELL Chromebook. Keep the system volume at 50 or lower.
5. Renew the checksum:

   ```sh
   sha256sum chell_audio.py > SHA256SUMS
   ```

6. Update the README, [docs/audio.md](docs/audio.md) and [CHANGELOG.md](CHANGELOG.md) if the change affects them.
7. Open a pull request, and write what you ran and on which machine. Sign your commits, because the main branch accepts only signed commits.

Do not raise or remove the 0 dB speaker limit. It protects the speakers.
