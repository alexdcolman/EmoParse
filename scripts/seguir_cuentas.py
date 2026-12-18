#!/usr/bin/env python3
"""Registra capturas sucesivas de cuentas públicas a partir de un plan de EmoParse."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from emoparse.acquisition.research_plan import ResearchPlan
from emoparse.acquisition.seguimiento import capture_window, rebuild_indices, window_plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capturas de cuentas Bluesky por períodos")
    parser.add_argument("--plan", type=Path, required=True, help="Plan con cuentas explícitas")
    parser.add_argument("--carpeta", type=Path, required=True, help="Carpeta del seguimiento")
    parser.add_argument("--desde", type=date.fromisoformat)
    parser.add_argument("--hasta", type=date.fromisoformat)
    parser.add_argument("--dry-run", action="store_true", help="Validar sin escribir ni conectarse")
    parser.add_argument("--reindex", action="store_true", help="Reconstruir CSV sin adquisiciones")
    args = parser.parse_args(argv)
    try:
        plan = ResearchPlan.load(args.plan)
        if args.reindex:
            if args.desde or args.hasta or args.dry_run:
                raise ValueError("--reindex se utiliza sin fechas ni --dry-run")
            result = rebuild_indices(args.carpeta, plan)
        else:
            if args.desde is None or args.hasta is None:
                raise ValueError("Es necesario indicar --desde y --hasta")
            window = window_plan(plan, args.carpeta, args.desde, args.hasta)
            result = (
                {"plan_ventana": window.to_dict(), "dry_run": True}
                if args.dry_run
                else capture_window(plan, args.carpeta, args.desde, args.hasta)
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("status", "completed") == "completed" else 1
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        parser.exit(2, f"ERROR: {exc}\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
