# Security policy

The script runs as root and writes to system folders, so security reports are important.

## Report a vulnerability

Report security problems **privately**, not in a public issue:

1. Open [Report a vulnerability](https://github.com/jahkd/chell-fydeos-fixes/security/advisories/new). Only the maintainer sees the report.
2. Write the version of the script, the FydeOS version, the steps to see the problem, and what an attacker gets.
3. Do not include data from systems that are not yours.

You can also send an email to [me@jahanzaibdurrani.com](mailto:me@jahanzaibdurrani.com).

One person maintains this project. I aim to answer in one week. Please give me time to release a fix before you publish the problem. The advisory names you, unless you prefer not.

## Supported versions

Only the newest [release](https://github.com/jahkd/chell-fydeos-fixes/releases/latest) gets security fixes.

## Before you run the script

- Download it from the release, and compare it with `SHA256SUMS`. The [README](README.md#install) has the commands.
- It is one file that you can read, and it uses only the Python standard library.
- It does not connect to the internet.
- The report stays on your computer. Read it before you share it.
