# Releasing the template

`VERSION` is the single template version source. The agent card, `/livez`,
authenticated `/health`, and image `/app/build-info.json` report that value.
Plugin versions and A2A/ANS protocol versions have their own compatibility rules.

Use Semantic Versioning: patches fix existing behavior, minor versions add
compatible capabilities, and major versions introduce incompatible changes.
During `0.x`, document incompatible changes in the release notes.

## Prepare a release

1. Merge the intended changes and ensure CI passes on `main`.
2. Update `VERSION`, `version` and `appVersion` in
   `deploy/helm/hermes-agent/Chart.yaml`, and `RELEASE_NOTES.md` together in a
   release PR. `scripts/validate_release.py` fails when the chart's versions
   differ from `VERSION`.
3. Validate locally with Python 3.11:

   ```sh
   python3.11 -m venv .venv
   .venv/bin/python -m pip install -r requirements-dev.txt
   .venv/bin/python scripts/run_tests.py
   .venv/bin/python scripts/validate_release.py --tag "v$(cat VERSION)"
   docker build --build-arg VCS_REF="$(git rev-parse HEAD)" -t radius-hermes:release .
   docker run --rm --entrypoint python -e HERMES_HOME=/tmp/hermes -e PUBLIC_URL=https://agent.example.com radius-hermes:release /app/scripts/smoke_image.py
   ```

4. After merging, tag the merged commit and push the tag:

   ```sh
   git switch main
   git pull --ff-only
   git tag -a "v$(cat VERSION)" -m "Release v$(cat VERSION)"
   git push origin "v$(cat VERSION)"
   ```

The Release workflow verifies tag/version agreement and that the tagged commit
belongs to `main`, runs the test suite, builds and checks the container, then
publishes:

- the image, linux/amd64 only, as
  `ghcr.io/radius-workshop/radius-hermes-railway-template:<version>`. It is
  built again from the tag and checked with `scripts/smoke_image.py` before the
  push. There is no `latest` tag.
- the chart, as `oci://ghcr.io/radius-workshop/charts/hermes-agent` version
  `<version>`. Its default image tag is the image above.
- a GitHub Release with the published image's build manifest attached, after
  the image and chart exist.

`<version>` is the tag without the `v`. Pre-releases (`v0.3.0-rc.1`) are
published the same way; semver ranges skip them unless they ask for
pre-releases. Tags with build metadata (`+...`) fail, because an image tag
can't contain `+`. The job summary shows the image digest.

A failed run can be retried through the workflow's manual trigger using the
existing tag. The retry skips an image, chart or GitHub Release that is already
published, and never replaces it. Never move a published tag; fix the problem in
a new version.

The workflow pushes with the run's `GITHUB_TOKEN`. GitHub may create a new
package as private. After the first release that creates each package, an org
owner makes the `radius-hermes-railway-template` and `charts/hermes-agent`
packages public once, in the package's settings (the org's Packages tab), so
clusters can pull them without credentials.

## Manual Railway deployment

The manual deployment workflow checks out the selected revision and requires an
explicit project, environment and service. Store a workspace or account token as
`RAILWAY_API_TOKEN` in the `railway-deploy` GitHub Actions environment. This token
supports linking and deploying across the selected projects; project-scoped
`RAILWAY_TOKEN` credentials cover only one project's environment.
See [Railway token scopes](https://docs.railway.com/cli/login).

## Build provenance and deployment

Hermes defaults to `v2026.9.24`, compatible with the Python 3.11 image. Override
`HERMES_GIT_REF` with a branch, tag, or full commit SHA when testing an upgrade.
`radius-cli`, Foundry (`FOUNDRY_VERSION`), the Linear skill (`LINEAR_SKILL_REF`)
and the Radius skills snapshot (`RADIUS_SKILLS_REF`, a commit of
`radiustechsystems/tools`) default to versions or commits pinned in the
Dockerfile; override the build arg to test an upgrade.
`/app/build-info.json` records the resolved Hermes, Linear skill, and Radius skill
commits and installed Python package versions. CI attaches this manifest to every
release; it contains no credentials.

Some external installers (the Foundry bootstrap script) and transitive
dependencies remain mutable. The manifest
records a build's inputs; it does not guarantee byte-for-byte rebuilds. CI builds
and tests an image on every change; only the Release workflow publishes one, and
neither deploys Railway.
Deploy the desired tag/commit through the Railway workflow or service settings,
then verify `/livez` reports the expected version. `/livez` checks the HTTP process;
verify Hermes responses and any configured integrations separately.

The image installs Telegram, Discord, and Slack chat dependencies from `scripts/requirements-messaging.txt`. These match the pinned Hermes messaging requirements with the optional Discord voice extra excluded: its published PyNaCl constraint conflicts with the upstream security override used by uv. Discord voice-channel support is unavailable in this image; update the messaging pins alongside `HERMES_GIT_REF`.

The pinned Hermes checkout receives a reviewed dependency metadata overlay from `scripts/patch_hermes_dependencies.py`: `PyJWT[crypto]==2.13.0` becomes `2.15.1`. The build fails if the expected upstream declaration changes. Build info preserves the upstream Git commit and records the original and modified source hashes, the applied unified patch and its hash, and the overlay script hash. Runtime and server dependencies still resolve together and pass `pip check`.

PyJWT 2.15.1 includes the [2.15.0 pre-verification payload parser fix](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-42vr-xj54-vc7v) and restores valid Base64URL padding compatibility. The separate [options dictionary mutation advisory](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-gvp8-978c-rx2q) lists no patched version; our DID JWT verifier constructs fresh options dictionaries for unverified inspection and signature/claim verification, avoiding that advisory's shared-dictionary precondition. Regression tests ensure inspection cannot disable later expiration or audience checks. The template fixes ES256K/ES256 algorithms and resolves keys through its own guarded DID/JWKS paths, without PyJWKClient or HMAC verification.
