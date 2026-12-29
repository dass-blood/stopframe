---
title: Contributing
description: Report a bug, propose a layout or prepare a tested change to stopframe.
---

Use [GitHub issues](https://github.com/dass-blood/stopframe/issues) for incorrect values, missing support and feature proposals. Discuss larger changes before starting. Use the [private reporting path](../security/) for vulnerabilities.

## Report a decoding bug

Include the Blood, stopframe and GDB versions, architecture, build flags, breakpoint and a minimal fixture. State the expected value and what stopframe printed. Redact secrets in arguments, locals and program output.

## Send a patch

1. Clone the repository and create a branch. Keep one change per pull request. Read [CONTRIBUTING.md](https://github.com/dass-blood/stopframe/blob/main/CONTRIBUTING.md).
2. Add a test that fails before the fix. For a runtime change, follow the [fingerprint guide](../fingerprints/).
3. Match nearby code and avoid runtime dependencies. If the bytes cannot establish the value, return an unsupported reason.
4. With Ruff installed in your development environment, run `ruff check .` from the repository root. Run the [full test suite](../tests/) and identify anything you could not run.
5. Check the README, supported types and limits. Include the failing example and verification in your pull request.

## Preview documentation

Use Node 24.24.0 with npm 11.21.3. From the repository root, build the production site for local search.

```sh
cd site
npm ci
npm run build
npm run preview
```

Open the printed origin under `/stopframe/`. Follow a search result to a nested page and reload it. Pull requests build the site. Main branch pushes also deploy it.

[Read the security policy and license →](../security/)
