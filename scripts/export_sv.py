#!/usr/bin/env python3
"""Build a portable SystemVerilog distribution with a relative filelist."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def export(destination):
    destination.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as temporary:
        build = Path(temporary).resolve()
        subprocess.run(["veryl", "build", "--quiet", "--out-dir", str(build)], cwd=ROOT, check=True)
        files = []
        for line in (build / "math.f").read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            source = (build / line.strip()).resolve()
            relative = source.relative_to(build)
            output = destination / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text("".join(
                line for line in source.read_text(encoding="utf-8").splitlines(keepends=True)
                if not line.startswith("//# sourceMappingURL=")
            ), encoding="utf-8")
            files.append(relative.as_posix())
        (destination / "math.f").write_text("\n".join(files) + "\n", encoding="utf-8")
        shutil.copy2(ROOT / "LICENSE", destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new output directory")
    export(parser.parse_args().destination.resolve())


if __name__ == "__main__":
    main()
