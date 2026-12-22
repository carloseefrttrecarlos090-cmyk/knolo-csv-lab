# SPDX-License-Identifier: Apache-2.0
"""Reproduce CSV data loss, build a local V5 pack and replay MCP receipts."""
import argparse
import base64
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading

HERE = Path(__file__).resolve().parent
BIN = HERE / "node_modules" / "@knolo"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def examples():
    """Each observation is computed and checked before a card can be indexed."""
    def rows(text):
        return list(csv.reader(io.StringIO(text, newline="")))

    data = "id,id\n001,002\n"
    last = next(csv.DictReader(io.StringIO(data)))
    _, row = rows(data)
    check(last == {"id": "002"} and row == ["001", "002"], "duplicate")
    yield "duplicate headers", data, (
        f"DictReader returns {last!r}. Positional parsing retains {row!r}. "
        "Check len(set(header)) == len(header) before mapping keys. "
        "Quarantine collisions and request a column mapping. Do not guess which id to keep."
    )

    data = 'id,note\r\n9,"left\r\nright"\r\n'
    flat = list(csv.reader(data.splitlines()))[1][1]
    intact = rows(data)[1][1]
    check(flat == "leftright" and intact == "left\r\nright", "newline")
    yield "embedded newline", data, (
        f"splitlines() silently joins the quoted field as {flat!r}. "
        f"Open the text stream with newline='' and pass it directly to csv.reader "
        f"to preserve {intact!r}. Count records after parsing."
    )

    data = "\ufeffid,name\n7,Luz\n"
    raw = data.encode("utf-8")
    key = rows(raw.decode("utf-8"))[0][0]
    clean = rows(raw.decode("utf-8-sig"))[0][0]
    check(key != "id" and clean == "id", "signature")
    yield "invisible signature", data, (
        f"UTF-8 decoding leaves a leading BOM in {key!r}, so lookup by id fails. "
        f"For an agreed UTF-8 feed decode bytes once with utf-8-sig to obtain {clean!r}. "
        "Never strip this character from arbitrary positions in field values."
    )

    data = "code\n00047\n"
    code = rows(data)[1][0]
    cast = str(int(code))
    check(cast == "47" and code == "00047", "zeros")
    yield "leading zeros", data, (
        f"Integer conversion turns {code!r} into {cast!r}. Declare identifiers as text "
        "before inference. If only the converted value remains, recover the original "
        "from the source. Padding is ambiguous without a width contract."
    )

    data = "id,tag\n1\n2,\n3,x,y\n"
    records = list(csv.DictReader(io.StringIO(data)))
    check(records[0]["tag"] is None and records[1]["tag"] == ""
          and records[2][None] == ["y"], "width")
    yield "ragged records", data, (
        "DictReader supplies None for the missing field, '' for the explicit empty "
        "field and stores surplus ['y'] under key None. Compare every row width to "
        "the header width before projection. Preserve the distinction in diagnostics."
    )

    data = 'id,note\n1,"oops\n2,ok\n'
    check(len(rows(data)) == 2, "permissive")
    try:
        list(csv.reader(io.StringIO(data), strict=True))
    except csv.Error:
        pass
    else:
        raise ValueError("strict parsing missed the unclosed field")
    yield "unterminated quote", data, (
        "The default reader absorbs 2,ok into the previous field. With strict=True "
        "the reader raises csv.Error on this fixture. Reject the batch before "
        "committing any records. Strict parsing alone does not enforce column counts."
    )


def command(tool, *args):
    name = "knolo" if tool == "cli" else f"knolo-{tool}"
    return ["node", BIN / tool / "bin" / (name + ".mjs"), *args]


def search(config, queries, env):
    """Use stdio only. Read each response before sending the next request."""
    with subprocess.Popen(command("mcp", "--config", config), env=env,
                          cwd=config.parent, text=True, encoding="utf-8",
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        timer = threading.Timer(30, proc.kill)
        timer.start()

        def send(method, params, ident=None):
            msg = dict(jsonrpc="2.0", method=method, params=params)
            if ident is not None:
                msg["id"] = ident
            print(json.dumps(msg), file=proc.stdin, flush=True)
            if ident is None:
                return
            result = json.loads(proc.stdout.readline())
            check(result.get("id") == ident and "result" in result, result)
            return result["result"]

        try:
            send("initialize", dict(protocolVersion="2025-11-25", capabilities={},
                                    clientInfo=dict(name="csv-lab", version="1")), 1)
            send("notifications/initialized", {})
            receipts = {}
            for i, query in enumerate([*queries, "zebraunmatched"], 2):
                reply = send("tools/call", dict(name="knolo_search",
                             arguments=dict(query=query, limit=2)), i)
                check(not reply.get("isError"), reply)
                hits = reply["structuredContent"]["hits"]
                if query not in queries:
                    check(not hits, "Unexpected match for negative control")
                    continue
                path = "skills/" + query.replace(" ", "-") + "/SKILL.md"
                check(len(hits) == 1 and hits[0]["match"] == "all"
                      and path in hits[0]["excerpt"], (query, hits))
                receipts[query] = hits[0]["receiptId"]
            return receipts
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
            timer.cancel()


PIN = "49420825e8ec6fa773b3aaf77fd0d6104ae6cf332fc23fdc32b70ab7b22a7743"
ROOT = "sha256-e21fce3f8bc3ea04164126e167db322e27601b94afe96dd8db1e7642199732e1"
BUNDLE = "84000709be42ed8be1683cfccc59d46c02315b668cb4c778b87838b2a8b34434"


def replay(out):
    """Unpack the fixed example. Reconstruct canonical CLI indentation and final LF."""
    snap = json.loads((HERE / "snapshot.json").read_text(encoding="utf-8"))
    raw = base64.b64decode(snap["imageBase64"], validate=True)
    receipt = (json.dumps(snap["receipt"], indent=2) + "\n").encode()
    check(hashlib.sha256(raw).hexdigest() == PIN, "Wrong snapshot image")
    check(hashlib.sha256(receipt).hexdigest() == BUNDLE, "Wrong snapshot receipt")
    out.mkdir()
    image, bundle = out / "skills.v5", out / "duplicate-headers.json"
    image.write_bytes(raw)
    bundle.write_bytes(receipt)
    for op in ("verify", "cite"):
        subprocess.run(command("cli", "receipt", op, bundle, "--pack", image),
                       cwd=out, check=True, timeout=30)


def build(out):
    out.mkdir()
    env = dict(os.environ, HOME=str(out), USERPROFILE=str(out))
    skills = out / "skills"
    (out / "managed").mkdir()
    queries = []
    for label, data, note in examples():
        folder = skills / label.replace(" ", "-")
        folder.mkdir(parents=True)
        text = f"# CSV {label}\n\nInput (Python literal): {data!r}\n\n{note}\n"
        (folder / "SKILL.md").write_bytes(text.encode())
        queries.append(label)

    def run(tool, *args):
        return subprocess.run(command(tool, *args), check=True, cwd=out, env=env,
                              timeout=30, stdout=subprocess.PIPE).stdout

    cfg = out / "box.json"
    run("box", "init", "--config", cfg, "--skills", skills,
        "--managed-skills", out / "managed", "--agent", "reader")
    scopes = json.loads(cfg.read_text())["scopes"]
    check(all(not v["roots"] for k, v in scopes.items() if k != "skills")
          and set(scopes["skills"]["roots"]) == {str(skills), str(out / "managed")},
          "Refusing unexpected source roots")
    run("box", "build", "--config", cfg)
    box = out / ".knolo" / "box"
    image = box / "skills.v5"
    config = box / "knolo-mcp.json"
    pin = json.loads((box / "pins.json").read_text())["scopes"]["skills"]
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    check(digest == pin["sha256"], "Image mismatch")
    check(digest == PIN and pin["stateRoot"] == ROOT, "Unexpected build pin")
    print("sha256", digest)
    print("stateRoot", pin["stateRoot"])
    for query, rid in search(config, queries, env).items():
        stem = query.replace(" ", "-")
        bundle = out / (stem + ".json")
        run("cli", "receipt", "export", rid, "--config", config, "--out", bundle)
        for op in ("verify", "cite"):
            raw = run("cli", "receipt", op, bundle, "--pack", image)
            result = json.loads(raw)
            if op == "verify":
                check(result["ok"] and result["integrity"] == "record-and-replay"
                      and result["receiptId"] == rid, result)
            else:
                check(result["pack"]["byteSha256"] == digest
                      and result["pack"]["stateRoot"] == pin["stateRoot"]
                      and result["bundleSha256"] == "sha256-" +
                      hashlib.sha256(bundle.read_bytes()).hexdigest(), result)
            (out / f"{stem}.{op}.json").write_bytes(raw)
        print("PASS", query, rid)
    return digest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for local evidence")
    parser.add_argument("--repeat", action="store_true", help="rebuild in a fresh home")
    parser.add_argument("--snapshot", action="store_true", help="replay archived receipt only")
    options = parser.parse_args()
    if options.snapshot:
        if options.repeat:
            parser.error("--snapshot and --repeat are separate checks")
        replay(options.output.resolve())
        raise SystemExit(0)
    original = build(options.output.resolve())
    if options.repeat:
        with tempfile.TemporaryDirectory() as temp:
            check(build(Path(temp) / "second") == original, "Non-reproducible pack")
        print("PASS independent rebuild")
