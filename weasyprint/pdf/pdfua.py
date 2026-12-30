"""PDF/UA generation."""

from functools import partial

from ..logger import LOGGER


def pdfua(pdf, document, page_streams, attachments, compress, version):
    """Set metadata for PDF/UA documents."""
    # Common PDF metadata stream
    conformance = f'PDF/UA-{version}' if version >= 2 else None
    document.metadata.include_in_pdf(
        pdf, 'ua', version, conformance=conformance, compress=compress)
    if 'Lang' not in pdf.catalog:
        LOGGER.error('Missing required "lang" attribute at the root of the document')


VARIANTS = {
    'pdf/ua-1': (partial(pdfua, version=1), {'pdf_version': '1.7', 'pdf_tags': True}),
    'pdf/ua-2': (partial(pdfua, version=2), {'pdf_version': '2.0', 'pdf_tags': True}),
}
