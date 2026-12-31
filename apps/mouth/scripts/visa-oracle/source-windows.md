# Visa Oracle source windows

The table describes reviewed production envelopes from sequence 38 onward. It cannot tell
which pack is active. Only an exact match to a verified response can select a row.
Times are UTC with six fractional digits. The engine considers the last instant current.
A millisecond client must round the first instant up and stop before the last ambiguous
millisecond. Do not infer a new end time from receipt or cache age.

This interval only describes source freshness. It cannot extend the lifetime of an
individual decision. A birthday or a change in permit status can alter the answer
within that interval. Recheck time-dependent facts at the point of use.

## Updating the projection

Use a clean checkout at the repository root with the locked backend environment.
The replay driver imports backend settings. Use only the disposable test environment
from the source window step in CI. It needs no database, active credentials or traffic.
Include a new signed envelope in the review before activation. Independently confirm its provenance and add the reviewed
file SHA-256 to `REVIEWED` in `generate-source-windows.py`. Keep historical rows.

```sh
python -IB apps/mouth/scripts/visa-oracle/generate-source-windows.py --write
git diff -- 'apps/mouth/src/app/(visa-oracle)/visa-oracle/_lib/source-windows.generated.json'
shasum -a 256 'apps/mouth/src/app/(visa-oracle)/visa-oracle/_lib/source-windows.generated.json'
```

Check the version, identity, predecessor, start and earliest source deadline against the
reviewed input. A change to an older row or an unsupported interval needs investigation.
The pack must cover the entire window. A rule or product can remain inactive throughout.
An activation or deactivation after the start up to and including the last instant
requires another interval. After review, pin the table digest in `assert-source-windows.mjs`
and run the same checks as the Visa Oracle fullstack job. Audit the scanner findings
against the reviewed envelope, payload and table hashes when updating these pins.

```sh
python -IB apps/mouth/scripts/visa-oracle/generate-source-windows.py --check
node apps/mouth/scripts/visa-oracle/assert-source-windows.mjs --ci
python -IB apps/mouth/scripts/visa-oracle/test_source_windows.py
```

The web build refreshes the article exports first and checks the table bytes before Next.js bundles the app. Only the fullstack job derives them
from the engine. A successful build grants no authority to sign, activate or roll back a
pack. Check client compatibility and recovery separately before any activation.
