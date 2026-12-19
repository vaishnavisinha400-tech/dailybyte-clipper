"""Campaign Dashboard - PDF/DOCX parser and kill-switch for @thedailybyte__ pipeline."""
from __future__ import annotations

import json
import sys
from pathlib import Path

try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False

try:
    from pypdf import PdfReader
    HAS_PYPdf = True
except ImportError:
    HAS_PYPdf = False

try:
    import docx
    HAS_DOCX = True
except ImportError:
    HAS_DOCX = False


def _extract_text_pdf(path: Path) -> str:
    """Extract text from a PDF file."""
    if not HAS_PYPdf:
        raise RuntimeError("PyPDF2 not available; install with: pip install pypdf")
    reader = PdfReader(str(path))
    texts = []
    for page in reader.pages:
        texts.append(page.extract_text() or "")
    return "\n".join(texts)


def _extract_text_docx(path: Path) -> str:
    """Extract text from a DOCX file."""
    if not HAS_DOCX:
        raise RuntimeError("python-docx not available; install with: pip install python-docx")
    doc = docx.Document(str(path))
    return "\n".join(p.text for p in doc.paragraphs)


def _extract_text_any(path: Path) -> str:
    """Extract text from PDF or DOCX based on extension."""
    if path.suffix.lower() == ".pdf":
        return _extract_text_pdf(path)
    elif path.suffix.lower() in (".docx", ".doc"):
        return _extract_text_docx(path)
    else:
        raise ValueError(f"Unsupported file type: {path.suffix}")


def _parse_campaign_text(text: str) -> dict:
    """Parse campaign metadata from extracted document text."""
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    result = {}

    for line in lines:
        lower = line.lower()
        if lower.startswith("campaign name:") or lower.startswith("name:"):
            result["name"] = line.split(":", 1)[1].strip()
        elif lower.startswith("campaign id:") or lower.startswith("id:"):
            result["id"] = line.split(":", 1)[1].strip()
        elif lower.startswith("rpm:"):
            try:
                result["rpm_usd"] = float(line.split(":", 1)[1].strip())
            except ValueError:
                pass
        elif lower.startswith("rules:"):
            result["rules"] = line.split(":", 1)[1].strip()
        elif lower.startswith("source urls:") or lower.startswith("source_urls:") or lower.startswith("sources:"):
            urls_part = line.split(":", 1)[1].strip()
            result["source_urls"] = [u.strip() for u in urls_part.split(",") if u.strip()]
        elif lower.startswith("hashtags:") or lower.startswith("required_hashtags:"):
            h_part = line.split(":", 1)[1].strip()
            result["required_hashtags"] = [h.strip() for h in h_part.split(",") if h.strip()]
        elif lower.startswith("status:"):
            status_val = line.split(":", 1)[1].strip().lower()
            if status_val in ("active", "paused", "removed"):
                result["status"] = status_val

    # Set defaults
    result.setdefault("status", "active")
    result.setdefault("rpm_usd", 0.50)
    result.setdefault("required_hashtags", [])
    result.setdefault("watermark_url", None)
    result.setdefault("platforms", ["Instagram Reels"])

    return result


def parse_campaign_file(path: Path, output_path: Path | None = None) -> dict:
    """Parse a campaign PDF/DOCX and return metadata dict."""
    text = _extract_text_any(path)
    data = _parse_campaign_text(text)

    if output_path is None:
        output_path = path.parent / "campaign-config.json"

    output_path.parent.mkdir(parents=True, exist_ok=True)

    if output_path.suffix.lower() == ".yaml" and HAS_YAML:
        with open(output_path, "w", encoding="utf-8") as f:
            yaml.dump(data, f, default_flow_style=False, sort_keys=False)
    else:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=False)

    print(f"Campaign config written to: {output_path}")
    return data


def main() -> int:
    """CLI entry point for the campaign dashboard parser."""
    # Check for --check flag first
    if "--check" in sys.argv:
        print(f"PyPDF2 available: {HAS_PYPdf}")
        print(f"python-docx available: {HAS_DOCX}")
        print(f"PyYAML available: {HAS_YAML}")
        return 0

    if len(sys.argv) < 2:
        print("Usage: python -m campaign_dashboard <path/to/campaign.pdf|docx> [--format json|yaml] [--output path]")
        print()
        print("  Parses campaign PDF/DOCX and extracts metadata into campaign-config.json(y)")
        print()
        print("Options:")
        print("  --format json|yaml  Output format (default: json)")
        print("  --output <path>     Output file path")
        print("  --check             Validate the module setup")
        return 1

    file_path = Path(sys.argv[1])
    output_format = "json"
    output_path = None

    args = sys.argv[2:]
    i = 0
    while i < len(args):
        if args[i] == "--format" and i + 1 < len(args):
            output_format = args[i + 1].lower()
            i += 2
        elif args[i] == "--output" and i + 1 < len(args):
            output_path = Path(args[i + 1])
            i += 2
        else:
            i += 1

    if not file_path.exists():
        print(f"Error: File not found: {file_path}")
        return 1

    try:
        data = parse_campaign_file(file_path, output_path if output_format == "json" else None)

        # If yaml format requested but output was json, rewrite
        if output_format == "yaml":
            yaml_output = file_path.parent / f"{file_path.stem}.yaml"
            with open(yaml_output, "w", encoding="utf-8") as f:
                yaml.dump(data, f, default_flow_style=False, sort_keys=False)
            print(f"Campaign config written to: {yaml_output}")

        # Print summary
        print(f"\nExtracted campaign metadata:")
        print(f"  Name: {data.get('name', 'N/A')}")
        print(f"  ID: {data.get('id', 'N/A')}")
        print(f"  RPM: {data.get('rpm_usd', 0.50):.2f}")
        print(f"  Status: {data.get('status', 'active')}")
        print(f"  Required Hashtags: {', '.join(data.get('required_hashtags', [])) or 'None'}")
        print(f"  Source URLs: {', '.join(data.get('source_urls', [])) or 'None'}")
        return 0

    except Exception as e:
        print(f"Error parsing campaign file: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())