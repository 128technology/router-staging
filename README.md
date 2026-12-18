# Router Staging

`router-staging` prepares a clean SSR router offline for onboarding to a Mist-managed or Conductor-managed environment. It selects the built-in profile that matches the router's visible memory (8 GB or 16 GB), or uses a custom profile you supply, then applies only the `local.init` overrides listed in that profile. Every run produces a full audit, and changes can be rolled back before commissioning.

The tool does not install or upgrade SSR, set router identity, commission a replacement, or migrate a router to Mist.

## Before you start

You need:
- A supported SSR release. Run `--dry-run` to check the installed release before applying changes. The system must already have `/usr/bin/python3` (3.9 or later), RPM, and systemd. The script installs no dependencies and needs no internet connection.
- A fresh installation with a product-generated `local.init`.
- The complete release archive. The script looks for its built-in profiles in the `profiles` directory next to it. For hardware the built-in profiles don't cover, a private custom profile qualified for that build and hardware variant.

Keep the router isolated from management networks, and don't run other configuration tools while staging. Confirm the router has not been commissioned before running the script. It checks local services and the marker for applied Mist configuration, but does not check Conductor settings or verify network isolation, prior use, or physical port wiring.

The script manages the `salt-minion` and `128T` services itself. Dry run reports which are running and that apply will stop them, but it doesn't stop anything. Apply and rollback stop Salt first, so it can't restart SSR, then stop SSR and confirm both are inactive before touching `local.init`. They only stop services after the profile or rollback transaction checks pass. A service in the `failed` state blocks staging until you check its journal. The services stay stopped afterward. They start again at the next reboot or when you start them through the supported procedure.

## Download, verify, and unpack

On a connected workstation, save all four v0.3.1 release files in one directory:

- [Release archive](https://github.com/128technology/router-staging/releases/download/v0.3.1/router-staging-0.3.1.tar.gz)
- [SHA-256 checksum](https://github.com/128technology/router-staging/releases/download/v0.3.1/router-staging-0.3.1.tar.gz.sha256)
- [Detached signature](https://github.com/128technology/router-staging/releases/download/v0.3.1/router-staging-0.3.1.tar.gz.asc)
- [Public signing key](https://github.com/128technology/router-staging/releases/download/v0.3.1/router-staging-signing-key.asc)

For another version, get all four files from the same release's **Assets** list on the [GitHub Releases page](https://github.com/128technology/router-staging/releases). Do not use the automatically generated **Source code** archive.

From your download directory, display the public key's fingerprint:

```sh
gpg --show-keys --with-fingerprint router-staging-signing-key.asc
```

Confirm the file contains only the expected public key and that its full fingerprint matches the one from a trusted source, such as your support contact. Then check the signature against that key and verify the checksum. Replace `0.3.1` with the version you downloaded:

```sh
version=0.3.1
archive="router-staging-$version.tar.gz"
gpg --dearmor --output router-staging-release.gpg router-staging-signing-key.asc &&
  gpgv --keyring "$PWD/router-staging-release.gpg" "$archive.asc" "$archive" &&
  sha256sum -c "$archive.sha256"
```

On macOS, use `shasum -a 256 -c "$archive.sha256"` in place of `sha256sum`. Stop if either check fails.

Transfer the verified archive and its checksum to the isolated router using approved media. On the router, as a regular user, set the same version and replace `/path/to/transfer-media` with the directory holding those two files:

```sh
version=0.3.1
archive="router-staging-$version.tar.gz"
media=/path/to/transfer-media
workdir=$(mktemp -d "$HOME/router-staging-work.XXXXXXXX") &&
  cd "$workdir" &&
  cp "$media/$archive" "$media/$archive.sha256" . &&
  sha256sum -c "$archive.sha256" &&
  tar -xzf "$archive" &&
  cd "router-staging-$version" &&
  ./router-staging --version
```

The checksum recheck detects transfer errors; it does not replace signature verification. GnuPG is not needed on the router. Run the quick-start commands from the extracted directory, keeping the script and `profiles/` together. If you use a custom profile, transfer it too. The script does not check for or install updates.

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

`--inventory` reports the hardware and software details, including visible memory. It does not approve the hardware.

`--create-profile` writes a root-only (`0600`) draft custom profile named `approved.private.json` in the
current directory. You need it only for hardware the built-in profiles don't cover. It fills in the installed SSR build and the measured visible memory
as both the minimum and maximum.
Use wider memory bounds only after qualifying them on the target hardware. The draft
leaves `overrides` empty; add only settings approved for the target hardware. Run
the command in a private local directory on a filesystem that supports hard links.
It does not read or change `local.init`, stop services, or overwrite an existing file.
Despite the filename, the draft is not approved automatically. Pass it with
`--profile approved.private.json` to `--dry-run`, `--apply`, or `--stage`.

`--dry-run` selects and checks the profile and creates a private plan and audit without changing router configuration. The audit records each built-in profile's match result and the selected profile's name and SHA-256. A successful dry run does not guarantee that a later write or online operation will succeed.

`--apply` requires a completed dry run. It checks that the profile, hardware, software, script version, and original configuration still match the approved plan before making changes. Use the same `--profile` option, or none, as the dry run. If the requested settings are already present, it reports that no router changes are needed.

To run both phases in one command, use `--stage`:

```sh
sudo ./router-staging --stage
```

This runs the dry run first, then applies its saved plan without pausing for review. A failed dry run prevents apply. Use the separate commands above when you need to review the plan before making changes.

Apply prints an `APPLY_RUN_ID`, separate from the `DRY_RUN_ID` printed by the dry run. Before commissioning, pass the `APPLY_RUN_ID` to `--rollback` to restore the saved configuration:

```sh
sudo ./router-staging --rollback APPLY_RUN_ID
```

If the apply made no changes, it created no backup, and rollback reports that there is nothing to restore.

If staging is interrupted, keep the router isolated and use the `APPLY_RUN_ID` shown in the pending-transaction message to rollback changes. The tool blocks new apply runs until that transaction is resolved.

Rollback won't overwrite a configuration that matches neither saved snapshot. It also stops if a service fails to stop or Mist configuration has been applied. Use rollback only before commissioning. If rollback stops, keep the router isolated and ask your support team to review the private audit. Don't delete the pending record or overwrite the configuration as part of routine staging.

## Profiles

### Built-in profiles

Without `--profile`, the script reads every `*.json` file in the `profiles` directory next to it and uses the one whose memory range contains the router's visible memory (`MemTotal`, which is somewhat below the installed RAM):

| Profile | Visible memory (MiB) | Overrides |
| --- | --- | --- |
| [`8gb`](profiles/8gb.json) | 6144–10239 | `juteMaxBufferSize` and reduced `sysLimitsOverride` table sizes |
| [`16gb`](profiles/16gb.json) | 10240–20479 | `juteMaxBufferSize` only |

The script stops without changes if no profile matches, if more than one matches, or if any built-in profile is invalid. Built-in profiles do not pin an exact RPM build, but the script still rejects unsupported SSR releases.

The values come from production 8 GB and 16 GB store routers. Both lower `juteMaxBufferSize` from the product default of `83886064`. The 8 GB profile also reduces the forwarding table sizes to fit the smaller memory. The profiles deliberately leave other `local.init` settings in those routers alone:
- Hugepages (`memdomains`, `platformApplications`) are sized automatically by SSR.
- The forwarding core count (`cpuProperties.cores`) comes from router configuration.
- The `secureCommunication` keepalive values equal the product defaults.

### Custom profile format

A custom profile, supplied with `--profile`, replaces built-in selection. Only `schema`, `hardware.memory_mib`, and `overrides` are required. This example shows every supported override using synthetic values, **not recommended settings**. Replace the memory range with values qualified for your hardware. Do not apply this example as-is.

`rpm_build`, `image_release`, `hardware.dmi`, and `hardware.pci_network` are optional.
Add one only if you want staging to require that exact value; copy it from `--inventory`.
`--create-profile` includes `rpm_build` and leaves the others out. When present:
- `rpm_build` must equal the installed SSR RPM version-release.arch.
- `image_release` must equal the installed image marker. Use `null` to require a
  package-based install with no marker.
- `dmi` must match the vendor, product name, and board name. Some VMs do not expose
  a board name; if `--inventory` reports `"board_name": null`, use that value.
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

If a file fails the staging safety checks, the audit names the file and explains
which checks failed. Root-owned `local.init` may be writable by
the root group (GID `0`), as on SSR images that install them with mode `0664`.
On this file, access ACLs may also grant write to the SSR `128t-admin` group.
Read-only entries are allowed; effective writes by other named groups or users,
and world writes, are rejected. Staging preserves the original permissions and ACLs.

An apply run that changes `local.init` also saves a root-only **raw backup**. Follow your support and retention procedures before sharing the audit directory or backup.

Before shipping, verify router identity, Conductor contact and configuration sync, effective settings after highstate and reboot, and forwarding on the mapped ports. Mist eligibility, adoption, and migration need separate approval and a recovery plan.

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
