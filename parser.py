import re


def parse_emails(path: str) -> list[str]:
    """Baca email.txt dan kembalikan daftar email unik."""
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()

    # Ekstrak semua email valid
    emails = re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)

    # Normalisasi dan hapus duplikat sambil mempertahankan urutan
    seen = set()
    unique = []
    for email in emails:
        email = email.lower().strip()
        if email and email not in seen:
            seen.add(email)
            unique.append(email)
    return unique
