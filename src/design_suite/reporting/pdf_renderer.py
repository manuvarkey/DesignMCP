from pathlib import Path


class PDFReportRenderer:
    def render(self, html: str, output_path: str | Path) -> None:
        raise NotImplementedError("PDF export is deferred")
