import sys
from pathlib import Path

import grpc_tools
from grpc_tools import protoc


ROOT = Path(__file__).resolve().parent.parent
PROTO_DIR = ROOT / "proto"
OUT_DIR = ROOT / "generated"


def main() -> int:
    OUT_DIR.mkdir(exist_ok=True)
    proto_file = PROTO_DIR / "flight.proto"
    include_dir = Path(grpc_tools.__file__).resolve().parent / "_proto"
    result = protoc.main(
        [
            "grpc_tools.protoc",
            f"-I{PROTO_DIR}",
            f"-I{include_dir}",
            f"--python_out={OUT_DIR}",
            f"--grpc_python_out={OUT_DIR}",
            str(proto_file),
        ]
    )
    init_file = OUT_DIR / "__init__.py"
    if not init_file.exists():
        init_file.write_text("", encoding="utf-8")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
