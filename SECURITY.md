# Security Policy

**Sh.M Operator** by Shayan Monavari (Sh.M) operates the user's computer
on their instructions, so security reports are taken seriously.

## Reporting a vulnerability

Please **do not** open a public issue for a security problem.

1. Preferred: use GitHub's private vulnerability reporting on this
   repository — **Security → Report a vulnerability**
   (https://github.com/shayanmonavari1388/shm-operator/security/advisories/new).
2. If that is unavailable, contact Shayan Monavari through
   https://shayanmonavari.ir or https://shm.shayanmonavari.ir and say it
   is a security report for Sh.M Operator.

Include: affected version, platform (Windows/Linux/macOS, build type),
steps to reproduce, impact, and any proof of concept. **Never include
real API keys, tokens or personal data** in a report — redact them.

You will get an acknowledgement, a fix or a clear explanation, and credit
in the release notes if you want it.

## Supported versions

| Version | Supported |
|---|---|
| Latest release (0.1.x) | Yes |
| Older releases | No — please update |

## Security model (what the product promises)

- The interface binds to `127.0.0.1` only and requires a per-launch
  token; there is no remote access in this release.
- Destructive actions, software installs and privileged commands require
  explicit approval in the UI.
- File access is limited to allowed directories; a blocked-app list is
  supported.
- API keys are stored in Windows Credential Manager (or read from the
  environment), redacted from logs, and sent only to the provider the
  user selected.
- Web and file content is treated as untrusted data, never as
  instructions to the agent.
- The agent never disables antivirus, firewall or Windows protections,
  and the emergency stop (STOP banner / Ctrl+Alt+Esc) always returns
  control to the user.

Anything that breaks one of these promises — approval bypass, sandbox
escape, token bypass, key leakage, prompt-injection turning into
unapproved actions — is a security bug. Please report it privately as
above.
