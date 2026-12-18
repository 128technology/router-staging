# Verify a release

Workstation verification is optional. The router checks the SHA-256 checksum again after transfer, before unpacking. Use the steps below if your site's process requires a local download check or release signature verification.

Download the archive and checksum from the same GitHub release:

- [Latest Release](https://github.com/128technology/router-staging/releases/download/v0.4.0/router-staging-0.4.0.tar.gz)
- [Latest Release SHA-256 checksum](https://github.com/128technology/router-staging/releases/download/v0.4.0/router-staging-0.4.0.tar.gz.sha256)

Use the browser's **Download** or **Save** option. Do not open, extract, or re-compress the archive before checking it. If the original `.tar.gz` is no longer present, download it again; re-compressing an extracted copy changes its checksum.

For another version, use the matching archive and checksum from that release's **Assets** list on the [GitHub Releases page](https://github.com/128technology/router-staging/releases). Do not use the automatically generated **Source code** archive.

## Optional: check the SHA-256 checksum

A matching checksum detects an incomplete or altered transfer. A checksum downloaded from the same source as the archive does not, by itself, prove who published it.

Run the command for your workstation from the directory containing both downloaded files.

Linux:

```sh
sha256sum -c router-staging-0.4.0.tar.gz.sha256
```

macOS:

```sh
shasum -a 256 -c router-staging-0.4.0.tar.gz.sha256
```

Windows PowerShell:

```powershell
$expected = ((Get-Content -Raw .\router-staging-0.4.0.tar.gz.sha256).Trim() -split '\s+')[0]
$actual = (Get-FileHash .\router-staging-0.4.0.tar.gz -Algorithm SHA256).Hash
if ($actual -ne $expected) { throw "SHA-256 mismatch; stop and download both files again." }
"SHA-256 verified"
```

Stop if the check fails. Download both files again, and do not unpack or run an archive whose checksum does not match.

## Optional: verify release authenticity with GPG

GPG verification confirms that the archive was signed by the holder of the release key. This step is optional for sites that accept GitHub's HTTPS release download as their trust mechanism. GPG is not needed on the router.

Download these additional assets from the same release:

- [Detached signature](https://github.com/128technology/router-staging/releases/download/v0.4.0/router-staging-0.4.0.tar.gz.asc)
- [Public signing key](https://github.com/128technology/router-staging/releases/download/v0.4.0/router-staging-signing-key.asc)

From the directory containing the downloaded files, inspect the key:

```sh
gpg --show-keys --with-fingerprint router-staging-signing-key.asc
```

Confirm the displayed full fingerprint with your support contact or another trusted channel. Expected fingerprint: `CCB40518F053E4B6050D2D2D82722F81A02FFDA7`.

If the fingerprint matches, verify the signature:

```sh
gpg --dearmor --output router-staging-release.gpg router-staging-signing-key.asc &&
  gpgv --keyring "$PWD/router-staging-release.gpg" \
    router-staging-0.4.0.tar.gz.asc router-staging-0.4.0.tar.gz
```

Stop if the fingerprint differs or signature verification fails. If your site's policy requires GPG verification and you do not have an approved GPG tool, ask your support contact to verify the signature on an approved workstation before transferring the archive.
