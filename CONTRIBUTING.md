# Contributing

Reports of wrong results, questions and pull requests are welcome.

Do not put the details of a security problem in an issue. Open one that says only
that there is a problem, and a private report will be opened for you.

## Report a wrong result

Open an issue with the rows of a register that show it, the finding or the score that
you got, the version, and what you expected. Use made-up data. Do not send data of a real site or client.

## Set up and check

The [README](README.md#local-development) says how to install the backend and the page
for development. CI runs these checks:

```bash
cd backend
ruff format --check .
ruff check .
mypy
python -m pytest

cd ../frontend
npm ci
npm run lint
npm test
npm run build
```

One more job builds the page, starts the application with it and opens it in
Chromium, in each language of the page. The [README](README.md#frontend) says
how to run it.

## Propose a change

- Open an issue first for a change of a rule, of the score, of the reports or of the API. It is cheaper to agree on it before it is written.
- Write the test first, and see it fail without your change.
- A new rule has a description in the [user manual](docs/user-guide/README.md) and a case in `backend/tests/test_finding_value.py`.
- A sentence of the page is an entry of `frontend/src/locales/en.json`, and of the file of each other language. The [frontend README](frontend/README.md#languages) says how.
- After a change of the requirements run `uv lock` in `backend`, or `npm install` in `frontend`.
- Add a line under *Unreleased* in the [changelog](CHANGELOG.md), for the people who use the program and do not read its code.
- Keep one subject in each pull request. Say what was wrong, what changes, how you checked it, and what it does not cover.

Contributions are published under the [license](LICENSE) of the project.
