"""Prepare the Silver profile's H2 input and the controlled CO2 baseline."""

import argparse
from pathlib import Path

from .co2 import study
from .h2 import engineering


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--h2-config", type=Path, default=engineering.default_config_path()
    )
    args = parser.parse_args()
    print(engineering.prepare_controlled_tables(args.h2_config))
    print(study.prepare_controlled_tables(study.default_config_path()))


if __name__ == "__main__":
    main()
