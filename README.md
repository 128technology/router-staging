# Router Staging

`router-staging` prepares a clean SSR router offline for onboarding to a Mist-managed or Conductor-managed environment. It selects the built-in profile that matches the router's visible memory (8 GB or 16 GB), or uses a custom profile you supply, then applies only the `local.init` overrides listed in that profile. Every run produces a full audit, and changes can be rolled back before commissioning.

The tool does not install or upgrade SSR, set router identity, perform RMA procedures, or migrate a router to Mist.

## Before you start

You need:
- A supported SSR release, minimally 7.0.x. Run `--dry-run` to check the installed release before applying changes. The system must already have `/usr/bin/python3` (3.9 or later), RPM, and systemd. The script installs no dependencies and needs no internet connection.
- A fresh image-based SSR installation with a valid image release marker and a product-generated `local.init`. Package-based installations are not supported.
- The complete release archive. The script looks for its built-in profiles in the `profiles` directory next to it. For hardware the built-in profiles don't cover, a private custom profile qualified for that build and hardware variant must be supplied.

Keep the router isolated from management networks, and don't run other configuration tools while staging. Confirm the router has not been commissioned before running the script. It checks local services and the marker for applied Mist configuration, but does not check Conductor settings or verify network isolation, prior use, or physical port wiring.

The script manages the `salt-minion` and `128T` services itself. Dry run reports which are running and that apply will stop them, but it doesn't stop anything. Apply and rollback stop Salt first, so it can't restart SSR, then stop SSR and confirm both are inactive before touching `local.init`. They only stop services after the profile or rollback transaction checks pass. A service in the `failed` state blocks staging until you check its journal. The services stay stopped afterward. They start again at the next reboot or when you start them through the supported procedure.

## Download, verify, and unpack

On a connected workstation, download the release archive and its SHA-256 checksum:

- [Release archive](https://github.com/128technology/router-staging/releases/download/v0.4.0/router-staging-0.4.0.tar.gz)
- [SHA-256 checksum](https://github.com/128technology/router-staging/releases/download/v0.4.0/router-staging-0.4.0.tar.gz.sha256)

Use the browser's **Download** or **Save** option. Do not open the archive, extract it, or re-compress it. Keep the downloaded file named `router-staging-0.4.0.tar.gz`. This matters on macOS, where a browser or archive utility may automatically expand a downloaded archive, and on Windows, where an archive utility may offer to extract it. If the original `.tar.gz` is no longer present, download it again from the release; re-compressing an extracted copy changes its checksum.

For another version, download the archive and checksum from the same release's **Assets** list on the [GitHub Releases page](https://github.com/128technology/router-staging/releases). Do not use the automatically generated **Source code** archive. Keep the version number and filenames consistent in the commands below.

### Optional: check the SHA-256 checksum

This check detects an incomplete or altered transfer. By itself, a checksum downloaded from the same source as the archive does not prove who published it.

On Linux, from the directory containing both downloaded files, run:

```sh
sha256sum -c router-staging-0.4.0.tar.gz.sha256
```

On macOS, use:

```sh
shasum -a 256 -c router-staging-0.4.0.tar.gz.sha256
```

On Windows, open PowerShell in the download directory and run:

```powershell
$expected = ((Get-Content -Raw .\router-staging-0.4.0.tar.gz.sha256).Trim() -split '\s+')[0]
$actual = (Get-FileHash .\router-staging-0.4.0.tar.gz -Algorithm SHA256).Hash
if ($actual -ne $expected) { throw "SHA-256 mismatch; stop and download both files again." }
"SHA-256 verified"
```

### Optional: verify release authenticity with GPG

GPG verification confirms that the archive was signed by the holder of the release key. This step is optional for sites that accept GitHub's HTTPS release download as their trust mechanism. If your site requires signature verification but your workstation does not have an approved GPG tool, ask your support contact to verify the signature on an approved workstation before transferring the archive. GPG is not needed on the router.

Download these two additional assets from the same release:

- [Detached signature](https://github.com/128technology/router-staging/releases/download/v0.4.0/router-staging-0.4.0.tar.gz.asc)
- [Public signing key](https://github.com/128technology/router-staging/releases/download/v0.4.0/router-staging-signing-key.asc)

From the directory containing the downloaded files, inspect the key and verify the signature:

```sh
gpg --show-keys --with-fingerprint router-staging-signing-key.asc
```

Confirm the displayed full fingerprint with your support contact or another trusted channel. Expected fingerprint: `CCB40518F053E4B6050D2D2D82722F81A02FFDA7`. If it matches, verify the signature:

```sh
gpg --dearmor --output router-staging-release.gpg router-staging-signing-key.asc &&
  gpgv --keyring "$PWD/router-staging-release.gpg" \
    router-staging-0.4.0.tar.gz.asc router-staging-0.4.0.tar.gz
```

Stop if the fingerprint differs or signature verification fails. Do not extract or run an unverified archive when your site's policy requires GPG verification.

### On the router: transfer, check, and unpack

Using approved media, copy the original archive and its checksum into your router user's home directory (`~`). Do not copy an automatically extracted or re-compressed archive. Then, as a regular user, paste these commands on the router:

```sh
cd "$HOME" &&
sha256sum -c router-staging-0.4.0.tar.gz.sha256 &&
workdir=$(mktemp -d "$HOME/router-staging-work.XXXXXXXX") &&
tar -xzf router-staging-0.4.0.tar.gz -C "$workdir" &&
cd "$workdir/router-staging-0.4.0" &&
/usr/bin/python3 -c 'import sys; print("Python " + sys.version.split()[0]); sys.exit(0 if sys.version_info >= (3, 9) else "router-staging requires Python 3.9 or later")' &&
./router-staging --version
```

The checksum is checked again after transfer. If it fails, stop and copy the original archive and checksum again; do not re-compress the archive. The Python check reports the installed interpreter version before starting the tool. The router needs `/usr/bin/python3` 3.9 or later, RPM, and systemd; the script installs no dependencies and needs no internet connection.

Run the quick-start commands from the extracted directory, keeping the script and `profiles/` together. If you use a custom profile, transfer it too. The script does not check for or install updates.

## Quick start

Run `./router-staging --help` to see what each option does and which ID to use
for apply or rollback. Help does not require root access.

```sh
./router-staging --version
# Optional: inspect hardware and software, including visible memory.
sudo ./router-staging --inventory
# The dry run selects the built-in profile that matches this router.
sudo ./router-staging --dry-run
# Review the plan and audit. Use the DRY_RUN_ID printed by the tool.
sudo ./router-staging --apply DRY_RUN_ID
```

`--version` prints the script version. It works without root, a profile, a Git checkout, or network access.

`--inventory` displays a readable summary of the installed SSR build, hardware, PCI network controllers, and visible memory in MiB. The audit path printed by the command contains the same inventory as structured JSON in the `inventory` event. Inventory does not approve the hardware.

`--create-profile` writes a root-only (`0600`) draft custom profile named `router-profile-draft.json` in the
current directory. You need it only for hardware the built-in profiles don't cover. It fills in the installed SSR build and the measured visible memory as both the minimum and maximum.
Use wider memory bounds only after qualifying them on the target hardware. The draft leaves `overrides` empty; add only settings approved for the target hardware. Run the command in a private local directory on a filesystem that supports hard links. It does not read or change `local.init`, stop services, or overwrite an existing file.
The draft is not approved automatically. Review and qualify it before use, then pass
it with `--profile router-profile-draft.json` to `--dry-run`, `--apply`, or `--stage`.

`--dry-run` selects and checks the profile and creates a private plan and audit without changing `local.init`. The audit records each built-in profile's match result and the selected profile's name and SHA-256. A successful dry run does not guarantee that a later write operation will succeed.

`--apply` requires a completed dry run. It checks that the profile, hardware, software, script version, and original configuration still match the approved plan before making changes. Use the same `--profile <profile.json>`, or none, as the dry run. If the requested settings are already present, it reports that no router changes are needed.

To run both phases in one command, use `--stage`:

```sh
sudo ./router-staging --stage
```

This runs the dry run first, then applies its saved plan without pausing for review. A failed dry run prevents apply. Use the separate commands above when you need to review the plan before making changes.

Apply prints an `APPLY_RUN_ID`, separate from the `DRY_RUN_ID` printed by the dry run. In the event you need to revert the applied changes, pass the `APPLY_RUN_ID` to `--rollback` to restore the saved configuration:

```sh
sudo ./router-staging --rollback APPLY_RUN_ID
```

If the apply made no changes, it creates no backup, and rollback reports that there is nothing to restore.

## Profiles

### Built-in profiles

Without `--profile`, the script reads every `*.json` file in the `profiles` directory next to it and uses the one whose memory range contains the router's visible memory (`MemTotal`, which is somewhat below the installed RAM):

| Profile | Visible memory (MiB) | Overrides |
| --- | --- | --- |
| [`8gb`](profiles/8gb.json) | 6144–10239 | `juteMaxBufferSize` and reduced `sysLimitsOverride` table sizes |
| [`16gb`](profiles/16gb.json) | 10240–20479 | `juteMaxBufferSize` and increased `sysLimitsOverride` table sizes |

The script stops without changes if no profile matches, if more than one matches, or if any built-in profile is invalid. Built-in profiles do not pin an exact RPM build, but the script still rejects unsupported SSR releases.

### Custom profile format

A custom profile, supplied with `--profile`, replaces built-in selection. Only `schema`, `hardware.memory_mib`, and `overrides` are required. This example shows every supported override using synthetic values, **not recommended settings**. Replace the memory range with values qualified for your hardware. Do not apply this example as-is.

`rpm_build`, `image_release`, `hardware.dmi`, and `hardware.pci_network` are optional.
Add one only if you want staging to require that exact value; copy it from the `inventory` event in the audit written by `--inventory`.
`--create-profile` includes `rpm_build` and leaves the others out. When present:
- `rpm_build` must equal the installed SSR RPM version-release.arch.
- `image_release` must be a string matching the installed image release marker.
  Omit the field to skip exact release matching.
- `dmi` must match the vendor, product name, and board name. Some VMs do not expose
  a board name; if the audit records `"board_name": null`, use that value.
- `pci_network` must list every detected network controller, including PCI addresses.

```json
{
  "schema": 1,
  "hardware": {
    "memory_mib": {"min": 7000, "max": 7600}
  },
  "overrides": {
    "init": {
      "juteMaxBufferSize": 12000000
    },
    "sysLimitsOverride": {
      "accessPolicyTableSize": 1000,
      "actionPoolSize": 40000,
      "fibTableSize": 12000,
      "flowTableSize": 10000,
      "sessionCacheSize": 512,
      "sourceLookupTableSize": 128
    }
  }
}
```

The script accepts `init.juteMaxBufferSize` and these settings under `sysLimitsOverride`: `accessPolicyTableSize`, `actionPoolSize`, `fibTableSize`, `flowTableSize`, `sessionCacheSize`, and `sourceLookupTableSize`. Values must be JSON integers.

List only settings that are approved for this hardware. Omit a setting to leave it unchanged; omission does not remove a value already present. Keep `overrides` empty until measurements show which settings are needed before first contact.

## Audit and release checks

Run data lives under `/var/lib/router-staging`; keep that directory private. Each `audit.jsonl` records timestamps, run ID, script version, profile hash, hardware and software facts, check results, planned changes, verification, and recovery outcomes. The hardware UUID is hashed, and unrelated configuration values are not logged.

If a file fails the staging safety checks, the audit names the file and explains which checks failed.

An apply run that changes `local.init` also saves a root-only **raw backup**.

## Contributing and releasing

Run `make test` (`python3 -m unittest discover -s tests -v`) as root on Linux in an isolated test environment. Follow the [versioning instructions](.github/instructions/versioning.instructions.md) before pushing. Use synthetic fixtures only.

Run `make release SIGN=<gpg-key-id>` to build `dist/router-staging-<version>.tar.gz`, its `.sha256` checksum, and its detached `.asc` signature locally. Omit `SIGN` for an unsigned build. The archive contains the script, `profiles/`, `README.md`, and `LICENSE`, with fixed ownership, modes, and timestamps, so the same commit always produces the same checksum.

### Publishing a release

The [release workflow](.github/workflows/release.yml) publishes GitHub releases. It needs two repository secrets, set once by a maintainer:
- `GPG_PRIVATE_KEY`: the ASCII-armored private signing key (`gpg --armor --export-secret-keys <key-id>`).
- `GPG_PASSPHRASE`: the key's passphrase.

Commit the [public signing key](router-staging-signing-key.asc) before tagging a release. When rotating the key or updating its expiry, refresh the repository secrets and commit the updated public export:

```sh
gpg --armor --export "$SIGNING_KEY_FINGERPRINT" > router-staging-signing-key.asc
```

Set `SIGNING_KEY_FINGERPRINT` to the signing key's primary fingerprint. Never commit a private export or passphrase. Publish the key's fingerprint through a channel your customers already trust.

To publish, push the version bump to `main`, then push a tag that matches the embedded version:

```sh
git tag v<version>
git push origin v<version>
```

The workflow runs these steps, and stops at the first failure without publishing:
1. Check that the tag matches `router-staging --version`.
2. Run the tests as root in an AlmaLinux 9 container, using its system Python 3.9.
3. Check that the committed public key matches the public export from the CI signing key, then build and sign the archive.
4. Verify the signature and checksum.
5. Create the release with the archive, its checksum and signature, and the committed public key.

Before publishing, check the release package and reachable Git history for private deployment information. Test the exact signed artifact offline on every supported hardware and software combination, including repeat runs, interrupted-write recovery, and audit-write failures.

## License

This project is licensed under the [MIT License](LICENSE).
