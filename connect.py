"""Backward-compatible launcher for the unified IMOS agent runtime."""


def main() -> None:
    from imos.cli import main as imos_main

    imos_main()


if __name__ == "__main__":
    main()
