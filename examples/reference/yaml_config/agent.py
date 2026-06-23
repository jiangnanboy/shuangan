#!/usr/bin/env python3
"""Zero-code agent -- configure everything in YAML.

python agent.py                          # uses shuangan.yaml
python agent.py --config shuangan_openai.yaml
python agent.py --llm openai:gpt-4o     # override LLM from CLI
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_repo_root = Path(__file__).resolve().parent.parent.parent.parent
_examples_dir = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_repo_root / "src"))
sys.path.insert(0, str(_examples_dir))

from _mode import add_mode_flags, resolve_sandbox  # noqa: E402
from _preflight import check  # noqa: E402

from shuangan import Agent


def _resolve_llm(config_path: str, cli_llm: str | None) -> str:
    """Read the LLM provider from YAML, with optional CLI override."""
    if cli_llm:
        return cli_llm
    import yaml

    with open(config_path) as f:
        data = yaml.safe_load(f) or {}
    return data.get("llm", {}).get("provider", "ollama:llama3")


def main() -> None:
    parser = argparse.ArgumentParser(description="YAML-configured shuangan Agent")
    parser.add_argument(
        "--config",
        default=str(Path(__file__).resolve().parent / "shuangan.yaml"),
        help="Path to shuangan.yaml config file",
    )
    parser.add_argument("--llm", default=None, help="Override LLM provider:model")
    parser.add_argument("--verbose", action="store_true")

    # YAML supplies the default mode; CLI flags override it.
    add_mode_flags(parser)
    args = parser.parse_args()

    llm = _resolve_llm(args.config, args.llm)
    check(llm=llm)

    # Build agent from YAML
    agent = Agent.from_config(args.config)

    # CLI overrides take precedence over YAML
    if args.llm:
        from shuangan.llm.provider import LLMProvider

        agent._llm = LLMProvider(model=args.llm)
    agent.sandbox = resolve_sandbox(args, default=agent.sandbox)

    if args.verbose:
        from shuangan.observability.logging import configure_logging

        configure_logging(level="DEBUG")

    mode = "SANDBOX" if agent.sandbox else "LIVE"
    print(f"\n{'=' * 60}")
    print(f"  {agent.name}  |  Mode: {mode}")
    print(f"  Config: {args.config}")
    print(f"  LLM: {agent._llm.model}")
    print(f"{'=' * 60}")
    print()
    print("  Try asking:")
    print('    "What is the maintenance history of pump P-201?"')
    print('    "Which spare parts are in stock?"')
    print()
    print("  Type 'quit' or Ctrl+C to exit.")
    print(f"{'=' * 60}\n")

    agent.run()


if __name__ == "__main__":
    main()
