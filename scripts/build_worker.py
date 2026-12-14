"""Build the portable Python worker from an explicit runtime-only inventory."""
import argparse
from pathlib import Path
from zipfile import ZipFile, ZipInfo

SOURCE = Path(__file__).resolve().parents[1] / 'worker'


def build(destination):
    with ZipFile(destination, 'x') as bundle:
        for module in ('worker', 'experiential', 'optimization', 'route_metrics'):
            name = '__main__' if module == 'worker' else module
            entry = ZipInfo(name + '.py')
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            bundle.writestr(entry, (SOURCE / (module + '.py')).read_bytes())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    build(parser.parse_args().destination)
