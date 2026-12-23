# Security policy

## Reporting a vulnerability

Please don't open a public issue. Use **Security → Report a vulnerability** on
[the repository](https://github.com/Space-Paragon1/Offline-STEM-Tutor/security/advisories/new),
which only the maintainer can read. Include what an attacker could do, and the steps to
reproduce it.

This is a small volunteer project, so there is no guaranteed response time. Fixes are made
for the latest release only.

## What to expect of the software

- **On your own computer**, the server listens on `127.0.0.1` and has no login. Any program
  running as you can use it.
- **Classroom mode** keeps students' data apart by browser, but isn't a login and doesn't
  encrypt traffic. It is meant for a trusted network, never the open internet. See
  [the guide](docs/CLASSROOM.md).
- **The code runner** limits what Python programs can do to prevent accidents. It isn't a
  security boundary: don't run code you don't trust. Classroom mode switches it off.
- **Documents can contain instructions** aimed at the language model. The prompts guard
  against this, but no guard is complete. The model has no access to files or the internet.

Ways around the limits above that go further than described here are worth reporting.
