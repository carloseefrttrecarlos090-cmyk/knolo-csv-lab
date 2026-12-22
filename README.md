# CSV loss lab for Knolo

Find out how a CSV import lost data, reproduce the behavior in Python, and check which diagnostic an agent retrieved. Six synthetic records travel with the code. No dataset, API key, model or external search service is required.

For example, a two-column feed with headers `id,id` and values `001,002` can appear to have a single field containing `002`. This lab reproduces the overwrite with Python's DictReader, compares it to positional parsing and retrieves the matching diagnostic through Knolo MCP.

## Run

Tested on Linux with Python 3.12.16 and Node.js 24.24.0. Use an empty output path for each command. Install once, then run offline.

```sh
npm ci --ignore-scripts --no-audit --no-fund
python3 lab.py archived --snapshot
python3 lab.py fresh --repeat
```

The first check unpacks the published V5 image and original query bundle from `snapshot.json`, checks both SHA-256 pins and runs the CLI verifier and citation tool on the saved bytes. Run them separately with

```sh
npx --no-install knolo receipt verify archived/duplicate-headers.json --pack archived/skills.v5
npx --no-install knolo receipt cite archived/duplicate-headers.json --pack archived/skills.v5
```

The second check runs every CSV fixture, writes the cards under `fresh/skills`, and uses knolo-box to build a V5 image from only those cards and an empty managed directory. It starts @knolo/mcp over stdio with the generated mount, requires one correct source for each query and tests a miss. Each successful query produces a portable receipt with separate verify and cite JSON outputs in `fresh/`. A second build in a separate temporary home must reproduce the image pin. Receipt IDs, elapsed times and bundle hashes can vary on fresh runs.

| MCP query | Failure reproduced | Diagnostic check |
| --- | --- | --- |
| duplicate headers | Later value shadows the first | Compare mapping with positional fields |
| embedded newline | Line splitting glues two words | Preserve the quoted CRLF |
| invisible signature | BOM changes the first key | Decode once with utf-8-sig |
| leading zeros | Integer inference drops padding | Compare the original identifier as text |
| ragged records | Missing, empty and extra fields differ | Inspect row width before projection |
| unterminated quote | Next record disappears | Detect the incomplete field in strict mode |

## Archived evidence

These are the verify and cite results for the included duplicate headers query, in that order.

```json
{
  "ok": true,
  "version": "knolo-receipt-bundle-v1",
  "type": "openclaw-knolo-query-v1",
  "receiptId": "qr_97ae8c094b7a4d429d1026f9",
  "byteSha256": "49420825e8ec6fa773b3aaf77fd0d6104ae6cf332fc23fdc32b70ab7b22a7743",
  "stateRoot": "sha256-e21fce3f8bc3ea04164126e167db322e27601b94afe96dd8db1e7642199732e1",
  "principal": "box:reader",
  "redactedCaller": false,
  "integrity": "record-and-replay",
  "decision": "allow"
}
```

```json
{
  "version": "knolo-verified-answer-v1",
  "bundleSha256": "sha256-84000709be42ed8be1683cfccc59d46c02315b668cb4c778b87838b2a8b34434",
  "pack": {
    "byteSha256": "49420825e8ec6fa773b3aaf77fd0d6104ae6cf332fc23fdc32b70ab7b22a7743",
    "stateRoot": "sha256-e21fce3f8bc3ea04164126e167db322e27601b94afe96dd8db1e7642199732e1"
  }
}
```

## What the evidence covers

The receipt lets a reviewer replay a specific retrieval and its authorization decision. The Python fixtures independently test the CSV behavior. They cover the standard library's default dialect and the single strict parsing case shown here. Real feeds can use other dialects, encodings and schemas. Never infer a missing identifier from a receipt.

All examples and diagnostics are original, synthetic and AI-assisted. The source, cards and snapshot are offered under Apache-2.0. See [LICENSE](LICENSE). Dependencies retain their respective licenses.
