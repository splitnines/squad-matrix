# Squad Matrix Generator

A command-line tool for creating and validating squad rotation schedules. Schedule data is maintained in `squad_matrix.yaml`, and the tool can produce Markdown, CSV, HTML, and JSON files.

## Requirements

- Python 3.10 or newer
- PyYAML (listed in `requirements.txt`)

## Installation

From the project directory, create a virtual environment and install the dependency:

### Linux or macOS

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Windows PowerShell

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Quick start

Generate the default Markdown and long-form CSV outputs:

```bash
python squad_matrix.py
```

The files are written to `generated/`:

```text
generated/
├── squad_matrix.md
└── squad_matrix.csv
```

The schedule is validated before any output is written. A successful run reports something similar to:

```text
Validation passed: 3 days, 192 bay assignments
```

## Command-line options

View the built-in help:

```bash
python squad_matrix.py --help
```

### Select output formats

The supported formats are `markdown`, `csv`, `html`, and `json`. Multiple formats are separated by commas without spaces:

```bash
python squad_matrix.py --format markdown
python squad_matrix.py --format markdown,csv
python squad_matrix.py --format markdown,csv,html,json
```

### Select days

Day names are case-insensitive:

```bash
python squad_matrix.py --day friday
python squad_matrix.py --day saturday,sunday
python squad_matrix.py --day saturday,sunday --format markdown,html
```

The complete YAML configuration is always validated, even when only selected days are written.

### Select a CSV layout

Long-form CSV is the default:

```bash
python squad_matrix.py --format csv --csv-layout long
```

Long-form CSV contains one row for every bay position:

```csv
day,session,time,zone,bay,squad
Friday,morning,09:00,A,1,101
Friday,morning,09:00,A,2,102
Friday,morning,09:00,A,8/9,
```

Matrix-style CSV creates a separate wide file for each selected day:

```bash
python squad_matrix.py --format csv --csv-layout matrix
```

Example files:

```text
generated/friday_matrix.csv
generated/saturday_matrix.csv
generated/sunday_matrix.csv
```

### Change the output directory

```bash
python squad_matrix.py --output-dir schedules
```

### Use another configuration

```bash
python squad_matrix.py --config another_match.yaml
```

Options can be combined:

```bash
python squad_matrix.py \
  --config another_match.yaml \
  --day saturday,sunday \
  --format markdown,csv,html \
  --csv-layout matrix \
  --output-dir schedules
```

### Validate without creating files

```bash
python squad_matrix.py --validate-only
```

## YAML configuration

The default configuration is `squad_matrix.yaml`. It contains two main sections:

- `bays`: the zones and ordered bay positions
- `days`: the days, sessions, times, and initial squad positions

Times must use 24-hour `HH:MM` notation. Squad numbers may be written as numbers, but they are treated as identifiers.

### Complete example

```yaml
bays:
  A: ["1", "2", "8/9", "3"]
  B: ["4", "5", "6", "7"]

days:
  Friday:
    lunch: "12:20"
    sessions:
      morning:
        label: Morning Session
        start: "09:00"
        interval_minutes: 50
        stops: 4
        zones:
          A: [101, 102, null, 106]
          B: [104, null, 105, 103]

      afternoon:
        label: Afternoon Session
        start: "13:20"
        interval_minutes: 50
        stops: 4
        zones:
          A: [104, null, 105, 103]
          B: [101, 102, null, 106]
```

### Stops and rotation behavior

A **stop** is one scheduled time slot in which every active squad is assigned to a bay. The `stops` setting controls how many bay assignments each squad completes during that session.

The values under `zones` define the first stop of a session. Each subsequent stop rotates the values one position to the right.

For example:

```yaml
A: [101, 102, 103, 104]
```

produces:

```text
Stop 1: 101  102  103  104
Stop 2: 104  101  102  103
Stop 3: 103  104  101  102
Stop 4: 102  103  104  101
```

The times are calculated from `start`, `interval_minutes`, and `stops`.

### Intentional empty positions

Use YAML `null` for an empty bay:

```yaml
zones:
  A: [101, 102, null, 106]
  B: [104, null, 105, 103]
```

The empty positions rotate just like squads. They appear as blank cells in generated tables and CSV files.

Do not put `null` in quotation marks. Quoted `"null"` would be treated as a squad identifier.

## Adding a day

Add another entry under `days`:

```yaml
  Monday:
    lunch: "12:00"
    sessions:
      morning:
        label: Morning Session
        start: "08:00"
        interval_minutes: 50
        stops: 4
        zones:
          A: [601, 602, 603, 604]
          B: [605, 606, 607, 608]

      afternoon:
        label: Afternoon Session
        start: "12:50"
        interval_minutes: 50
        stops: 4
        zones:
          A: [605, 606, 607, 608]
          B: [601, 602, 603, 604]
```

YAML indentation is significant. Keep each new day aligned with the existing day names.

## Adding or changing zones

Zones are configurable. For example, a match can have four zones:

```yaml
bays:
  A: ["1", "2", "3", "4"]
  B: ["5", "6", "7", "8"]
  C: ["9", "10", "11", "12"]
  D: ["13", "14", "15", "16"]
```

Every session must then define all four zones:

```yaml
zones:
  A: [601, 602, 603, 604]
  B: [605, 606, 607, 608]
  C: [609, 610, 611, 612]
  D: [613, 614, 615, 616]
```

The outputs automatically add columns for the additional zones.

Squads rotate within a zone during a session; they do not automatically transfer to another zone. To move a squad between zones, place it in the desired zone's starting list in a later session.

## Changing the number of bays

The bay lists can contain more or fewer positions:

```yaml
bays:
  A: ["1", "2", "3", "4", "5"]
  B: ["6", "7", "8", "9", "10"]
```

Each session must provide exactly one starting value—either a squad or `null`—for every bay:

```yaml
stops: 5
zones:
  A: [101, 102, 103, 104, 105]
  B: [106, 107, 108, 109, 110]
```

To visit every bay in a zone during one session, set `stops` equal to the number of bays in that zone. For example, four bays and `stops: 4` means each squad makes four stops.

Zones may technically contain different numbers of bays, but every zone in a session shares one `stops` value. The number of stops cannot exceed the size of the smallest zone, so equal-sized zones are the simplest arrangement.

A label such as `"8/9"` is one logical bay position. The program does not interpret the slash as two bays.

## Validation rules

Before generating files, the tool checks that:

- day and session structures are valid;
- times use `HH:MM` format;
- intervals and stop counts are positive;
- sessions on the same day do not overlap;
- every session defines every configured zone;
- each zone has exactly one starting position per bay;
- a squad is not duplicated in a session or time slot;
- stops do not exceed the number of bays in the smallest zone; and
- across the complete configuration, every participating squad visits every configured bay exactly once.

The final rule is important when adding days or zones. If Zones C and D are added, existing squads must also be scheduled to visit every bay in Zones C and D. If a squad has already completed every bay, assigning it again will produce a repeated-visit validation error.

## Output formats

### Markdown

Human-readable tables suitable for review, email, documentation, and Git version control.

### Long-form CSV

One row per bay position. This is the recommended format for filtering, analysis, database imports, and generating other reports. Intentional empty positions are retained as rows with a blank `squad` field.

### Matrix-style CSV

One wide file per day, with a column for each zone and bay. This most closely resembles the original spreadsheet layout.

### HTML

A styled, printable schedule with a separate printed page for each day.

### JSON

A flat list of assignment objects for websites, scripts, and other software integrations.

## Current scheduling model

The tool is configurable, but it currently assumes:

1. one global bay layout is used by every day and session;
2. every session includes every configured zone;
3. all squads rotate one position to the right each stop;
4. all zones in a session use the same number of stops; and
5. every squad visits every configured bay exactly once across the complete schedule.

Matches requiring different rotation directions, custom movement patterns, repeated bay visits, partial rotations, or different bay layouts on different days would require enhancements to the generator.

## Troubleshooting

### `PyYAML is required`

Install the project dependency:

```bash
pip install -r requirements.txt
```

### `configuration file not found`

Run the command from the project directory or provide the YAML path explicitly:

```bash
python squad_matrix.py --config /path/to/squad_matrix.yaml
```

### `duplicate starting squads`

The same squad appears more than once in a session's initial zone lists. Remove or replace the duplicate.

### `expected ... starting positions`

The number of values in a zone does not match the number of bays configured for that zone. Add squads or `null` values, or remove extra values.

### `Squad ... does not visit`

The squad has not been assigned enough sessions to visit every configured bay.

### `Squad ... visits more than once`

The squad has been scheduled on a bay more than once. Review its zone assignments across all days.

## Running the tests

```bash
python -m unittest -v
```
