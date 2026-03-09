# GitHub Repository Contributor Analyser

A script to count contributors to a set of GitHub repositories, distinguishing
between all-time contributors, newly sustained community contributors, and the
current number of maintainers.

Designed to be run periodically (e.g. quarterly) to track volunteer community
engagement over time. Each run is self-contained: counts reflect activity within
the provided window, so results can be aggregated across runs without
double-counting.

---

## Setup

The script requires Python and the `requests` library. A conda environment file
is provided:

```bash
conda env create -f environment.yml
conda activate gh-contributors
```

---

## Usage

```bash
python github_contributors.py \
    --repos repos.txt \
    --since 2024-01-01 \
    --token YOUR_TOKEN \
    [--exclude team.txt] \
    [--verbose | --quiet]
```

Output is written to stdout in CSV format. To save it to a file:

```bash
python github_contributors.py --repos repos.txt --since 2024-01-01 --token YOUR_TOKEN \
    > results.csv
```

Log and warning messages are written to stderr and will not appear in the CSV file.

---

## Arguments

| Argument | Required | Description |
|---|---|---|
| `--repos FILE` | Yes | Path to a text file listing repositories to analyse (see format below). |
| `--since DATE` | Yes | Start date for the analysis window, in `YYYY-MM-DD` format. |
| `--token TOKEN` | Yes | GitHub personal access token (see Permissions below). |
| `--exclude FILE` | No | Path to a text file of GitHub handles to exclude from all counts (see format below). |
| `--verbose` / `-v` | No | Enable detailed progress logging to stderr. |
| `--quiet` / `-q` | No | Suppress all output except errors. `--verbose` and `--quiet` are mutually exclusive. |

---

## Input file formats

### Repos file (`--repos`)

One repository per line in `organisation/repository` format. Blank lines and
lines beginning with `#` are ignored.

```
# Core repositories
my-org/my-repo
my-org/another-repo
```

### Exclusions file (`--exclude`)

One GitHub handle per line. Use this to exclude paid team members from the
counts, since the metrics are intended to measure volunteer community engagement.
Blank lines and lines beginning with `#` are ignored.

```
# Full-time team
alice
bob
carol
```

---

## Output

The script produces a CSV with the following columns:

| Column | Description |
|---|---|
| `repository_url` | Full GitHub URL of the repository. |
| `total_contributors` | All-time count of unique handles who have ever opened or commented on an issue or pull request. |
| `new_sustained_contributors_since_date` | Count of handles whose 2nd issue/PR contribution (open or comment) falls on or after `--since`. Their first contribution may have been earlier. |
| `maintainer_count` | Current count of collaborators with Maintain or Admin access to the repository. |

### Aggregating across runs

Because each run counts only activity within its window, you can sum
`new_sustained_contributors_since_date` across runs without double-counting,
as long as you advance the `--since` date each time to match the end date of
the previous run.

`total_contributors` and `maintainer_count` are point-in-time figures and
should not be summed; take the most recent run's value for each repository
instead.

---

## Permissions

The script is entirely read-only and makes only HTTP GET requests.

A **classic personal access token** with the following scopes is recommended:

- `public_repo` — to read issues, pull requests, and comments (use `repo` instead if any repositories are private)
- `read:org` — to read the collaborators list

You can create one at:

**GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic)**

---

## Error handling

- Repositories that are inaccessible or return an error are skipped with a
  warning logged to stderr. All other repositories in the list are still
  processed.
- Run with `--verbose` to see detailed progress, including which repositories
  are being processed and which API calls are being made.

---

## Generative AI
The files in this repository, including this README, were generated with the assistance of Claude Sonnet 4.6.
The contents of all files were reviewed by a human before use. 

