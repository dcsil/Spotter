---
title: Contributing
description: How to report a bug, suggest a feature, or change the code.
---

Spotter is open source and its code is public on [GitHub](https://github.com/dcsil/Spotter). If something breaks or you have an idea, open an issue and we'll get back to you.

Spotter detects people, not identities. Changes that add face recognition, re-identify someone across sessions, or stream live video off the venue's network will not be accepted.

## Report a bug

Use the [bug report form](https://github.com/dcsil/Spotter/issues/new?template=bug_report.yml). It asks which part of Spotter broke, what you saw, what you expected, and how to make it happen again.

## Suggest a feature

Use the [suggestion form](https://github.com/dcsil/Spotter/issues/new?template=suggestion.yml). Tell us the problem you're trying to solve, not only the feature you want.

Before filing either one, check the [known limitations](/limitations/) and the [existing issues](https://github.com/dcsil/Spotter/issues). Don't attach footage or screenshots where a person can be identified, and remove keys, tokens and passwords from logs.

## What happens next

We reply to every new issue within 2 business days (Monday to Friday, Toronto time). The reply labels the area and tells you which way it's going:

- **Accepted:** someone picks it up and links the fix.
- **Needs more detail:** we ask a specific question. Issues with no answer after 14 days are closed, and you can reopen them any time.
- **Deferred or declined:** we write down why. Deferred issues stay open so the reason stays visible.

## Contribute code

The [contributing guide](https://github.com/dcsil/Spotter/blob/main/CONTRIBUTING.md) covers setup, the checks to run, and how pull requests are reviewed. In short:

- `main` is protected. Open a pull request from a branch, link the issue it closes, and get one approving review. Say in the pull request how a reviewer can check the change.
- If the API or the detection event changes, update the API spec in the same pull request.
- Never commit environment files, footage or model weights.
- If you find something the beta can't do yet, add it to the limitations.

Everyone taking part follows our [Code of Conduct](https://github.com/dcsil/Spotter/blob/main/CODE_OF_CONDUCT.md). Spotter is licensed under the [GNU Affero General Public License v3.0](https://github.com/dcsil/Spotter/blob/main/LICENSE), and contributions are licensed the same way.

## An issue from outside the team

An outside tester used the bug report form after trying the beta site, and we took it from report to fix:

| | |
|---|---|
| The issue | [#94: "Book a Demo" button doesn't do anything](https://github.com/dcsil/Spotter/issues/94). Both buttons on the home page only scrolled to a section with no way to book. |
| Our reply | [Reproduced and accepted](https://github.com/dcsil/Spotter/issues/94#issuecomment-7879413226) the same day, inside the 2-business-day promise, with an area label. |
| Decision | Resolved. [#95](https://github.com/dcsil/Spotter/pull/95) points the buttons at the promo and tutorial videos, with a link to ask for a walkthrough. [Closed once it was live](https://github.com/dcsil/Spotter/issues/94#issuecomment-7896270950). |
