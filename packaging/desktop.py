import json
from pathlib import Path
import sys


def main():
    if sys.argv[1:2]==["--origin-session"]:
        from electrolab.origin_worker import session_main
        return session_main(sys.argv[2])
    if sys.argv[1:2] == ["--origin-worker"]:
        from electrolab.origin_worker import dispatch
        folder = Path(sys.argv[2])
        try:
            response = dispatch(json.loads((folder / "request.json").read_text(encoding="utf-8")))
            code = 0
        except Exception as error:
            response, code = {"error": str(error)}, 1
        (folder / "response.json").write_text(json.dumps(response), encoding="utf-8")
        return code
    if sys.argv[1:2] == ["--verify-release"]:
        from release_probe import verify
        return verify(Path(sys.argv[2]), "--origin" in sys.argv, "--unavailable" in sys.argv)
    from electrolab.gui import run
    return run()


if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()
    raise SystemExit(main())
