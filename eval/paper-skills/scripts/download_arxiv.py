"""Download arXiv PDFs + LaTeX sources into corpus/<id>/ (one directory per paper).

Only .tex / .bbl / .bib members are extracted from the source archive, with safe relative names.
Usage: python -I download_arxiv.py <corpus_dir> <id> [<id> ...]
"""
import gzip
import io
import re
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

UA = {"User-Agent": "skill-eval/0.1 (research evaluation script)"}
KEEP = (".tex", ".bbl", ".bib")


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def safe_name(name: str) -> str | None:
    name = name.replace("\\", "/")
    if name.startswith("/") or ".." in name.split("/"):
        return None
    if not name.lower().endswith(KEEP):
        return None
    return re.sub(r"[^\w./+-]", "_", name)


def extract(src: bytes, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    try:
        tf = tarfile.open(fileobj=io.BytesIO(src), mode="r:*")
    except tarfile.TarError:
        tf = None
    if tf is not None:
        for m in tf.getmembers():
            if not m.isfile() or m.size > 30_000_000:
                continue
            name = safe_name(m.name)
            if not name:
                continue
            data = tf.extractfile(m).read()
            p = out / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            n += 1
        return n
    # single gzipped .tex file
    try:
        data = gzip.decompress(src)
    except OSError:
        data = src
    (out / "main.tex").write_bytes(data)
    return 1


def main() -> None:
    corpus = Path(sys.argv[1])
    for aid in sys.argv[2:]:
        d = corpus / aid
        d.mkdir(parents=True, exist_ok=True)
        try:
            if not (d / "paper.pdf").exists():
                (d / "paper.pdf").write_bytes(get(f"https://arxiv.org/pdf/{aid}"))
                time.sleep(3)
            if not (d / "src").exists():
                src = get(f"https://arxiv.org/e-print/{aid}")
                n = extract(src, d / "src")
                time.sleep(3)
            else:
                n = -1
            bbls = list((d / "src").rglob("*.bbl"))
            print(f"{aid}: pdf {(d / 'paper.pdf').stat().st_size // 1024} KB | src files {n} | bbl {len(bbls)}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"{aid}: FAILED {exc}", flush=True)


if __name__ == "__main__":
    main()
