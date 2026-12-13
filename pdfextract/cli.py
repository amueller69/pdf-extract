"""Command-line entrypoint for pdf-extract."""

from __future__ import annotations

import argparse
from time import monotonic
from pathlib import Path

from .config import ExtractConfig, OutputMode, RewritePolicy, WorkflowMode, set_surya_env_defaults
from .models import RunRequest
from .progress import activity, log_progress, processor_notices


def default_markdown_path(input_pdf: Path) -> Path:
    return input_pdf.with_name(f"{input_pdf.stem}_extracted.md")


def default_ocr_pdf_path(input_pdf: Path) -> Path:
    return input_pdf.with_name(f"{input_pdf.stem}_ocr.pdf")


def default_json_path(input_pdf: Path) -> Path:
    return input_pdf.with_name(f"{input_pdf.stem}_extracted.json")


def default_crops_dir(input_pdf: Path) -> Path:
    return input_pdf.with_name(f"{input_pdf.stem}_crops")


def build_parser() -> argparse.ArgumentParser:
    sample = Path("paper.pdf")
    parser = argparse.ArgumentParser(
        prog="pdf-extract",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            "Extract one PDF to Markdown. Docling reads the layout and text, and Surya\n"
            "recognizes selected math regions. Both workflows require a CUDA/ROCm GPU.\n"
            f"By default, {sample} produces {default_markdown_path(sample)} beside the input.\n"
            "Results are written to files. Relative output paths use the working directory."
        ),
        epilog=(
            "Examples:\n"
            '  pdf-extract "My paper.pdf"\n'
            "  pdf-extract paper.pdf --pages 2-5 --markdown-out excerpt.md\n"
            "  pdf-extract paper.pdf --ocr-pdf --no-markdown --pdf-out searchable.pdf\n"
            "  pdf-extract paper.pdf --force-surya --pages 1,3-5\n"
            "  pdf-extract paper.pdf --debug --save-crops"
        ),
    )
    parser.add_argument("input_pdf", metavar="PDF", type=Path, help="Path to an existing .pdf file.")

    outputs = parser.add_argument_group("output files")
    outputs.add_argument(
        "--ocr-pdf", action="store_true",
        help=f"Also write a searchable PDF (for {sample}: {default_ocr_pdf_path(sample)} beside the input).",
    )
    outputs.add_argument(
        "--no-markdown", action="store_true",
        help="Skip Markdown. Requires --ocr-pdf and cannot be combined with --markdown-out.",
    )
    outputs.add_argument("--markdown-out", type=Path, metavar="FILE", help="Write Markdown to this path.")
    outputs.add_argument(
        "--pdf-out", type=Path, metavar="FILE",
        help="Write a searchable PDF to this path, even without --ocr-pdf. Use a different path from the input.",
    )
    outputs.add_argument(
        "--rewrite-policy", choices=[item.value for item in RewritePolicy],
        default=RewritePolicy.AUTO.value,
        help=(
            "For PDF output only (default: %(default)s). auto chooses per page based on existing images and text; "
            "rasterize renders the page as an image and adds OCR text; replace-hidden replaces "
            "invisible text; preserve keeps the existing text layer."
        ),
    )

    workflow = parser.add_argument_group("workflow and pages")
    workflow.add_argument(
        "--pages", metavar="SELECTION",
        help=(
            "Default: all pages. Docling accepts one page (3) or one inclusive range (2-5), "
            "numbered from 1. With --force-surya, lists also work (1,3-5). "
            "PDF output retains the full document and processes only the selected pages for rewriting."
        ),
    )
    workflow.add_argument(
        "--no-surya-math", dest="run_surya_math", action="store_false",
        help="Docling workflow only: skip Surya OCR on math regions. Regular Docling OCR stays enabled.",
    )
    workflow.add_argument(
        "--force-surya", action="store_true",
        help="Use Surya OCR on entire selected pages instead of the default Docling workflow.",
    )

    diagnostics = parser.add_argument_group("diagnostics")
    diagnostics.add_argument(
        "--json-out", type=Path, metavar="FILE",
        help="Also write a JSON report (Docling structure and math routing, or full-page Surya predictions).",
    )
    diagnostics.add_argument(
        "--debug", action="store_true",
        help=(
            f"Enable diagnostic output and write JSON (for {sample}: {default_json_path(sample)} "
            "beside the input, unless --json-out is given). Includes extra layout records with Docling."
        ),
    )
    diagnostics.add_argument(
        "--save-crops", action="store_true",
        help=f"Docling only: save selected math regions as PNGs (for {sample}: {default_crops_dir(sample)}/).",
    )
    diagnostics.add_argument(
        "--crops-dir", type=Path, metavar="DIR",
        help="Use this directory for --save-crops. The default is beside the input PDF.",
    )
    return parser


def request_from_args(args: argparse.Namespace) -> RunRequest:
    input_pdf = args.input_pdf.expanduser().resolve()
    output_mode = output_mode_from_args(args)
    markdown_out = args.markdown_out
    pdf_out = args.pdf_out
    json_out = args.json_out

    if output_mode in {OutputMode.MARKDOWN, OutputMode.BOTH} and markdown_out is None:
        markdown_out = default_markdown_path(input_pdf)
    if output_mode in {OutputMode.OCR_PDF, OutputMode.BOTH} and pdf_out is None:
        pdf_out = default_ocr_pdf_path(input_pdf)

    workflow = WorkflowMode.SURYA_FULL if args.force_surya else WorkflowMode.DOCLING_HYBRID
    return RunRequest(
        input_pdf=input_pdf,
        output_mode=output_mode,
        workflow=workflow,
        markdown_out=markdown_out,
        pdf_out=pdf_out,
        json_out=json_out or (default_json_path(input_pdf) if args.debug else None),
        crops_dir=args.crops_dir or (default_crops_dir(input_pdf) if args.save_crops else None),
        rewrite_policy=RewritePolicy(args.rewrite_policy),
        pages=args.pages,
        debug=args.debug,
        save_crops=args.save_crops,
        run_surya_math=args.run_surya_math,
    )


def validate_request(request: RunRequest) -> None:
    if not request.input_pdf.exists():
        raise FileNotFoundError(f"Input PDF does not exist: {request.input_pdf}")
    if not request.input_pdf.is_file():
        raise ValueError(f"Input path is not a file: {request.input_pdf}")
    if request.input_pdf.suffix.lower() != ".pdf":
        raise ValueError(f"Input file does not look like a PDF: {request.input_pdf}")
    if request.pdf_out and request.pdf_out.resolve() == request.input_pdf:
        raise ValueError("OCR PDF output must not overwrite the input PDF")
    if request.output_mode is OutputMode.OCR_PDF and request.markdown_out is not None:
        raise ValueError("--markdown-out cannot be used with --no-markdown")


def output_mode_from_args(args: argparse.Namespace) -> OutputMode:
    """Derive the internal output mode from user-facing flags."""

    if args.no_markdown and not args.ocr_pdf:
        raise ValueError("--no-markdown requires --ocr-pdf")
    if args.no_markdown:
        return OutputMode.OCR_PDF
    if args.ocr_pdf:
        return OutputMode.BOTH
    return OutputMode.MARKDOWN


def run(request: RunRequest) -> int:
    validate_request(request)
    started = monotonic()
    log_progress("input", str(request.input_pdf))
    full_page = request.workflow is WorkflowMode.SURYA_FULL
    workflow = "Surya full-page OCR" if full_page else "Docling with math OCR"
    outputs = {
        OutputMode.MARKDOWN: "Markdown",
        OutputMode.OCR_PDF: "searchable PDF",
        OutputMode.BOTH: "Markdown and searchable PDF",
    }
    log_progress("mode", f"{workflow} · pages {request.pages or 'all'} · {outputs[request.output_mode]}")
    config = ExtractConfig()
    set_surya_env_defaults(config)
    with activity("Initialize extraction runtime"):
        if full_page:
            from .surya_pipeline import SuryaFullPagePipeline

            pipeline = SuryaFullPagePipeline(config)
        else:
            from .docling_pipeline import DoclingHybridPipeline

            pipeline = DoclingHybridPipeline(config)
    with processor_notices(request.debug):
        pipeline.run(request)
    log_progress("done", f"Finished in {monotonic() - started:.1f}s")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        request = request_from_args(args)
        return run(request)
    except ValueError as exc:
        parser.error(str(exc))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
