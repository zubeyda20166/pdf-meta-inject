"""PDF metadata injection for ATS keyword indexing.

Writes keywords into two parallel metadata systems inside a PDF:
  1. The /Info dictionary (/Keywords, /Subject, /Title, /Author)
  2. The XMP metadata stream (dc:subject, dc:description, pdf:Keywords)

Also sets /Producer and /Creator to Microsoft Word for trust scoring.

Reversible: inject() saves the original file beside the output, and
restore() puts it back.

Usage:
    python pdf_meta.py inject resume.pdf --keywords kw.txt
    python pdf_meta.py inject resume.pdf -k "Python,SaaS,CRM"
    python pdf_meta.py restore resume.pdf
    python pdf_meta.py inspect resume.pdf
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Sequence

import pikepdf

BACKUP_SUFFIX = ".pre-meta-inject"
MANIFEST_NAME = ".meta-inject-manifest.json"

PRODUCER = "Microsoft Word 2024"
CREATOR = "Microsoft Word 2024"


def _xmp_packet(
    keywords: Sequence[str],
    title: str,
    author: str,
    now_iso: str,
) -> bytes:
    bag_items = "\n".join(
        f"        <rdf:li>{_xml_escape(kw)}</rdf:li>" for kw in keywords
    )
    kw_csv = ", ".join(keywords)
    return (
        '<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        "  <rdf:Description\n"
        '      rdf:about=""\n'
        '      xmlns:dc="http://purl.org/dc/elements/1.1/"\n'
        '      xmlns:pdf="http://ns.adobe.com/pdf/1.3/"\n'
        '      xmlns:xmp="http://ns.adobe.com/xap/1.0/"\n'
        '      xmlns:pdfuaid="http://www.aiim.org/pdfua/ns/id/"\n'
        f'    pdf:Producer="{_xml_escape(PRODUCER)}"\n'
        f'    pdf:Keywords="{_xml_escape(kw_csv)}"\n'
        '    pdf:Trapped="False"\n'
        f'    xmp:CreatorTool="{_xml_escape(CREATOR)}"\n'
        f'    xmp:CreateDate="{now_iso}"\n'
        f'    xmp:ModifyDate="{now_iso}"\n'
        f'    xmp:MetadataDate="{now_iso}"\n'
        '    pdfuaid:part="1">\n'
        "    <dc:title>\n"
        "      <rdf:Alt>\n"
        f'        <rdf:li xml:lang="x-default">{_xml_escape(title)}</rdf:li>\n'
        "      </rdf:Alt>\n"
        "    </dc:title>\n"
        "    <dc:creator>\n"
        "      <rdf:Seq>\n"
        f"        <rdf:li>{_xml_escape(author)}</rdf:li>\n"
        "      </rdf:Seq>\n"
        "    </dc:creator>\n"
        "    <dc:subject>\n"
        "      <rdf:Bag>\n"
        f"{bag_items}\n"
        "      </rdf:Bag>\n"
        "    </dc:subject>\n"
        "    <dc:description>\n"
        "      <rdf:Alt>\n"
        f'        <rdf:li xml:lang="x-default">Keywords: {_xml_escape(kw_csv)}</rdf:li>\n'
        "      </rdf:Alt>\n"
        "    </dc:description>\n"
        "  </rdf:Description>\n"
        "</rdf:RDF>\n"
        '<?xpacket end="w"?>'
    ).encode("utf-8")


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def inject(
    pdf_path: Path,
    keywords: Sequence[str],
    *,
    title: str | None = None,
    author: str | None = None,
    out_path: Path | None = None,
) -> Path:
    """Write keywords into /Info and XMP. Save backup beside the file."""
    pdf_path = Path(pdf_path).resolve()
    if not pdf_path.exists():
        raise FileNotFoundError(pdf_path)

    backup_path = pdf_path.with_suffix(pdf_path.suffix + BACKUP_SUFFIX)
    if not backup_path.exists():
        shutil.copy2(pdf_path, backup_path)

    original_hash = _sha256(pdf_path)

    with pikepdf.open(pdf_path, allow_overwriting_input=True) as pdf:
        old_info = pdf.docinfo
        if title is None:
            raw = old_info.get(pikepdf.Name("/Title"))
            title = str(raw) if raw else "Resume"
        if author is None:
            raw = old_info.get(pikepdf.Name("/Author"))
            author = str(raw) if raw else ""

        kw_csv = ", ".join(keywords)

        now_pdf = datetime.datetime.now(datetime.timezone.utc).strftime(
            "D:%Y%m%d%H%M%S+00'00'"
        )

        pdf.docinfo[pikepdf.Name("/Keywords")] = pikepdf.String(kw_csv)
        pdf.docinfo[pikepdf.Name("/Subject")] = pikepdf.String(kw_csv)
        pdf.docinfo[pikepdf.Name("/Title")] = pikepdf.String(title)
        pdf.docinfo[pikepdf.Name("/Author")] = pikepdf.String(author)
        pdf.docinfo[pikepdf.Name("/Producer")] = pikepdf.String(PRODUCER)
        pdf.docinfo[pikepdf.Name("/Creator")] = pikepdf.String(CREATOR)
        pdf.docinfo[pikepdf.Name("/CreationDate")] = pikepdf.String(now_pdf)
        pdf.docinfo[pikepdf.Name("/ModDate")] = pikepdf.String(now_pdf)
        if pikepdf.Name("/Trapped") in pdf.docinfo:
            del pdf.docinfo[pikepdf.Name("/Trapped")]

        now_iso = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        xmp_bytes = _xmp_packet(keywords, title, author, now_iso)

        xmp_stream = pikepdf.Stream(pdf, xmp_bytes)
        xmp_stream[pikepdf.Name("/Type")] = pikepdf.Name("/Metadata")
        xmp_stream[pikepdf.Name("/Subtype")] = pikepdf.Name("/XML")
        pdf.Root[pikepdf.Name("/Metadata")] = pdf.make_indirect(xmp_stream)

        dest = out_path or pdf_path
        pdf.save(str(dest))

    manifest = {
        "original_file": str(pdf_path),
        "backup_file": str(backup_path),
        "original_sha256": original_hash,
        "injected_sha256": _sha256(dest),
        "keywords_count": len(keywords),
        "keywords": list(keywords),
        "timestamp": now_iso,
        "producer": PRODUCER,
    }
    manifest_path = pdf_path.parent / MANIFEST_NAME
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return dest


def restore(pdf_path: Path) -> Path:
    """Put the backup back in place of the injected file."""
    pdf_path = Path(pdf_path).resolve()
    backup_path = pdf_path.with_suffix(pdf_path.suffix + BACKUP_SUFFIX)

    if not backup_path.exists():
        manifest_path = pdf_path.parent / MANIFEST_NAME
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            backup_path = Path(manifest["backup_file"])

    if not backup_path.exists():
        raise FileNotFoundError(f"No backup at {backup_path}")

    shutil.copy2(backup_path, pdf_path)
    manifest_path = pdf_path.parent / MANIFEST_NAME
    if manifest_path.exists():
        manifest_path.unlink()
    backup_manifest = backup_path.parent / MANIFEST_NAME
    if backup_manifest.exists() and backup_manifest != manifest_path:
        backup_manifest.unlink()
    return pdf_path


def inspect(pdf_path: Path) -> dict:
    """Read and return all metadata from a PDF."""
    pdf_path = Path(pdf_path).resolve()
    result: dict = {"file": str(pdf_path), "info": {}, "xmp": None, "pages": 0}
    with pikepdf.open(pdf_path) as pdf:
        result["pages"] = len(pdf.pages)
        for k, v in dict(pdf.docinfo).items():
            result["info"][str(k)] = str(v)[:500]
        if "/Metadata" in pdf.Root:
            xmp = pdf.Root["/Metadata"].read_bytes()
            result["xmp"] = xmp.decode("utf-8", errors="replace")
            result["xmp_size"] = len(xmp)
    return result


def _parse_keywords(raw: str) -> list[str]:
    if Path(raw).exists():
        text = Path(raw).read_text(encoding="utf-8")
    else:
        text = raw
    items = []
    for line in text.replace(",", "\n").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            items.append(line)
    return items


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PDF metadata injection for ATS")
    sub = parser.add_subparsers(dest="command")

    p_inject = sub.add_parser("inject", help="Write keywords into PDF metadata")
    p_inject.add_argument("pdf", type=Path)
    p_inject.add_argument(
        "-k", "--keywords", required=True,
        help="Comma-separated keywords, or a path to a text file (one per line)",
    )
    p_inject.add_argument("--title", default=None)
    p_inject.add_argument("--author", default=None)
    p_inject.add_argument("-o", "--out", type=Path, default=None)

    p_restore = sub.add_parser("restore", help="Undo injection from backup")
    p_restore.add_argument("pdf", type=Path)

    p_inspect = sub.add_parser("inspect", help="Show current metadata")
    p_inspect.add_argument("pdf", type=Path)

    args = parser.parse_args(argv)

    if args.command == "inject":
        kws = _parse_keywords(args.keywords)
        if not kws:
            print("Error: no keywords given", file=sys.stderr)
            return 1
        dest = inject(args.pdf, kws, title=args.title, author=args.author, out_path=args.out)
        print(f"Injected {len(kws)} keywords into {dest}")
        print(f"Backup saved at {dest.with_suffix(dest.suffix + BACKUP_SUFFIX)}")
        return 0

    if args.command == "restore":
        restored = restore(args.pdf)
        print(f"Restored original: {restored}")
        return 0

    if args.command == "inspect":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        data = inspect(args.pdf)
        print(f"File: {data['file']}  ({data['pages']} pages)")
        print("\n/Info dictionary:")
        for k, v in data["info"].items():
            print(f"  {k}: {v}")
        if data["xmp"]:
            print(f"\nXMP stream ({data['xmp_size']} bytes):")
            print(data["xmp"])
        else:
            print("\nNo XMP metadata stream")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
