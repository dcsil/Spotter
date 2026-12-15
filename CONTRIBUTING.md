# Contributing to Spotter

Thanks for helping. Spotter is a crowd-safety tool: a drone streams video to a laptop at the venue, people are detected and placed on a satellite map, and a supervisor gets alerts for closed zones and overcrowding. Bug reports, suggestions and pull requests are all welcome.

By taking part you agree to follow our [Code of Conduct](CODE_OF_CONDUCT.md).

## Reporting a bug or suggesting a feature

1. Check [known limitations](LIMITATIONS.md) and [existing issues](https://github.com/dcsil/Spotter/issues).
2. Open an issue with the matching template:
   - [Bug report](https://github.com/dcsil/Spotter/issues/new?template=bug_report.yml)
   - [Suggestion](https://github.com/dcsil/Spotter/issues/new?template=suggestion.yml)
3. Don't attach footage or screenshots where a person can be identified, and remove keys, tokens and passwords from logs.

## What happens after you file

| When | What we do |
|---|---|
| Within 2 business days (Monday to Friday, Toronto time) | A maintainer replies, adds an area label (`frontend`, `backend`, `eval`, `infra` or `data`), and tells you which way it's going: accepted, needs more detail, or deferred. |
| Accepted | It's assigned to someone and linked to the pull request that fixes it. |
| Needs more detail | We ask a specific question. If there's no answer after 14 days, we close it; reopen any time. |
| Deferred or declined | We write down why, and label it `wontfix` if we won't do it. Deferred issues stay open so the reason stays visible. |

## Changing the code

### Set up

You need Docker and [uv](https://docs.astral.sh/uv/).

```sh
cp .env.example .env        # then fill in the change-me values
docker compose up -d
```

Each component has its own README with more detail: `backend/`, `ml-workers/`, `drone-adapter/` and `frontend/`.

### Before you open a pull request

Run the same checks CI runs, for the parts you changed:

```sh
# backend/, ml-workers/ or drone-adapter/
uv sync --frozen
uv run ruff check . && uv run ruff format --check .
uv run pytest -q

# frontend/
npm ci
npm test
npm run build

# infra/
terraform fmt -check -recursive
```

### Pull requests

- `main` is protected. Open a pull request from a branch, link the issue it closes, and get one approving review.
- Fill in the pull request template, including how a reviewer can check the change.
- Use short, one-line commit messages, such as "Fix zone outline on rotated maps".
- If the API or the detection event changes, update `contracts/` in the same pull request.
- Never commit `.env` files, footage (`*.mp4`, `*.mov`) or model weights (`*.pt`).
- If you find something Spotter can't do yet, add it to `LIMITATIONS.md`.

### What we won't merge

Spotter detects people, not identities. We won't accept changes that add face recognition, re-identify individuals across sessions, or stream live video off the venue's network.

## License

Spotter is licensed under the [GNU Affero General Public License v3.0](LICENSE). By contributing, you agree that your contribution is licensed under the same terms.
