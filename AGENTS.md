# Publishing 3D Design MCP updates

Publish completed, tested changes to this MCP or its bundled desktop plugin to the public repository **mdearmon/3D-Print-Design-MCP**. Check the remote branch head before preparing the update. Keep local-only installations, settings, and user projects out of the public change.

Before each push or GitHub write, review the exact candidate commit content locally. A GitHub blob upload already sends the file to GitHub, so complete this check before creating remote blobs or commits.

1. Review changed paths and the full staged diff. Inspect the final contents of every changed file, plus every commit that will be pushed. Include new files, fixtures, binary metadata, documentation, and commit messages. Prefer a clean snapshot over pushing local history.
2. Scan for credentials, access tokens, private keys, printer access codes, IP addresses, internal hostnames, device identifiers, account details, and machine-specific paths. Review matches in context, including URLs and configuration values. Use an available secret scanner alongside the review.
3. Publish only intended source, dependency locks, documentation, and audited synthetic fixtures. Omit local configuration, logs, generated G-code, virtual environments, CAD exports and personal artwork or projects. Replace machine-specific examples with placeholders. If a file cannot be inspected or a finding cannot be resolved, stop before uploading and report the blocker.
4. Run the relevant local tests. Publish the audited changes against the verified branch head without force-pushing. Confirm the resulting commit on GitHub and report its link and the checks performed.

Keep this process local up to the GitHub write. A public release of source does not authorize printer dispatch or publication of design files.

## Enable the Git hook

Run `git config --local core.hooksPath .githooks` from this checkout after cloning. The hook uses Python 3 and scans every outgoing commit, including intermediate commits, before Git sends it. It blocks pushes on findings or scan errors and reports locations without printing matched values. Its patterns catch common leaks and require an explicit review for new binary files. Keep reviewing the staged changes because patterns cannot recognize every sensitive value.

GitHub API writes do not run local Git hooks. Before any API write, run the same hook locally against a candidate commit containing the exact files to upload. Feed it a Git pre-push input record for the candidate and its base commit.
