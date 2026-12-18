---
description: "Apply when preparing router-staging commits to push, publishing a GitHub release, or editing README download instructions."
applyTo: "**"
---

# Router staging release reminders

Complete each open item when its trigger occurs, then mark it done or delete it in the same commit.

- [ ] **When the project is first uploaded to the public 128 Technology GitHub repository:** in `README.md`, turn "download the release archive" into a link to the `router-staging-<version>.tar.gz` asset of the matching versioned release, for example `https://github.com/128technology/<repo>/releases/download/v<version>/router-staging-<version>.tar.gz`. Link the `.sha256` checksum and detached `.asc` signature the same way. Use a versioned tag, not `releases/latest`, so the link stays pinned. Update both links for each new release so the tag matches the embedded version. Remove the `TODO` comment in `README.md` after adding the link.
