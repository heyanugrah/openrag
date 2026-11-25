# Security

Do not use OpenRAG to process sensitive or customer data until the deployment
and data-handling implications have been reviewed.

## Reporting a vulnerability

Please do not report security vulnerabilities in public issues. Use GitHub's
private vulnerability reporting if it is enabled for this repository; otherwise
contact the maintainers privately. Include the affected component, impact, and
steps to reproduce where safe. Do not include real credentials, tokens,
customer data, or confidential documents.

## Deployment notes

- The Compose configuration is for local development and evaluation, not
  production. It uses Keycloak development mode and example-only passwords.
- Change every default password and secret before exposing any service.
- The document upload endpoint currently does not require authentication.
- The API and observability endpoints require network-level protection before
  deployment on a public network.
- Keep secrets in an ignored local `.env` or a managed secret store, never in
  source control or frontend `VITE_*` variables.
- Review the README's security limitations before using external model,
  tracing, or evaluation providers.
