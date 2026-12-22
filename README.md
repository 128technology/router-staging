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

## Download, transfer, and unpack

On a connected workstation, download the release archive and its SHA-256 checksum:

- [Latest Release](https://github.com/128technology/router-staging/releases/download/v0.5.2/router-staging-0.5.2.tar.gz)
- [Latest Release SHA-256 checksum](https://github.com/128technology/router-staging/releases/download/v0.5.2/router-staging-0.5.2.tar.gz.sha256)

Use the browser's **Download** or **Save** option. Do not open the archive, extract it, or re-compress it. Keep the downloaded file named `router-staging-0.5.2.tar.gz`. This matters on macOS, where a browser or archive utility may automatically expand a downloaded archive, and on Windows, where an archive utility may offer to extract it. If the original `.tar.gz` is no longer present, download it again from the release; re-compressing an extracted copy changes its checksum.

For another version, download the archive and checksum from the same release's **Assets** list on the [GitHub Releases page](https://github.com/128technology/router-staging/releases). Do not use the automatically generated **Source code** archive. Keep the version number and filenames consistent in the commands below.

Workstation checksum and GPG verification are optional. The router checks the checksum again after transfer as part of the commands below. For workstation verification steps, see [Verify a release](docs/verify-release.md).

### On the router: transfer, check, and unpack

Using approved media, copy the original archive and its checksum into the same directory on the router. Do not copy an automatically extracted or re-compressed archive. Then, from that directory, paste these commands on the router:

```sh
sha256sum -c router-staging-0.5.2.tar.gz.sha256
tar -xzf router-staging-0.5.2.tar.gz
cd router-staging-0.5.2
./router-staging --version
```

The checksum is checked again after transfer. If it fails, stop and copy the original archive and checksum again; do not re-compress the archive. The script reports the required and detected Python versions if the installed version is too old. The router needs `/usr/bin/python3` 3.9 or later, RPM, and systemd; the script installs no dependencies and needs no internet connection.

Run the commands below from the extracted directory, keeping the script and `profiles/` together. If you use a custom profile, transfer it too. The script does not check for or install updates.

## Quick start

From the extracted directory, stage the router with one command:

```sh
sudo ./router-staging --stage
```

The script inspects the router, selects the built-in profile that matches its visible memory, and checks that it is safe to proceed. If every check passes, it stops the `salt-minion` and `128T` services and applies the profile's settings to `local.init`. If a dry-run check fails, it stops without changing the router and explains why.

When it finishes, the script prints an `APPLY_RUN_ID` and the path to the run's audit. Keep the ID: you need it to undo the changes. To restore the original configuration before the router is commissioned, run:

```sh
sudo ./router-staging --rollback APPLY_RUN_ID
```

If the requested settings were already present, the script makes no changes, and rollback reports that there is nothing to restore.

Run `./router-staging --help` to list every option. Help does not require root access. `./router-staging --version` prints the script version without root, a profile, or network access.

## Step-by-step staging

`--stage` runs a dry run and then applies its plan without pausing. To review each step before changing the router, run the steps separately.

### 1. Inspect the router

```sh
sudo ./router-staging --inventory
```

Inventory displays a readable summary of the installed SSR build, hardware, PCI network controllers, and visible memory in MiB. It changes nothing. The audit path printed by the command contains the same inventory as structured JSON in the `inventory` event. Inventory does not approve the hardware.

### 2. Preview the changes

```sh
sudo ./router-staging --dry-run
```

The dry run selects and checks the profile, then creates a private plan and audit without changing `local.init`. It reports which services are running and would be stopped, but stops nothing. The audit records each built-in profile's match result and the selected profile's name and SHA-256. The dry run prints a `DRY_RUN_ID` for the next step. A successful dry run does not guarantee that a later write operation will succeed.

### 3. Apply the plan

```sh
sudo ./router-staging --apply DRY_RUN_ID
```

Apply requires a completed dry run. Before making changes, it checks that the profile, hardware, software, script version, and original configuration still match the reviewed plan. Use the same `--profile <profile.json>`, or none, as the dry run. If the requested settings are already present, it reports that no router changes are needed.

Apply prints its own `APPLY_RUN_ID`, separate from the `DRY_RUN_ID`. Use the `APPLY_RUN_ID` with `--rollback`, as shown in the [quick start](#quick-start).

### Hardware the built-in profiles don't cover

```sh
sudo ./router-staging --create-profile
```

This writes a root-only (`0600`) draft custom profile named `router-profile-draft.json` in the current directory. It fills in the installed SSR build and the measured visible memory as both the minimum and maximum. Use wider memory bounds only after qualifying them on the target hardware. The draft leaves `overrides` empty; add only settings approved for the target hardware. Run the command in a private local directory on a filesystem that supports hard links. It does not read or change `local.init`, stop services, or overwrite an existing file.

The draft is not approved automatically. Review and qualify it before use, then pass it with `--profile router-profile-draft.json` to `--dry-run`, `--apply`, or `--stage`.

## Profiles

### Built-in profiles

Without `--profile`, the script reads every `*.json` file in the `profiles` directory next to it and uses the one whose memory range contains the router's visible memory (`MemTotal`, which is somewhat below the installed RAM):

| Profile | Visible memory (MiB) |
| --- | --- |
| [`8gb`](profiles/8gb.json) | 6144–10239 |
| [`16gb`](profiles/16gb.json) | 10240–20479 |

Both profiles set `init.juteMaxBufferSize` and `secureCommunication` keepalives. The 8 GB profile also sets `sysLimitsOverride` table sizes; the 16 GB profile leaves any existing system limit overrides unchanged and does not add them.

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
    },
    "secureCommunication": {
      "conductorSshdClientKeepAliveInterval": 10,
      "conductorSshdClientKeepAliveMaxAttempt": 3,
      "interConductorRouterKeepAliveInterval": 10,
      "interConductorRouterKeepAliveMaxAttempt": 3,
      "interNodeKeepAliveInterval": 2,
      "interNodeKeepAliveMaxAttempt": 5,
      "sshdClientKeepAliveInterval": 2,
      "sshdClientKeepAliveMaxAttempt": 5
    }
  }
}
```

The script accepts these settings; values must be JSON integers:
- `init.juteMaxBufferSize` (at least 1000000).
- Under `sysLimitsOverride` (0 or more): `accessPolicyTableSize`, `actionPoolSize`, `fibTableSize`, `flowTableSize`, `sessionCacheSize`, and `sourceLookupTableSize`.
- Under `secureCommunication` (1 or more): `conductorSshdClientKeepAliveInterval`, `conductorSshdClientKeepAliveMaxAttempt`, `interConductorRouterKeepAliveInterval`, `interConductorRouterKeepAliveMaxAttempt`, `interNodeKeepAliveInterval`, `interNodeKeepAliveMaxAttempt`, `sshdClientKeepAliveInterval`, and `sshdClientKeepAliveMaxAttempt`.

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
