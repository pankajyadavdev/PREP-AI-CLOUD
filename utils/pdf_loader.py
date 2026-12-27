from pypdf import PdfReader


class MaterialError(ValueError):
    pass


def extract_pages_from_pdf(pdf_file):
    try:
        pdf_file.seek(0)
        reader = PdfReader(pdf_file)
        if reader.is_encrypted and not reader.decrypt(""):
            raise MaterialError("Please upload an unlocked PDF.")
        if len(reader.pages) > 300:
            raise MaterialError("Please split the PDF into files of up to 300 pages.")
        pages = []
        total = 0
        for number, page in enumerate(reader.pages, 1):
            text = (page.extract_text() or "").strip()
            total += len(text)
            if total > 400000:
                raise MaterialError("Please split the PDF into smaller sections (400,000 characters each).")
            if text:
                pages.append({"page": number, "text": text})
        return pages
    except MaterialError:
        raise
    except Exception:
        raise MaterialError("This PDF could not be read. Check the file or export a fresh copy.") from None
