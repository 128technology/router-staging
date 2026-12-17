# Router Staging

`router-staging` prepares a clean SSR 7.0.7 router offline in prepartion for onboarding to either a Mist-managed or conductor-managed environment. It checks the unit against a supplied hardware profile, then applies only the `local.init` overrides listed in that profile. Every produces a full audit of operations and changes can be rolled back before commissioning.

The tool does not install or upgrade SSR, set router identity, commission a replacement, or migrate a router to Mist.

## Before you start

You need:
- The exact SSR 7.0.7 build you plan to deploy. The system must already have `/usr/bin/python3` (3.9 or later), RPM, and systemd. The script installs no dependencies and needs no internet connection.
- A fresh installation with a product-generated `local.init`.
- A private JSON profile qualified for that exact build and hardware variant. Qualify port mapping, replacement-unit fencing, and any resource overrides before approving the profile. Do not reuse a profile across memory variants.

Keep the router isolated from management networks, and don't run other configuration tools while staging. Confirm the router has not been commissioned before running the script. It checks local services and the marker for applied Mist configuration, but does not check Conductor settings or verify network isolation, prior use, or physical port wiring.

The script manages the `salt-minion` and `128T` services itself. Dry run reports which are running and that apply will stop them, but it doesn't stop anything. Apply and rollback stop Salt first, so it can't restart SSR, then stop SSR and confirm both are inactive before touching `local.init`. They only stop services after the profile or rollback transaction checks pass. A service in the `failed` state blocks staging until you check its journal. The services stay stopped afterward. They start again at the next reboot or when you start them through the supported procedure.

<!-- TODO: After the first GitHub upload, link "download the pinned executable" to the versioned release asset. See .github/instructions/release-reminders.instructions.md. -->
To transfer the tool to an isolated router, download the pinned executable and its detached signature from the project's GitHub release on a connected workstation. Verify the signature with a release key obtained through a trusted channel, then transfer the verified files to the router. If you already have a qualified private profile, transfer it too. The script does not check for or install updates.

## Quick start

Run `./router-staging --help` to see what each option does, when a profile is
required, and which ID to use for apply or rollback. Help does not require
root access or a profile.

```sh
./router-staging --version
# Optional: inspect hardware and software without writing a profile.
sudo ./router-staging --inventory
# If you don't already have a qualified profile, create one in a private local directory.
sudo ./router-staging --create-profile
sudoedit approved.private.json
# Review and qualify the profile before using it.
sudo ./router-staging --dry-run --profile approved.private.json
# Review the plan and audit. Use the DRY_RUN_ID printed by the tool.
sudo ./router-staging --apply DRY_RUN_ID --profile approved.private.json
```

`--version` prints the script version. It works without root, a profile, a Git checkout, or network access.

`--inventory` reports the hardware and software details needed to qualify a profile. It does not approve the hardware.

`--create-profile` writes a root-only (`0600`) draft named `approved.private.json` in the
current directory. It fills in the installed SSR build, image marker, DMI and PCI
network identifiers, and the measured visible memory as both the minimum and maximum.
Use wider memory bounds only after qualifying them on the target hardware. The draft
leaves `overrides` empty; add only settings approved for the target hardware. Run
the command in a private local directory on a filesystem that supports hard links.
It does not read or change `local.init`, stop services, or overwrite an existing file.
Despite the filename, the draft is not approved automatically.

`--dry-run` checks the profile and creates a private plan and audit without changing router configuration. A successful dry run does not guarantee that a later write or online operation will succeed.

`--apply` requires a completed dry run. It checks that the profile, hardware, software, script version, and original configuration still match the approved plan before making changes. If the requested settings are already present, it reports that no router changes are needed.

To run both phases in one command, use `--stage`:

```sh
sudo ./router-staging --stage --profile approved.private.json
```

This runs the dry run first, then applies its saved plan without pausing for review. A failed dry run prevents apply. Use the separate commands above when you need to review the plan before making changes.

Apply prints an `APPLY_RUN_ID`, separate from the `DRY_RUN_ID` printed by the dry run. Before executing, pass the `APPLY_RUN_ID` to `--rollback` to restore the saved configuration:

```sh
sudo ./router-staging --rollback APPLY_RUN_ID
```

If the apply made no changes, it created no backup, and rollback reports that there is nothing to restore.

If staging is interrupted, keep the router isolated and use the `APPLY_RUN_ID` shown in the pending-transaction message to rollback changes. The tool blocks new apply runs until that transaction is resolved.

Rollback won't overwrite a configuration that matches neither saved snapshot. It also stops if a service fails to stop or Mist configuration has been applied. Use rollback only before commissioning. If rollback stops, keep the router isolated and ask your support team to review the private audit. Don't delete the pending record or overwrite the configuration as part of routine staging.

## Private profile format

The profile is the per-hardware file supplied with `--profile`. This example shows every supported override using synthetic values, **not recommended settings**. Replace the build, image marker, DMI identifiers, PCI inventory, and memory range with values qualified for your hardware. Do not apply this example as-is.

Set `image_release` to `null` for a qualified package-based install. For an image install, use the exact marker reported by `--inventory`.

Some VMs do not expose a DMI board name. If `--inventory` reports `"board_name": null`,
use that value in the profile for the qualified VM. It matches only an absent or blank
board name, not a reported name. The vendor, product name, valid system UUID, and PCI
network inventory are still required.

```json
{
  "schema": 1,
  "rpm_build": "7.0.7-example.el9.x86_64",
  "image_release": "example-ssr-image",
  "hardware": {
    "dmi": {
      "sys_vendor": "Example Vendor",
      "product_name": "Example Router",
      "board_name": "Example Board"
    },
    "pci_network": {
      "0000:01:00.0": {
        "vendor": "0x1234",
        "device": "0x5678",
        "subsystem_vendor": "0x1234",
        "subsystem_device": "0x0001"
      }
    },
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

List only settings that are approved for this hardware. Omit a setting to leave it unchanged; omission does not remove a value already present. Keep `overrides` empty until measurements show which settings are needed before first contact. The script does not choose settings based on memory size.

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

Run `python3 -m unittest discover -s tests -v` as root on Linux in an isolated test environment. Follow the [versioning instructions](.github/instructions/versioning.instructions.md) before pushing. Use synthetic fixtures only.

Before publishing, check the release package and reachable Git history for private deployment information. Test the exact signed artifact offline on every supported hardware and software combination, including repeat runs, interrupted-write recovery, and audit-write failures. Publish the detached signature alongside the artifact.

## License

This project is licensed under the [MIT License](LICENSE).
