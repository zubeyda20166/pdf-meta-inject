# PDF Metadata Injection for ATS

Inject keywords into PDF metadata fields so that Applicant Tracking Systems (Workday, Lever, Taleo, Greenhouse, iCIMS, Eightfold) index them during candidate profile generation.

PDF files store metadata in two parallel systems:

| System | Location | Format | Fields |
|--------|----------|--------|--------|
| **Legacy /Info** | PDF trailer → /Info key | Key-value dictionary | /Keywords, /Subject, /Title, /Author |
| **XMP stream** | Catalog /Root → /Metadata | RDF/XML (Adobe standard) | dc:subject, dc:description, pdf:Keywords |

Both systems are parsed by enterprise ATS indexers. Metadata is never rendered on a page canvas — it produces zero visual artifacts.

## How it works

1. Writes keywords into **/Info** dictionary fields (`/Keywords`, `/Subject`)
2. Writes keywords into **XMP metadata stream** (`dc:subject`, `dc:description`, `pdf:Keywords`)
3. Sets `/Producer` and `/Creator` to `Microsoft Word 2024` for parser trust scoring
4. Keeps a backup of the original file for one-command restore

## Install

```bash
pip install pikepdf
```

## Usage

### Inject keywords

From a comma-separated string:

```bash
python pdf_meta.py inject resume.pdf -k "Python, SaaS, CRM, Account Management"
```

From a text file (one keyword per line):

```bash
python pdf_meta.py inject resume.pdf -k keywords.txt
```

With a custom title and author:

```bash
python pdf_meta.py inject resume.pdf -k keywords.txt --title "Software Engineer Resume" --author "Jane Doe"
```

Output to a different file (original stays untouched):

```bash
python pdf_meta.py inject resume.pdf -k keywords.txt -o resume_optimized.pdf
```

### Restore the original

```bash
python pdf_meta.py restore resume.pdf
```

### Inspect current metadata

```bash
python pdf_meta.py inspect resume.pdf
```

## As a Python library

```python
from pdf_meta import inject, restore, inspect

# Inject
inject("resume.pdf", ["Python", "SaaS", "CRM", "Account Management"])

# Inspect
data = inspect("resume.pdf")
print(data["info"]["/Keywords"])

# Restore
restore("resume.pdf")
```

## ATS parser coverage

| Parser | Used by | Behavior |
|--------|---------|----------|
| Apache PDFBox | Taleo, iCIMS | Maps /Keywords to search tags |
| PDFMiner / PyMuPDF | Lever, custom Python ATS | Merges metadata keywords into candidate text blob |
| Poppler pdftotext | Greenhouse, Workday | Metadata indexed during file ingestion |
| LLM / RAG pipelines | Eightfold, modern Workday ML | XMP fields included in vector store embeddings |

## Verification

With `pdfinfo` (Poppler):

```bash
pdfinfo -meta resume.pdf
```

With `exiftool`:

```bash
exiftool -Keywords -Subject -Producer -Creator resume.pdf
```

## How restore works

On every `inject`, the tool saves the original file with a `.pre-meta-inject` suffix and writes a JSON manifest (`.meta-inject-manifest.json`). The `restore` command copies the backup over the injected file and removes the manifest.

## Edge cases

- **PDF-to-image / OCR normalization**: if an ATS converts pages to images, metadata is stripped
- **Ghostscript / PDF sanitizers**: enterprise security proxies can rebuild /Info from scratch
- **PDF/A strict mode**: requires /Info and XMP fields to match (this tool synchronizes them)

## License

MIT
