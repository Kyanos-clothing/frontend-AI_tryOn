"""Create a FLUX environment that can reuse an existing PyTorch runtime."""

import argparse
import sys
import sysconfig
import venv
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    target = parser.parse_args().destination.resolve()
    source = Path(sys.prefix).resolve()
    if source == target:
        parser.error("Use a separate destination for the FLUX environment.")

    try:
        import torch
    except ImportError:
        parser.error("Set FLUX_PYTHON to a Python interpreter with CUDA or ROCm PyTorch installed.")
    if not torch.cuda.is_available():
        parser.error("The selected Python cannot see a CUDA or ROCm GPU. Check FLUX_PYTHON.")

    use_system_packages = sys.prefix == sys.base_prefix
    venv.create(target, with_pip=True, system_site_packages=use_system_packages)
    if not use_system_packages:
        packages = Path(sysconfig.get_path("purelib"))
        inherited = target / packages.relative_to(source) / "kyanos-torch-runtime.pth"
        inherited.write_text(f"{packages}\n", encoding="utf-8")


if __name__ == "__main__":
    main()
