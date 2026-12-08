# Resource localization safety

Only use resource scripts, references, glossaries and translation memories you are authorized to publish or send to a third-party provider. The existing resource and generated output files require an ownership and confidentiality review; if authorization is uncertain, restrict repository visibility immediately. Ignoring future output does not remove existing files or history.

The CLI defaults to the mock provider, which is offline and does not represent real translations. Select --provider anthropic explicitly only for approved inputs, using ANTHROPIC_API_KEY from a secret manager. Provider HTTP failures report status codes only; redirects are refused. Do not upload caches or reports containing product strings.

No actual resource content was transmitted during this audit. Review and test the changes offline before approving.
