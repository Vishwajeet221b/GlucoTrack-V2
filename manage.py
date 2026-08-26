#!/usr/bin/env python3
"""Project management commands.

    python manage.py bootstrap          create schema + load the food library
    python manage.py bootstrap --demo   ... and create a demo account with data
    python manage.py seed               reload the food library only
    python manage.py demo               create/refresh the demo account
    python manage.py reset              drop everything and bootstrap again
    python manage.py stats              print row counts
    python manage.py routes             list every URL rule
"""

from __future__ import annotations

import argparse
import os
import sys

from app import create_app
from app.extensions import db


def _app(config: str | None = None):
    return create_app(config or os.environ.get("GLUCOTRACK_CONFIG", "development"))


def cmd_bootstrap(args) -> int:
    app = _app(args.config)
    with app.app_context():
        from app.services import seed_service

        db.create_all()
        print("schema created")
        result = seed_service.seed_foods(app.config["FOODS_CSV_PATH"])
        print(f"food library: {result.summary()}")
        for problem in (result.problems or [])[:10]:
            print(f"  ! {problem}")
        if args.demo:
            from app.demo import create_demo_data

            print(create_demo_data())
    return 0


def cmd_seed(args) -> int:
    app = _app(args.config)
    with app.app_context():
        from app.services import seed_service

        db.create_all()
        result = seed_service.seed_foods(app.config["FOODS_CSV_PATH"], limit=args.limit)
        print(f"food library: {result.summary()}")
    return 0


def cmd_demo(args) -> int:
    app = _app(args.config)
    with app.app_context():
        from app.demo import create_demo_data

        print(create_demo_data(email=args.email, password=args.password, days=args.days))
    return 0


def cmd_reset(args) -> int:
    app = _app(args.config)
    with app.app_context():
        db.drop_all()
        print("dropped all tables")
    return cmd_bootstrap(args)


def cmd_stats(args) -> int:
    app = _app(args.config)
    with app.app_context():
        from sqlalchemy import func, select

        from app.models import Food, Goal, MealEntry, Profile, User

        rows = [
            ("users", User),
            ("profiles", Profile),
            ("goals", Goal),
            ("foods", Food),
            ("meal_entries", MealEntry),
        ]
        for label, model in rows:
            count = db.session.scalar(select(func.count()).select_from(model))
            print(f"{label:14s} {count}")
        library = db.session.scalar(
            select(func.count()).select_from(Food).where(Food.owner_id.is_(None))
        )
        custom = db.session.scalar(
            select(func.count()).select_from(Food).where(Food.owner_id.is_not(None))
        )
        print(f"{'  library':14s} {library}")
        print(f"{'  custom':14s} {custom}")
    return 0


def cmd_routes(args) -> int:
    app = _app(args.config)
    rules = sorted(app.url_map.iter_rules(), key=lambda rule: str(rule))
    for rule in rules:
        methods = ",".join(sorted(rule.methods - {"HEAD", "OPTIONS"}))
        print(f"{methods:22s} {str(rule):46s} {rule.endpoint}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="GlucoTrack management commands")
    parser.add_argument("--config", default=None, help="configuration name")
    sub = parser.add_subparsers(dest="command", required=True)

    bootstrap = sub.add_parser("bootstrap", help="create schema and load foods")
    bootstrap.add_argument("--demo", action="store_true", help="also create a demo account")
    bootstrap.set_defaults(func=cmd_bootstrap)

    seed = sub.add_parser("seed", help="reload the food library")
    seed.add_argument("--limit", type=int, default=None)
    seed.set_defaults(func=cmd_seed)

    demo = sub.add_parser("demo", help="create or refresh the demo account")
    demo.add_argument("--email", default="demo@glucotrack.test")
    demo.add_argument("--password", default="Demo1234")
    demo.add_argument("--days", type=int, default=7)
    demo.set_defaults(func=cmd_demo)

    reset = sub.add_parser("reset", help="drop all tables then bootstrap")
    reset.add_argument("--demo", action="store_true")
    reset.set_defaults(func=cmd_reset)

    sub.add_parser("stats", help="print row counts").set_defaults(func=cmd_stats)
    sub.add_parser("routes", help="list URL rules").set_defaults(func=cmd_routes)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
