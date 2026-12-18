#!/usr/bin/env python3
"""Ejecuta un plan descargado del constructor de corpus de EmoParse."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from emoparse.acquisition.research_plan import ResearchPlan, execute


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Adquisición reproducible por cuentas, temas y fechas"
    )
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--dry-run", action="store_true", help="Validar sin conectar ni escribir")
    args = parser.parse_args(argv)
    try:
        plan = ResearchPlan.load(args.plan)
        if args.dry_run:
            print(
                json.dumps(
                    {"plan_valido": True, "plan": plan.to_dict()}, ensure_ascii=False, indent=2
                )
            )
            return 0
        report = execute(plan)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "completed" else 1
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        parser.exit(2, f"ERROR: {exc}\n")
    except Exception as exc:
        parser.exit(1, f"ERROR de adquisición: {type(exc).__name__}: {exc}\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
