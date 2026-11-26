"""Learn an initial skill on the source PSD and revise it using the practice PSD and feedback."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "runtime"))
from provider import key
from run_demo import prepare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tutorial", type=Path, default=ROOT / "materials/tutorial.md")
    args = parser.parse_args()
    key()
    print(json.dumps(prepare(args.output.resolve(), args.tutorial.resolve()), ensure_ascii=True))


if __name__ == "__main__":
    main()

