#!/usr/bin/env python3
"""Generate deterministic PDF with uncompressed text streams.

--size test  → 50 pages, ~150KB  (CI)
--size ref   → 5000 pages across 100 documents, ~50MB  (production)
"""
import argparse
import sys
from pathlib import Path

SEED = 42
WORDS = "implementation configuration deployment optimization monitoring debugging profiling scaling caching indexing authentication authorization validation serialization deserialization compression encryption".split()


def _build_pdf(rng, num_pages):
    objects = []
    obj_num = 1
    catalog_num = obj_num
    objects.append((obj_num, "<< /Type /Catalog /Pages 2 0 R >>"))
    obj_num += 1
    pages_num = obj_num
    obj_num += 1
    page_refs = []

    for _ in range(num_pages):
        lines = ["BT", "/F1 12 Tf"]
        y = 750
        num_paragraphs = rng.randint(8, 35)
        for _ in range(num_paragraphs):
            text = " ".join(rng.choice(WORDS) for _ in range(rng.randint(8, 25)))
            text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            lines.append(f"100 {y} Td")
            lines.append(f"({text}) Tj")
            y -= 18
            if y < 50:
                break
        tj_parts = []
        for _ in range(rng.randint(2, 8)):
            w = rng.choice(WORDS)
            tj_parts.append(f"({w})")
            tj_parts.append(str(rng.randint(-200, -50)))
        lines.append(f"[{' '.join(tj_parts)}] TJ")
        lines.append("ET")
        stream_content = "\n".join(lines)

        content_num = obj_num
        objects.append((obj_num, f"<< /Length {len(stream_content)} >>\nstream\n{stream_content}\nendstream"))
        obj_num += 1
        objects.append((obj_num, f"<< /Type /Page /Parent {pages_num} 0 R /Contents {content_num} 0 R /MediaBox [0 0 612 792] >>"))
        page_refs.append(f"{obj_num} 0 R")
        obj_num += 1

    objects.insert(1, (pages_num, f"<< /Type /Pages /Kids [{' '.join(page_refs)}] /Count {num_pages} >>"))
    objects.append((obj_num, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"))
    obj_num += 1

    pdf_parts = ["%PDF-1.4\n"]
    offsets = {}
    for num, body in objects:
        offsets[num] = sum(len(p) for p in pdf_parts)
        pdf_parts.append(f"{num} 0 obj\n{body}\nendobj\n")
    xref_offset = sum(len(p) for p in pdf_parts)
    pdf_parts.append(f"xref\n0 {obj_num}\n0000000000 65535 f \n")
    for n in range(1, obj_num):
        pdf_parts.append(f"{offsets.get(n, 0):010d} 00000 n \n")
    pdf_parts.append(f"trailer\n<< /Size {obj_num} /Root {catalog_num} 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n")
    return "".join(pdf_parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="test", choices=("test", "ref"))
    args = ap.parse_args()

    rng = __import__("random").Random(SEED)
    base = Path(__file__).resolve().parent.parent / "pdf"
    out_dir = base / args.size
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.size == "test":
        content = _build_pdf(rng, 50)
        out_path = out_dir / "document.pdf"
        out_path.write_bytes(content.encode("latin-1"))
        print(f"Wrote {out_path} ({out_path.stat().st_size} bytes, 50 pages)", file=sys.stderr)
    else:
        total_bytes = 0
        total_pages = 0
        for i in range(100):
            pages = rng.randint(20, 100)
            content = _build_pdf(rng, pages)
            out_path = out_dir / f"doc_{i:03d}.pdf"
            out_path.write_bytes(content.encode("latin-1"))
            total_bytes += len(content)
            total_pages += pages
        print(f"Wrote 100 documents to {out_dir} ({total_bytes / (1024*1024):.1f} MB, {total_pages} pages)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
