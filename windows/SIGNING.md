# Windows release signing

The SignPath Foundation application is pending. Leave the integration branch unmerged until the free subscription and certificate are approved. Keep historical release assets unchanged and use a new version for the first signed release.

## Configuration after acceptance

1. Require MFA for everyone with repository or signing access. Connect the [GitHub build integration](https://docs.signpath.io/trusted-build-systems/github) to this repository only. Restrict production signing to this repository, its desktop workflow and main branch. Require manual approval by the maintainer.
2. Configure two GitHub artifact ZIPs, each containing one Authenticode target at the root. Match only `Waymark.exe` and `Waymark-*-Windows-Setup.exe` respectively. Enforce product name Waymark and matching release versions. Require timestamping. Exclude dependencies from signing.
3. Set the repository variables `SIGNPATH_ORGANIZATION_ID`, `SIGNPATH_PROJECT_SLUG`, `SIGNPATH_POLICY_SLUG`, `SIGNPATH_APP_CONFIG` and `SIGNPATH_INSTALLER_CONFIG` from the approved project. Store the limited submitter token only in the GitHub Actions secret `SIGNPATH_API_TOKEN`. Keep approval authority separate.
4. Confirm the Foundation certificate subject with the provider before the first build. Update the public policy to reflect approval and check the version before merging. A merge to main starts release publication.

## Release checks

Review the source commit and workflow run for both requests. Approve the app first, then the installer. Each waits up to one hour. A rejection, timeout, invalid signature, missing timestamp, wrong signer, metadata mismatch or failed scan stops publication. Resolve the cause before retrying. Never substitute unsigned files.

Pull requests exercise packaging and signature rejection without the submitter token. Local builds are unsigned. Only the final installer and its SHA-256 file go to the Windows release. The separate macOS build keeps its existing ad hoc signature.
