"""Verify an optional Pages-only PDF bundle against the live publication list."""
import argparse
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED

from .acquire_http import atomic_write
from .public_pdfs import MAX_FETCH_BYTES, MAX_PDF_BYTES, publication_candidates


def restore(root, archive, checksum):
    root, archive = Path(root), Path(archive)
    if archive.stat().st_size > MAX_FETCH_BYTES:
        raise ValueError("Originals archive exceeds size limit")
    with archive.open("rb") as stream:
        from hashlib import file_digest
        if file_digest(stream, "sha256").hexdigest() != checksum:
            raise ValueError("Originals archive checksum mismatch")
        candidates, conflicts = publication_candidates(root)
        if conflicts:
            raise ValueError("Conflicting attachment checksums")
        required = {item[2] for item in candidates}
        restored = 0
        with ZipFile(stream) as bundle:
            if len(set(bundle.namelist())) != len(bundle.infolist()):
                raise ValueError("Duplicate bundle members")
            # Read only current, eligible SHA-256 names. Never extract archive paths.
            for digest in sorted(required):
                name = digest + ".pdf"
                if name not in bundle.namelist():
                    continue
                info = bundle.getinfo(name)
                if info.compress_type != ZIP_STORED or not 0 < info.file_size <= MAX_PDF_BYTES:
                    raise ValueError("Invalid original storage or size")
                data = bundle.read(info)
                if not data.startswith(b"%PDF-") or sha256(data).hexdigest() != digest:
                    raise ValueError("Original PDF checksum mismatch")
                atomic_write(root / ".cache/pages-originals" / name, data)
                restored += 1
    return restored


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("bundle", type=Path)
    cli.add_argument("checksum")
    args = cli.parse_args()
    print("Verified unique PDFs:", restore(Path.cwd(), args.bundle, args.checksum))


if __name__ == "__main__":
    main()
