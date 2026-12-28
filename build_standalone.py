from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = ROOT / "frontend"


def find_angular_dist() -> Path:
    candidates = [
        FRONTEND_DIR / "dist" / "frontend" / "browser",
        FRONTEND_DIR / "dist" / "frontend",
        FRONTEND_DIR / "dist",
    ]
    for path in candidates:
        if path.is_dir() and (path / "index.html").is_file():
            return path
    raise FileNotFoundError(
        "Built Angular bundle not found in frontend/dist. Run 'npm run build' in frontend/."
    )


def run(cmd: list[str], cwd: Path) -> None:
    print(f"> {' '.join(cmd)} (cwd={cwd})")
    subprocess.run(cmd, cwd=str(cwd), check=True)


def main() -> None:
    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
    if not (FRONTEND_DIR / "node_modules").is_dir():
        run([npm_cmd, "install"], cwd=FRONTEND_DIR)

    run([npm_cmd, "run", "build"], cwd=FRONTEND_DIR)
    dist_dir = find_angular_dist()
    print(f"Found Angular dist at: {dist_dir}")

    if importlib.util.find_spec("PyInstaller") is None:
        print(
            "PyInstaller is not installed. Install with: pip install pyinstaller pywebview",
            file=sys.stderr,
        )
        sys.exit(1)

    sep = ";" if os.name == "nt" else ":"
    add_data_arg = f"{dist_dir}{sep}frontend_dist"

    excluded_modules = [
        "torch",
        "torchvision",
        "transformers",
        "datasets",
        "accelerate",
        "scipy",
        "sklearn",
        "matplotlib",
        "pandas",
        "numpy",
        "pyarrow",
        "PIL",
        "IPython",
        "ipykernel",
        "jupyter",
        "jupyterlab",
        "notebook",
        "streamlit",
        "altair",
        "pydeck",
        "nltk",
        "sympy",
        "faiss",
        "sentence_transformers",
        "PyQt5",
        "PyQt6",
        "PySide2",
        "PySide6",
        "tkinter",
    ]
    exclude_args: list[str] = []
    for mod in excluded_modules:
        exclude_args.extend(["--exclude-module", mod])

    pyinstaller_cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "OSSimulator",
        "--add-data",
        add_data_arg,
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--hidden-import",
        "backend.app.main",
        *exclude_args,
        "launcher.py",
    ]
    run(pyinstaller_cmd, cwd=ROOT)
    print("\nStandalone build complete! Executable is located in ./dist/")


if __name__ == "__main__":
    main()
