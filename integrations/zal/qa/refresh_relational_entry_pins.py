#!/usr/bin/env python3
"""Check or refresh the standalone relational launcher's captured-source pins."""

import argparse
import hashlib
from pathlib import Path
import re


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path,
                        default=Path(__file__).resolve().parents[1] / 'relational_profile')
    parser.add_argument('--write', action='store_true')
    options = parser.parse_args()
    entry = options.directory / '__main__.py'
    original = entry.read_bytes()
    pins = {name: hashlib.sha256((options.directory / f'{name}.py').read_bytes()).hexdigest()
            for name in ('profile', 'bridge')}
    block = '    expected = {\n' + ''.join(f'        {name!r}: {digest!r},\n' for name, digest in pins.items())
    pattern = rb'(?m)^    expected = \{\n(?:        [^\n]+\n)+    \}\n'
    generated, count = re.subn(pattern, (block + '    }\n').encode('ascii'), original)
    if count != 1:
        parser.exit(1, 'Expected exactly one standalone source pin block\n')
    if original != generated:
        if not options.write:
            parser.exit(1, 'The standalone source pins differ. Run this generator with --write.\n')
        entry.write_bytes(generated)


if __name__ == '__main__':
    main()
