# Release Checklist

Before tagging a public release:

1. Update `pyproject.toml` `version`; `__init__.__version__` is derived from installed metadata.
2. Update `CHANGELOG.md`, and change the install commands in `README.md` from the
   Git address to the PyPI package.
3. For each engine line in `compatibility.json` `engine.lines`, run the manual
   **Engine compatibility canary** workflow against the exact engine candidate
   tag or full commit SHA and record its run URL.
4. Set that line's `engine_candidate_sha` to the exact 40-character commit
   selected by that canary. Never infer or invent it. Before publication, keep
   that line's `release_state` set to `candidate` so ordinary CI builds only
   that immutable revision.
5. Verify each line's public engine tag dereferences to that exact commit and
   the matching engine artifact is on PyPI. Then change that line's
   `release_state` to `released` and require ordinary CI to pass against the
   PyPI artifact.
6. Run `python scripts/check_schema_compatibility.py`.
7. Validate the canonical, binding, composed-contract, and specialized
   `ValidationReportV1` schemas with all references resolved.
8. Test the minimum and newest supported SQLMesh dependency lines.
9. Confirm strict malformed-contract, duplicate, and one-to-one coverage tests.
10. Install the package from the candidate wheel in a separate SQLMesh project.
11. Confirm a missing-column payload fails with `SQLMESH_COLUMN_MISSING`.
12. Confirm matrix mode across at least two SQLMesh projects or gateways.
13. Run available live gateway smoke checks.
14. Verify required CI passes against each engine line's exact pin from public
    PyPI. Released mode never falls back to source, and required CI never
    consumes engine `main`.
15. Verify the adapter tag exactly matches `pyproject.toml` and
    `compatibility.json`.
16. Build the wheel and sdist once, test that exact wheel against each engine
    line, and generate
    `SHA256SUMS` plus `release-provenance.json`.
17. Publish those bytes through the protected `pypi` environment using OIDC
    Trusted Publishing.
18. Verify PyPI reports the exact wheel and sdist hashes before creating the
    GitHub Release.
19. Attach the exact artifacts, checksums, provenance, compatibility manifest,
    and public schemas to the matching immutable GitHub Release.

The public package is release-ready only when the integration matrix, package
build, schema checks, minimum/latest dependency matrix, and at least one real
SQLMesh project harness pass.
