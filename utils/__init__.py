from utils.pdf_loader import extract_pages_from_pdf


def extract_text_from_pdf(pdf_file):
    return "\n".join(p["text"] for p in extract_pages_from_pdf(pdf_file))
