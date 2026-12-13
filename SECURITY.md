# Security Policy

OpenRAG is an evolving project. Its current deployment configuration is
intended for local development and evaluation, not production use.

Do not use OpenRAG to process sensitive, confidential, regulated, or
customer data until you have reviewed the deployment, access-control,
storage, logging, and third-party data-handling implications and have
implemented the protections required for your environment.

## Reporting a Vulnerability

Please do not disclose security vulnerabilities in public GitHub issues,
discussions, or pull requests.

-   If GitHub private vulnerability reporting is enabled for this
    repository, use it to submit a report.
-   Otherwise, contact the maintainers privately through a contact
    method published in the repository or their GitHub profile.

When reporting a vulnerability, include as much of the following
information as you can safely provide:

-   The affected component, endpoint, or configuration.
-   The potential security impact and conditions required to reproduce
    it.
-   Clear reproduction steps or a proof of concept that does not expose
    real data.
-   Any suggested mitigation, if known.

Do not include real credentials, API keys, access tokens, personal
information, customer data, confidential documents, or other secrets in
a report. Use redacted examples and synthetic data.

Please allow the maintainers reasonable time to investigate and
coordinate a fix before publicly disclosing the issue.

## Known Security Limitations

The following limitations apply to the current development configuration
and should be addressed before any public or production deployment:

-   **Development configuration:** The Docker Compose setup is intended
    for local development and evaluation. It uses Keycloak development
    mode and example-only credentials; it is not a production-hardened
    deployment.
-   **Default credentials and secrets:** Replace all example passwords,
    default credentials, signing keys, and other secrets with strong,
    unique values before exposing any service.
-   **Unauthenticated document upload:** The document upload endpoint
    currently does not require authentication. Do not expose it to
    untrusted users or networks until suitable authentication,
    authorization, validation, and abuse protections are implemented.
-   **API and observability exposure:** Protect API routes, metrics,
    tracing, dashboards, and other observability endpoints with
    appropriate authentication, network restrictions, and access
    controls before making them reachable from a public network.
-   **External providers:** Requests or telemetry sent to external
    model, tracing, monitoring, or evaluation providers may leave your
    infrastructure. Review each provider's retention, logging,
    processing, and data-use policies before sending data.
-   **Local secrets:** Keep credentials and secrets in an ignored local
    `.env` file or a managed secret store. Never commit them to source
    control or expose them through frontend `VITE_*` variables, which
    are bundled into client-side code.

These notes describe known limitations, not an exhaustive security
assessment. Review the source code and deployment configuration for
additional risks before use.

## Deployment and Data-Handling Guidance

Before deploying OpenRAG beyond a trusted local development environment:

1.  **Establish authentication and authorization.** Require
    authentication for document uploads and all sensitive operations.
    Enforce authorization on the server for every document, collection,
    and administrative action; do not rely on frontend route guards.
2.  **Harden the deployment.** Replace development-mode services and
    sample configuration with production-appropriate settings. Restrict
    service-to-service and administrative access to only what is
    required.
3.  **Protect network boundaries.** Use TLS for traffic crossing
    untrusted networks. Keep databases, vector stores, identity
    services, metrics, tracing, and administrative interfaces on private
    networks wherever possible.
4.  **Validate uploads.** Enforce file type and size limits, validate
    content safely, generate server-side storage names, and protect
    against malicious or malformed files and resource-exhaustion
    attempts.
5.  **Protect secrets.** Use a managed secret store or securely managed
    environment configuration. Rotate any secret that may have been
    exposed, committed, or shared.
6.  **Review data flows.** Identify what is stored or transmitted by the
    API, database, vector store, logs, checkpoints, and external
    providers. Define retention and deletion procedures appropriate to
    your data.
7.  **Review observability.** Ensure logs, traces, prompts, completions,
    evaluation records, and error reports do not unintentionally contain
    credentials, personal information, or confidential content.
8.  **Test and monitor.** Apply dependency and container updates, run
    security checks, monitor access and errors, and maintain a response
    and recovery process.

## Scope

This policy covers security issues in the OpenRAG source code and the
deployment configuration maintained in this repository.

Third-party services and dependencies may have their own security
reporting processes. If a report concerns an upstream dependency or
provider, please use its responsible disclosure process as appropriate.

## Updates

The security guidance and known limitations may change as OpenRAG
evolves. Re-check this file and the deployment documentation before
upgrading or deploying a new version.
