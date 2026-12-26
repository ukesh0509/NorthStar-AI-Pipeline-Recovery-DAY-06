"""Reproduce shared inputs safely in a temporary directory; never overwrite raw data."""
from pathlib import Path
import tempfile, shutil, subprocess, sys, hashlib
from .ingestion import ROOT

def verify_reproducibility(root=ROOT):
    root = Path(root)
    with tempfile.TemporaryDirectory(prefix="day06_generation_") as tmp:
        tmp = Path(tmp)
        shutil.copy2(root / "generate_datasets.py", tmp / "generate_datasets.py")
        subprocess.run([sys.executable, str(tmp / "generate_datasets.py")], check=True, capture_output=True, text=True)
        generated = tmp / "Day06_Shared_Data_Pack"
        files = sorted(p for p in (generated / "data").rglob("*") if p.is_file())
        for p in files:
            rel = p.relative_to(generated)
            expected, actual = (root / rel).read_bytes(), p.read_bytes()
            # Windows text-mode JSON generation may use CRLF; preserve and verify original pack bytes separately.
            if p.suffix == ".json":
                expected, actual = expected.replace(b"\r\n", b"\n"), actual.replace(b"\r\n", b"\n")
            if hashlib.sha256(actual).digest() != hashlib.sha256(expected).digest():
                raise ValueError(f"Generated input differs: {rel}")
        return len(files)

if __name__ == "__main__":
    print("REPRODUCIBILITY PASS:", verify_reproducibility(), "data files")
