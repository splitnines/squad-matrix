#!/usr/bin/env python3
"""Generate and validate squad rotation matrices from YAML configuration."""

from __future__ import annotations

import argparse
import csv
import html
import json
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Sequence

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


@dataclass(frozen=True)
class Assignment:
    day: str
    session: str
    time: str
    zone: str
    bay: str
    squad: str | None


@dataclass(frozen=True)
class Session:
    key: str
    label: str
    start: str
    interval_minutes: int
    stops: int
    zones: dict[str, list[str | None]]


@dataclass(frozen=True)
class Day:
    name: str
    lunch: str | None
    sessions: list[Session]


def parse_time(value: str) -> datetime:
    try:
        return datetime.strptime(value, "%H:%M")
    except ValueError as exc:
        raise ValueError(f"invalid time {value!r}; use 24-hour HH:MM") from exc


def display_time(value: str) -> str:
    return parse_time(value).strftime("%I:%M %p").lstrip("0")


def add_minutes(value: str, minutes: int) -> str:
    return (parse_time(value) + timedelta(minutes=minutes)).strftime("%H:%M")


def rotate_right(
    values: Sequence[str | None], amount: int
) -> list[str | None]:
    values = list(values)
    if not values:
        return []
    amount %= len(values)
    return values[-amount:] + values[:-amount] if amount else values


def load_config(path: Path) -> tuple[dict[str, list[str]], list[Day]]:
    if yaml is None:
        raise RuntimeError(
            "PyYAML is required. Install dependencies with: pip install "
            "-r requirements.txt"
        )
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"configuration file not found: {path}") from exc
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ValueError("configuration must be a YAML mapping")
    raw_bays = raw.get("bays")
    if not isinstance(raw_bays, dict) or not raw_bays:
        raise ValueError("configuration must define 'bays'")
    bays = {
        str(zone): [str(bay) for bay in values]
        for zone, values in raw_bays.items()
    }

    raw_days = raw.get("days")
    if not isinstance(raw_days, dict) or not raw_days:
        raise ValueError("configuration must define at least one day")

    days: list[Day] = []
    for day_name, day_data in raw_days.items():
        if not isinstance(day_data, dict):
            raise ValueError(f"day {day_name!r} must be a mapping")
        raw_sessions = day_data.get("sessions")
        if not isinstance(raw_sessions, dict) or not raw_sessions:
            raise ValueError(f"day {day_name!r} must define sessions")
        sessions: list[Session] = []
        for key, data in raw_sessions.items():
            if not isinstance(data, dict):
                raise ValueError(f"{day_name}/{key} must be a mapping")
            if "rounds" in data:
                raise ValueError(
                    f"{day_name}/{key}: 'rounds' was renamed to 'stops'; update the YAML file"
                )
            raw_zones = data.get("zones")
            if not isinstance(raw_zones, dict):
                raise ValueError(f"{day_name}/{key} must define zones")
            zones = {
                str(zone): [
                    None if squad is None else str(squad) for squad in squads
                ]
                for zone, squads in raw_zones.items()
            }
            sessions.append(
                Session(
                    key=str(key),
                    label=str(data.get("label", str(key).title())),
                    start=str(data["start"]),
                    interval_minutes=int(data.get("interval_minutes", 50)),
                    stops=int(data.get("stops", 4)),
                    zones=zones,
                )
            )
        lunch = day_data.get("lunch")
        days.append(
            Day(str(day_name), None if lunch is None else str(lunch), sessions)
        )
    return bays, days


def validate_config(
    bays: dict[str, list[str]], days: Sequence[Day]
) -> list[str]:
    errors: list[str] = []
    for day in days:
        previous_end: datetime | None = None
        for session in day.sessions:
            try:
                start = parse_time(session.start)
            except ValueError as exc:
                errors.append(f"{day.name}/{session.key}: {exc}")
                continue
            if session.interval_minutes <= 0:
                errors.append(
                    f"{day.name}/{session.key}: interval_minutes must be positive"
                )
            if session.stops <= 0:
                errors.append(
                    f"{day.name}/{session.key}: stops must be positive"
                )
            if set(session.zones) != set(bays):
                errors.append(
                    f"{day.name}/{session.key}: zones must be {list(bays)}, not {list(session.zones)}"
                )
            squads: list[str] = []
            for zone, zone_bays in bays.items():
                values = session.zones.get(zone, [])
                if len(values) != len(zone_bays):
                    errors.append(
                        f"{day.name}/{session.key}/Zone {zone}: expected "
                        f"{len(zone_bays)} starting positions, got {len(values)}"
                    )
                squads.extend(squad for squad in values if squad is not None)
            duplicates = sorted(
                s for s, count in Counter(squads).items() if count > 1
            )
            if duplicates:
                errors.append(
                    f"{day.name}/{session.key}: duplicate starting squads: {', '.join(duplicates)}"
                )
            if session.stops > min(
                (len(values) for values in bays.values()), default=0
            ):
                errors.append(
                    f"{day.name}/{session.key}: stops exceed the number of bays in a zone"
                )
            if previous_end is not None and start < previous_end:
                errors.append(
                    f"{day.name}/{session.key}: session overlaps the previous session"
                )
            previous_end = start + timedelta(
                minutes=session.interval_minutes * session.stops
            )
        if day.lunch is not None:
            try:
                parse_time(day.lunch)
            except ValueError as exc:
                errors.append(f"{day.name}/lunch: {exc}")
    return errors


def generate_assignments(
    bays: dict[str, list[str]], days: Sequence[Day]
) -> list[Assignment]:
    assignments: list[Assignment] = []
    for day in days:
        for session in day.sessions:
            for stop_number in range(session.stops):
                time = add_minutes(
                    session.start, stop_number * session.interval_minutes
                )
                for zone, zone_bays in bays.items():
                    squads = rotate_right(session.zones[zone], stop_number)
                    for bay, squad in zip(zone_bays, squads):
                        assignments.append(
                            Assignment(
                                day.name, session.key, time, zone, bay, squad
                            )
                        )
    return assignments


def validate_assignments(
    bays: dict[str, list[str]],
    assignments: Sequence[Assignment],
) -> list[str]:
    errors: list[str] = []
    by_stop: dict[tuple[str, str, str], list[Assignment]] = defaultdict(list)
    for assignment in assignments:
        by_stop[(assignment.day, assignment.session, assignment.time)].append(
            assignment
        )

    expected_slots = sum(len(values) for values in bays.values())
    for key, rows in by_stop.items():
        squads = [row.squad for row in rows if row.squad is not None]
        if len(rows) != expected_slots:
            errors.append(
                f"{'/'.join(key)}: expected {expected_slots} bay positions"
            )
        duplicates = sorted(
            s for s, count in Counter(squads).items() if count > 1
        )
        if duplicates:
            errors.append(
                f"{'/'.join(key)}: duplicate squads: {', '.join(duplicates)}"
            )

    visits: dict[str, Counter[tuple[str, str]]] = defaultdict(Counter)
    for row in assignments:
        if row.squad is not None:
            visits[row.squad][(row.zone, row.bay)] += 1
    expected_bays = {
        (zone, bay) for zone, values in bays.items() for bay in values
    }
    for squad, squad_visits in sorted(visits.items()):
        missing = expected_bays - set(squad_visits)
        repeated = sorted(
            position for position, count in squad_visits.items() if count > 1
        )
        if missing:
            errors.append(
                f"Squad {squad} does not visit: "
                + ", ".join(f"{z}-{b}" for z, b in sorted(missing))
            )
        if repeated:
            errors.append(
                f"Squad {squad} visits more than once: "
                + ", ".join(f"{z}-{b}" for z, b in repeated)
            )
    return errors


def selected_days(
    days: Sequence[Day], names: Sequence[str] | None
) -> list[Day]:
    if not names:
        return list(days)
    lookup = {day.name.casefold(): day for day in days}
    unknown = [name for name in names if name.casefold() not in lookup]
    if unknown:
        raise ValueError(f"unknown day(s): {', '.join(unknown)}")
    return [lookup[name.casefold()] for name in names]


def assignments_for_days(
    assignments: Sequence[Assignment], days: Sequence[Day]
) -> list[Assignment]:
    wanted = {day.name for day in days}
    return [row for row in assignments if row.day in wanted]


def matrix_rows(
    bays: dict[str, list[str]],
    day: Day,
    session: Session,
    assignments: Sequence[Assignment],
) -> list[list[str]]:
    columns = [(zone, bay) for zone, values in bays.items() for bay in values]
    lookup = {
        (row.time, row.zone, row.bay): row.squad or ""
        for row in assignments
        if row.day == day.name and row.session == session.key
    }
    rows: list[list[str]] = []
    for index in range(session.stops):
        time = add_minutes(session.start, index * session.interval_minutes)
        rows.append(
            [time] + [lookup[(time, zone, bay)] for zone, bay in columns]
        )
    return rows


def markdown_output(
    bays: dict[str, list[str]],
    days: Sequence[Day],
    assignments: Sequence[Assignment],
) -> str:
    lines = ["# Squad Matrix", ""]
    headers = ["Time"] + [
        f"{zone}-{bay}" for zone, values in bays.items() for bay in values
    ]
    for day in days:
        lines.extend([f"## {day.name}", ""])
        for index, session in enumerate(day.sessions):
            if index and day.lunch:
                lines.extend([f"**Lunch: {display_time(day.lunch)}**", ""])
            lines.extend([f"### {session.label}", ""])
            lines.append("| " + " | ".join(headers) + " |")
            lines.append(
                "| "
                + " | ".join(["---"] + ["---:"] * (len(headers) - 1))
                + " |"
            )
            for row in matrix_rows(bays, day, session, assignments):
                lines.append(
                    "| " + " | ".join([display_time(row[0])] + row[1:]) + " |"
                )
            end = add_minutes(
                session.start, session.stops * session.interval_minutes
            )
            lines.extend(["", f"Session end: **{display_time(end)}**", ""])
    return "\n".join(lines).rstrip() + "\n"


def html_output(
    bays: dict[str, list[str]],
    days: Sequence[Day],
    assignments: Sequence[Assignment],
) -> str:
    headers = ["Time"] + [
        f"{zone}-{bay}" for zone, values in bays.items() for bay in values
    ]
    parts = [
        """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Squad Matrix</title>
<style>body{font-family:system-ui,sans-serif;max-width:1000px;margin:2rem auto;padding:0 1rem;color:#18202a}h1,h2,h3{text-align:center}table{width:100%;border-collapse:collapse;margin-bottom:1rem}th,td{border:1px solid #8894a0;padding:.45rem;text-align:center}th{background:#dce6ef}th.zone-b{background:#e5dfef}.lunch,.end{text-align:center;font-weight:600}.day{break-after:page}@media print{body{margin:0}.day:last-child{break-after:auto}}</style>
</head><body><h1>Squad Matrix</h1>"""
    ]
    for day in days:
        parts.append(f'<section class="day"><h2>{html.escape(day.name)}</h2>')
        for index, session in enumerate(day.sessions):
            if index and day.lunch:
                parts.append(
                    f'<p class="lunch">Lunch: {display_time(day.lunch)}</p>'
                )
            parts.append(
                f"<h3>{html.escape(session.label)}</h3><table><thead><tr>"
            )
            for heading in headers:
                css = ' class="zone-b"' if heading.startswith("B-") else ""
                parts.append(f"<th{css}>{html.escape(heading)}</th>")
            parts.append("</tr></thead><tbody>")
            for row in matrix_rows(bays, day, session, assignments):
                values = [display_time(row[0])] + row[1:]
                parts.append(
                    "<tr>"
                    + "".join(f"<td>{html.escape(v)}</td>" for v in values)
                    + "</tr>"
                )
            parts.append("</tbody></table>")
            end = add_minutes(
                session.start, session.stops * session.interval_minutes
            )
            parts.append(
                f'<p class="end">Session end: {display_time(end)}</p>'
            )
        parts.append("</section>")
    parts.append("</body></html>\n")
    return "".join(parts)


def write_long_csv(path: Path, assignments: Sequence[Assignment]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["day", "session", "time", "zone", "bay", "squad"])
        for row in assignments:
            writer.writerow(
                [
                    row.day,
                    row.session,
                    row.time,
                    row.zone,
                    row.bay,
                    row.squad or "",
                ]
            )


def write_matrix_csvs(
    output_dir: Path,
    bays: dict[str, list[str]],
    days: Sequence[Day],
    assignments: Sequence[Assignment],
) -> list[Path]:
    paths: list[Path] = []
    headers = ["day", "session", "time"] + [
        f"{zone}-{bay}" for zone, values in bays.items() for bay in values
    ]
    for day in days:
        path = output_dir / f"{day.name.lower().replace(' ', '_')}_matrix.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(headers)
            for session in day.sessions:
                for row in matrix_rows(bays, day, session, assignments):
                    writer.writerow([day.name, session.key] + row)
        paths.append(path)
    return paths


def parse_list(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", type=Path, default=Path("squad_matrix.yaml")
    )
    parser.add_argument(
        "--format",
        dest="formats",
        type=parse_list,
        default=["markdown", "csv"],
        help="comma-separated: markdown,csv,html,json (default: markdown,csv)",
    )
    parser.add_argument(
        "--day", type=parse_list, help="comma-separated day names"
    )
    parser.add_argument("--output-dir", type=Path, default=Path("generated"))
    parser.add_argument(
        "--csv-layout", choices=["long", "matrix"], default="long"
    )
    parser.add_argument("--validate-only", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    allowed = {"markdown", "csv", "html", "json"}
    unknown_formats = set(args.formats) - allowed
    if unknown_formats:
        print(
            f"error: unknown format(s): {', '.join(sorted(unknown_formats))}",
            file=sys.stderr,
        )
        return 2
    try:
        bays, days = load_config(args.config)
        errors = validate_config(bays, days)
        assignments = generate_assignments(bays, days) if not errors else []
        if not errors:
            errors.extend(validate_assignments(bays, assignments))
        if errors:
            print("Validation failed:", file=sys.stderr)
            for error in errors:
                print(f"  - {error}", file=sys.stderr)
            return 1
        print(
            f"Validation passed: {len(days)} days, {len(assignments)} bay assignments"
        )
        if args.validate_only:
            return 0

        chosen_days = selected_days(days, args.day)
        chosen_assignments = assignments_for_days(assignments, chosen_days)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        if "markdown" in args.formats:
            path = args.output_dir / "squad_matrix.md"
            path.write_text(
                markdown_output(bays, chosen_days, chosen_assignments),
                encoding="utf-8",
            )
            written.append(path)
        if "csv" in args.formats:
            if args.csv_layout == "long":
                path = args.output_dir / "squad_matrix.csv"
                write_long_csv(path, chosen_assignments)
                written.append(path)
            else:
                written.extend(
                    write_matrix_csvs(
                        args.output_dir, bays, chosen_days, chosen_assignments
                    )
                )
        if "html" in args.formats:
            path = args.output_dir / "squad_matrix.html"
            path.write_text(
                html_output(bays, chosen_days, chosen_assignments),
                encoding="utf-8",
            )
            written.append(path)
        if "json" in args.formats:
            path = args.output_dir / "squad_matrix.json"
            path.write_text(
                json.dumps(
                    [asdict(row) for row in chosen_assignments], indent=2
                )
                + "\n",
                encoding="utf-8",
            )
            written.append(path)
        for path in written:
            print(f"Wrote {path}")
        return 0
    except (KeyError, TypeError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
