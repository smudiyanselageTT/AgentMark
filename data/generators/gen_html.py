#!/usr/bin/env python3
"""Generate deterministic HTML pages simulating web content for DOM parsing.

--size test  → ~5MB  (CI)
--size ref   → ~200MB, ~6000 pages with varied sizes 10KB-500KB  (production)
"""
import argparse
import sys
from pathlib import Path

SEED = 42
WORDS = "product price review description category brand model rating stock available shipping delivery warranty support contact information details specifications features overview comparison alternative recommendation quality performance reliability".split()


def _gen_page(rng, page_id, target_kb=None):
    target = (target_kb or rng.randint(10, 500)) * 1024
    parts = [f'<div class="page" id="page-{page_id}">\n']

    parts.append("<nav><ul>\n")
    for _ in range(rng.randint(5, 20)):
        text = " ".join(rng.choice(WORDS) for _ in range(rng.randint(1, 4)))
        parts.append(f'  <li><a href="/p/{rng.randint(1,99999)}">{text}</a></li>\n')
    parts.append("</ul></nav>\n<main>\n")

    while sum(len(p) for p in parts) < target:
        heading = " ".join(rng.choice(WORDS) for _ in range(rng.randint(3, 8)))
        parts.append(f"<section>\n<h2>{heading}</h2>\n")
        for _ in range(rng.randint(2, 8)):
            para = " ".join(rng.choice(WORDS) for _ in range(rng.randint(30, 120)))
            parts.append(f"<p>{para}</p>\n")
        if rng.random() < 0.35:
            rows, cols = rng.randint(3, 15), rng.randint(2, 6)
            parts.append("<table><thead><tr>")
            for c in range(cols):
                parts.append(f"<th>Col{c}</th>")
            parts.append("</tr></thead><tbody>\n")
            for _ in range(rows):
                parts.append("<tr>")
                for _ in range(cols):
                    parts.append(f"<td>{' '.join(rng.choice(WORDS) for _ in range(rng.randint(1,4)))}</td>")
                parts.append("</tr>\n")
            parts.append("</tbody></table>\n")
        if rng.random() < 0.2:
            parts.append('<form action="/submit" method="post">\n')
            for _ in range(rng.randint(2, 8)):
                name = rng.choice(WORDS)
                parts.append(f'  <label>{name}</label><input type="text" name="{name}">\n')
            parts.append("  <button type=\"submit\">Submit</button>\n</form>\n")
        if rng.random() < 0.25:
            for _ in range(rng.randint(1, 5)):
                alt = " ".join(rng.choice(WORDS) for _ in range(rng.randint(2, 6)))
                parts.append(f'<img src="/img/{rng.randint(1,99999)}.jpg" alt="{alt}" width="800" height="600">\n')
        parts.append("</section>\n")

    parts.append("</main>\n")
    if rng.random() < 0.3:
        parts.append("<script>\n")
        for _ in range(rng.randint(5, 20)):
            parts.append(f"  var {''.join(rng.choice('abcdefghijklmnop') for _ in range(8))} = {rng.randint(0,9999)};\n")
        parts.append("</script>\n")
    parts.append("<footer>\n")
    for _ in range(rng.randint(3, 10)):
        parts.append(f'  <a href="/ft/{rng.randint(1,999)}">{"  ".join(rng.choice(WORDS) for _ in range(2,))}</a>\n')
    parts.append("</footer>\n</div>\n")
    return "".join(parts)


def generate(out_path, rng, target_bytes):
    parts = ['<!DOCTYPE html>\n<html lang="en">\n<head><meta charset="utf-8"><title>AgentMark HTML Corpus</title></head>\n<body>\n']
    total = len(parts[0])
    page_num = 0
    while total < target_bytes:
        page = _gen_page(rng, page_num)
        parts.append(page)
        total += len(page)
        page_num += 1
    parts.append("</body>\n</html>\n")
    content = "".join(parts)
    out_path.write_text(content, encoding="utf-8")
    return page_num, len(content)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="test", choices=("test", "ref"))
    args = ap.parse_args()

    rng = __import__("random").Random(SEED)
    base = Path(__file__).resolve().parent.parent / "html"
    out_dir = base / args.size
    out_dir.mkdir(parents=True, exist_ok=True)

    target = 5 * 1024 * 1024 if args.size == "test" else 200 * 1024 * 1024
    out_path = out_dir / "pages.html"
    n_pages, n_bytes = generate(out_path, rng, target)
    print(f"Wrote {out_path} ({n_bytes / (1024*1024):.1f} MB, {n_pages} pages)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
