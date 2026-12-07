"""Export trained Word2Vec as read-only, memory-mappable inference vectors."""
import argparse
from pathlib import Path

from gensim.models import Word2Vec

from utils.cli import cli_main


@cli_main
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    Word2Vec.load(args.model).wv.save(str(output), separately=['vectors'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
