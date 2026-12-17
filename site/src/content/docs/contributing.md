---
title: Contributing
description: How to report a bug or offer a change.
---

Bug reports, suggestions, and pull requests are welcome.

Spotter detects people, not identities. Changes that add face recognition, re-identify someone across sessions, or stream live video off the venue's network will not be accepted.

## Reporting a problem

Check [Limitations](/limitations/) first. A gap that is already listed there is known.

When you report something new, include what you did, what you expected, and what happened. Do not attach footage or screenshots where a person can be identified, and remove keys, tokens, and passwords from logs.

A maintainer aims to reply within two business days (Monday to Friday, Toronto time), label the area, and say whether it is accepted, needs more detail, or deferred. A report that needs more detail and gets no answer for 14 days is closed. It can be reopened. Deferred items stay open so the reason stays visible.

## Changing the product

`main` is protected. Open a pull request from a branch, link the issue it closes, and get one approving review. Say in the pull request how a reviewer can check the change.

If the API or the detection event changes, update the API spec in the same pull request. Never commit environment files, footage, or model weights. If you find something the beta cannot do yet, add it to the limitations.

Spotter is licensed under the [GNU Affero General Public License v3.0](https://www.gnu.org/licenses/agpl-3.0.html). Contributions are licensed the same way.
