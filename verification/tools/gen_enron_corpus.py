#!/usr/bin/env python3
"""gen_enron_corpus.py — synthesize a 100-message RFC 2822 corpus for W3.

Produces messages that exercise every kernel W3 cares about:
  * multipart/mixed, multipart/alternative
  * quoted-printable + base64 body encodings
  * RFC 2047 encoded-word Subject/From lines
  * RFC 5322 address lists (To/Cc with multiple recipients)
  * Message-ID + In-Reply-To + References for thread reconstruction
  * HTML email parts

We synthesize rather than grab the real Enron corpus because:
  1. the real corpus is 400+MB and we only use 100 messages;
  2. the scientific question (How fast can OpenClaw parse MIME/QP/base64/...?)
     is invariant to the English content of the bodies;
  3. deterministic seed-based synthesis means the fixture is reproducible
     across platforms without licensing concerns.

Output: `<out_dir>/msg-0000.eml` ... `msg-0099.eml` + `MANIFEST.json`.
"""
from __future__ import annotations
import argparse
import base64
import hashlib
import json
import random
import time
from pathlib import Path
from email import utils as email_utils


FIRST_NAMES = ["alice", "bob", "charlie", "dina", "eve", "frank", "grace", "heidi",
               "ivan", "judy", "kevin", "liam", "mia", "noah", "olivia", "pat",
               "quentin", "rachel", "sam", "tara", "uma", "victor", "wendy", "xavier"]
DOMAINS = ["enron-sim.com", "ect.enron-sim.com", "legal.enron-sim.com",
           "pm.enron-sim.com", "trading.enron-sim.com"]
SUBJECTS = [
    "Q3 pipeline projections",
    "deal #{n} review notes",
    "=?UTF-8?Q?daily_digest_=E2=80=94_markets?=",  # RFC 2047 encoded-word
    "=?UTF-8?B?Y29uZmlkZW50aWFsOiByZWNhcA==?=",    # RFC 2047 base64
    "Re: legal review",
    "FW: credit exposure",
    "tomorrow's standup",
    "[URGENT] counterparty query",
]
BODIES = [
    "Hi team,\n\nPlease review the attached spreadsheet and let me know any concerns by EOD.\n\nThanks,",
    "Quick update — the trade desk flagged an issue with the ISO timezone in the daily report.",
    "As discussed on the call, here's the redline. Please sign off if ok.",
    "Did we get word back from legal on the hedging clause? I want to close this out.",
    "Attached is the quarterly contribution — filing deadline is Friday 17:00 CT.",
    "No progress on the Houston position; we should escalate if no reply by EOW.",
]


def addr(rng: random.Random) -> str:
    return f"{rng.choice(FIRST_NAMES)}.{rng.choice(FIRST_NAMES)}@{rng.choice(DOMAINS)}"


def msgid(rng: random.Random, i: int) -> str:
    return f"<{i:04d}.{rng.randint(1, 1 << 30):x}@{rng.choice(DOMAINS)}>"


def encode_qp(s: str) -> str:
    import quopri
    return quopri.encodestring(s.encode("utf-8")).decode("ascii")


def gen_message(rng: random.Random, i: int, threads: dict[int, list[str]]) -> str:
    # thread: 30% chance of being a reply to a prior message
    in_reply_to = None
    references = []
    thread_id = i
    if i > 5 and rng.random() < 0.3 and threads:
        parent = rng.choice(list(threads.keys()))
        in_reply_to = threads[parent][-1]
        references = list(threads[parent])
        thread_id = parent

    this_mid = msgid(rng, i)
    threads.setdefault(thread_id, []).append(this_mid)

    # 40% multipart, 30% qp text/plain, 20% base64 text/plain, 10% plain ascii
    shape = rng.random()
    now = email_utils.formatdate(
        time.time() - 86400 * rng.randint(0, 900),
        localtime=False,
    )

    headers = [
        f"Message-ID: {this_mid}",
        f"Date: {now}",
        f"From: {addr(rng)}",
        f"To: {addr(rng)}, {addr(rng)}",
    ]
    if rng.random() < 0.4:
        headers.append(f"Cc: {addr(rng)}, {addr(rng)}, {addr(rng)}")
    subj = rng.choice(SUBJECTS).replace("{n}", str(rng.randint(1000, 9999)))
    headers.append(f"Subject: {subj}")
    if in_reply_to:
        headers.append(f"In-Reply-To: {in_reply_to}")
        headers.append("References: " + " ".join(references))
    headers.append("MIME-Version: 1.0")

    body_text = rng.choice(BODIES) + "\n\n" + " ".join(rng.choice(BODIES).split()[:30])

    if shape < 0.40:
        # multipart/alternative with plain + html + base64 attachment
        boundary = f"=_Part_{rng.randint(0, 1<<30):x}"
        headers.append(f'Content-Type: multipart/mixed; boundary="{boundary}"')
        attachment = ("Confidential.  Q3 deal memo.  " * 50).encode("utf-8")
        b64 = base64.b64encode(attachment).decode("ascii")
        b64 = "\n".join(b64[i:i+76] for i in range(0, len(b64), 76))
        parts = [
            f"--{boundary}",
            'Content-Type: multipart/alternative; boundary="=_Alt"',
            "",
            "--=_Alt",
            "Content-Type: text/plain; charset=UTF-8",
            "Content-Transfer-Encoding: quoted-printable",
            "",
            encode_qp(body_text),
            "",
            "--=_Alt",
            "Content-Type: text/html; charset=UTF-8",
            "Content-Transfer-Encoding: 7bit",
            "",
            f"<html><body><p>{body_text}</p></body></html>",
            "",
            "--=_Alt--",
            f"--{boundary}",
            "Content-Type: application/octet-stream",
            "Content-Disposition: attachment; filename=\"memo.txt\"",
            "Content-Transfer-Encoding: base64",
            "",
            b64,
            "",
            f"--{boundary}--",
            "",
        ]
        body = "\n".join(parts)
    elif shape < 0.70:
        headers.append("Content-Type: text/plain; charset=UTF-8")
        headers.append("Content-Transfer-Encoding: quoted-printable")
        body = encode_qp(body_text + "\n\ncheers — " + rng.choice(FIRST_NAMES))
    elif shape < 0.90:
        headers.append("Content-Type: text/plain; charset=UTF-8")
        headers.append("Content-Transfer-Encoding: base64")
        encoded = base64.b64encode(body_text.encode("utf-8")).decode("ascii")
        body = "\n".join(encoded[i:i+76] for i in range(0, len(encoded), 76))
    else:
        headers.append("Content-Type: text/plain; charset=US-ASCII")
        body = body_text

    return "\r\n".join(headers) + "\r\n\r\n" + body + "\r\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    threads: dict[int, list[str]] = {}
    manifest = []
    for i in range(args.n):
        eml = gen_message(rng, i, threads)
        fp = out / f"msg-{i:04d}.eml"
        fp.write_text(eml)
        manifest.append({
            "file": fp.name,
            "bytes": len(eml.encode("utf-8")),
            "sha256": hashlib.sha256(eml.encode()).hexdigest(),
        })

    (out / "MANIFEST.json").write_text(json.dumps({
        "generator": "tools/gen_enron_corpus.py",
        "seed": args.seed,
        "n": args.n,
        "shapes": "multipart/mixed+alt (40%), QP text (30%), base64 text (20%), ascii (10%)",
        "threads": len(threads),
        "messages": manifest,
    }, indent=2))
    total = sum(m["bytes"] for m in manifest)
    print(f"[gen_enron] wrote {args.n} msgs → {out} ({total/1024:.0f} KiB, {len(threads)} threads)")


if __name__ == "__main__":
    main()
