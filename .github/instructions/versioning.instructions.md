---
description: "Apply when changing router-staging or preparing project commits to push."
applyTo: "**"
---

# Router staging versioning

- Embed one literal Semantic Version (`MAJOR.MINOR.PATCH`) in the `router-staging` script. Use it for both `router-staging --version` and audit metadata. Do not derive the version from Git, a separate file, the installed SSR version, or a network request.
- Before pushing new project commits, bump the embedded version once for the outgoing batch. Use a patch bump for fixes or documentation-only changes, a minor bump for backward-compatible features, and a major bump for breaking changes. For example, a batch of fixes bumps `1.2.3` to `1.2.4`, even if it contains several commits. Include the bump in the outgoing commits; do not amend an already-pushed commit.
- Before pushing, run `./router-staging --version` and verify that it exits successfully and prints exactly one line, `router-staging <version>`, with the new embedded value. This command must work offline without root or configuration and exit before staging preflight or audit creation. When publishing a release, its tag must match the embedded version with a `v` prefix (for example, `v1.2.4`).
