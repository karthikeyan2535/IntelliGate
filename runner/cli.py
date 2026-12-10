"""One-shot CLI entrypoint used inside a Render Sandbox."""
import json
import sys

from server import execute


def main():
    json.dump(execute(json.load(sys.stdin)), sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
