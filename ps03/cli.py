"""Owner: P4 (agent-app). One pipeline used by both the CLI and the Streamlit app."""
from __future__ import annotations


def run(input_path, domain_workbook):
    """Load -> engine -> assess. Returns a result object with every table and the ledger."""
    raise NotImplementedError


def main(argv: list[str] | None = None) -> int:
    """`python -m ps03 score <file> --domain <workbook> [--out scored.csv]`."""
    raise NotImplementedError
