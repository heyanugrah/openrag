# Contributing to OpenRAG

First of all, thank you for your interest in contributing to **OpenRAG**!

OpenRAG is an independent, community-driven open-source initiative focused on building secure, extensible, and practical Generative AI infrastructure.

Our goal is to bring together developers, AI engineers, researchers, and open-source enthusiasts to explore ideas, solve engineering challenges, and build useful AI systems together.

We welcome contributions of all kinds, including code, documentation, testing, bug reports, architectural feedback, and new ideas.

Every meaningful contribution helps move the project forward.

---

## 1. Areas Where You Can Contribute

We welcome contributions across several areas of OpenRAG.

### 1.1 Cloud-Boundary PII Protection

Improving sensitive data protection across LLM request pipelines.

- Pre-Portkey PII detection and masking.
- Named Entity Recognition (NER) integration.
- Deterministic token replacement.
- Redis-based temporary token vault with TTL management.
- Keycloak role-based authorization for data restoration.
- Security improvements for external LLM integrations.

### 1.2 MCP Server Integrations

Expanding OpenRAG's tool integration capabilities.

- PostgreSQL MCP connectors.
- REST API integrations.
- Multi-format document parsers.
- Additional MCP server tools.
- Tool execution and error-handling improvements.

### 1.3 Hybrid Search and Retrieval

Improving retrieval quality and performance.

- BM25 sparse retrieval with dense embeddings.
- Qdrant hybrid search integration.
- Chunking strategies and benchmarks.
- Retrieval optimization.
- Search relevance evaluation.

### 1.4 Automated Evaluations and Infrastructure

Improving reliability, testing, and deployment.

- DeepEval evaluation pipelines.
- Automated CI regression testing.
- Docker Compose improvements.
- Ollama and vLLM integration.
- Monitoring and observability improvements.

### 1.5 Backend, Frontend, and Documentation

Contributions are also welcome in:

- Python and FastAPI backend development.
- LangGraph workflow improvements.
- Vue 3 frontend development.
- API design and documentation.
- Bug fixes and performance improvements.
- Testing and developer experience.

---

## 2. Getting Started

To contribute to OpenRAG:

1. Fork the repository.
2. Clone your fork locally.
3. Create a dedicated feature branch.
4. Set up the development environment.
5. Implement your changes.
6. Run relevant tests.
7. Submit a Pull Request.

### Clone the repository

```bash
git clone https://github.com/<your-username>/openrag.git

cd openrag
```

### Create a feature branch

```bash
git checkout -b feature/your-feature-name
```

### Commit your changes

```bash
git add .

git commit -m "feat: describe your changes"
```

Push your branch and open a Pull Request against the OpenRAG repository.

---

## 3. Pull Request Guidelines

Before submitting a Pull Request, please ensure that:

- Your code follows the existing project structure.
- Changes are readable, maintainable, and properly organized.
- Relevant tests are included or updated.
- Existing functionality is not unintentionally broken.
- Documentation is updated when necessary.
- Your Pull Request clearly explains the problem and proposed solution.

Every Pull Request is subject to review.

The project maintainer may request modifications, provide feedback, or decline changes that do not align with the project's direction, quality standards, or security requirements.

Merging a contribution is not guaranteed.

---

## 4. Reporting Bugs and Suggesting Features

We encourage contributors to report issues and suggest improvements.

When reporting a bug, please include:

- A clear description of the problem.
- Steps to reproduce the issue.
- Expected and actual behavior.
- Relevant error messages or logs.
- Environment details, where applicable.

For new feature proposals, explain:

- The problem you want to solve.
- Your proposed approach.
- Potential architectural implications.
- Possible alternatives or improvements.

For significant architectural changes, please open an issue for discussion before starting implementation.

---

## 5. Code Quality and Security

OpenRAG aims to maintain reliable and secure AI infrastructure.

Contributors are encouraged to:

- Follow Python and JavaScript best practices where applicable.
- Avoid introducing unnecessary dependencies.
- Handle exceptions and errors appropriately.
- Never commit API keys, credentials, access tokens, or sensitive information.
- Follow secure coding practices.
- Include tests for security-sensitive functionality.
- Consider performance, scalability, and maintainability.

For vulnerabilities involving sensitive data or security boundaries, please avoid publishing exploit details in public issues. Contact the project maintainer privately.

---

## 6. Contribution Policy — Voluntary and Unpaid

OpenRAG is an independent, community-driven open-source project.

**All contributions are voluntary and unpaid.**

Please understand the following:

- No salary, stipend, payment, or financial compensation is offered for contributions.
- No employment, internship, contractor, or paid engagement is established by contributing.
- Contributors participate voluntarily and at their own discretion.
- Contributors are not required to make ongoing or recurring contributions.
- No financial commitment is expected from the project maintainer.
- Participation does not guarantee employment, financial benefits, or commercial opportunities.

Contributors are welcome to participate because of their interest in open-source development, technical learning, collaboration, experimentation, and knowledge sharing.

We value meaningful engineering contributions and community collaboration.

---

## 7. Recognition and Community Participation

We appreciate everyone who invests their time and knowledge in OpenRAG.

Contributors may receive recognition through:

- GitHub contributor history.
- Acknowledgements in project documentation.
- Release notes and project updates.
- Community discussions and technical collaboration.

Recognition is voluntary and does not imply financial compensation or employment.

---

## 8. Code of Conduct

We want OpenRAG to be a respectful and welcoming environment.

All contributors are expected to:

- Treat others with respect.
- Provide constructive feedback.
- Welcome different technical perspectives.
- Avoid harassment, discrimination, and personal attacks.
- Keep discussions professional and focused on improving the project.

Collaboration should be based on mutual respect and shared technical interests.

---

## 9. License and Intellectual Property

OpenRAG contributions are governed by the repository's existing open-source license.

Before submitting a Pull Request:

- Review the project's `LICENSE` file.
- Ensure you have the right to contribute the submitted code.
- Do not submit proprietary or third-party code without appropriate permission.
- Respect applicable third-party licenses and attribution requirements.

By submitting a contribution, you agree that it will be distributed under the repository's applicable license, subject to its terms.

---

## 10. Project Maintainer Review

The project maintainer is responsible for guiding the project's technical direction and reviewing contributions.

The maintainer reserves the right to:

- Review and request changes to Pull Requests.
- Accept or reject proposed contributions.
- Prioritize issues and feature requests.
- Update project architecture and development guidelines.
- Manage repository permissions and project releases.

Community feedback and technical discussions are always welcome.

---

## 11. Get Involved

Interested in contributing?

Explore the repository, review open issues, propose improvements, or submit your first Pull Request.

**GitHub Repository:**  
https://github.com/heyanugrah/openrag

Whether you are an experienced engineer or someone exploring open-source development, you're welcome to participate.

---

**Let's explore ideas, solve meaningful engineering problems, and build practical Generative AI infrastructure together.**

**OpenRAG — Built through collaboration.**

# Contributing

Thanks for helping improve OpenRAG. Please open an issue before making a large
or behavior-changing contribution so the scope can be agreed on.

## Development setup

1. Install Python 3.11 or newer, Node.js 22, and Docker Compose.
2. Copy `.env.example` to `.env` and replace the example values you need.
3. Start the supporting services with `docker compose up -d qdrant mongodb mysql keycloak`.
4. Install the Python requirements and run the API as described in the README.
5. In `frontend/`, run `npm ci` followed by `npm run dev`.

The Compose stack imports the `openrag` Keycloak realm on first startup. Create
a user in that realm using the Keycloak Admin Console to sign in. The model
provider and Ollama embedding model must be configured separately for document
ingestion and chat.

## Checks

Before submitting a pull request, run the focused Python tests and frontend
build:

```powershell
python -m unittest discover -s tests
Set-Location frontend
npm ci
npm run build
```

Keep changes focused, add tests for new behavior, and update the README when
setup or runtime behavior changes. Never commit `.env` files, credentials,
uploaded documents, or generated model data.

## Pull requests

- Explain the problem and the behavior changed.
- Include the commands used to validate the change.
- Call out configuration changes, migration needs, and known limitations.
