# Contributing to Agent2TheWorld

Thank you for your interest in contributing to A2TW!

This repository serves as a companion to the AWS Blog series "Governing Agentic AI at Enterprise Scale" and provides a reference architecture for building governed AI platforms on AWS. While this is primarily an illustrative codebase, we welcome contributions that improve clarity, fix bugs, or enhance the reference implementation.

## About This Project

A2TW demonstrates enterprise-grade patterns for:
- Multi-tier admin governance
- Guardrail enforcement
- Resource discovery and authorization
- Pre-deploy evaluation gates
- Cost budgets and audit trails

For more context, see the AWS Blog series at `<link-TBD>`.

## How to Contribute

### Reporting Issues

If you find a bug, security issue, or have a feature suggestion:

1. Check existing [Issues](https://github.com/Crazyhenry123/a2tw/issues) to avoid duplicates
2. Open a new issue with:
   - Clear description of the problem or suggestion
   - Steps to reproduce (for bugs)
   - Expected vs. actual behavior
   - Your environment (AWS region, Python version, etc.)

### Submitting Changes

We follow the standard GitHub flow:

1. **Fork** the repository
2. **Clone** your fork locally
3. **Create a branch** for your changes:
   ```bash
   git checkout -b feature/your-feature-name
   ```
4. **Make your changes** following the code style guidelines below
5. **Test** your changes (see Testing section)
6. **Commit** with clear, descriptive messages:
   ```bash
   git commit -m "Fix: correct guardrail evaluation logic for PII detection"
   ```
7. **Push** to your fork:
   ```bash
   git push origin feature/your-feature-name
   ```
8. **Open a Pull Request** against the `main` branch with:
   - Summary of changes
   - Link to related issue (if applicable)
   - Test results

## Code Style

### Python

- **Python 3.12+** required
- Use `ruff` for linting (config in `pyproject.toml`)
- Follow PEP 8 conventions
- Type hints for function signatures
- Async/await for I/O operations

Run linting before submitting:
```bash
make lint
```

### TypeScript/React

- **TypeScript** strict mode
- React 18 functional components with hooks
- Use Ant Design 5 components where possible
- Follow existing patterns in `frontend/src/`

### Testing

All changes should include tests:

```bash
# Unit tests (no services needed)
pytest tests/unit/ -v

# For AWS-dependent changes, test in a sandbox account
export AWS_ACCOUNT_ID=111122223333  # Your sandbox account
export AWS_REGION=us-east-1
pytest tests/e2e/ -v
```

## Security Considerations

When testing AWS-dependent changes:

- **Use a sandbox AWS account** — never test against production
- **Do not commit real AWS account IDs, domains, or credentials**
- Use the sanitized placeholders:
  - Account: `111122223333`
  - ALB: `alb.example.com`
  - CloudFront: `xxx.cloudfront.net`
  - Emails: `@example.com`
- Review `.env.example` for required environment variables

If you discover a security vulnerability, please email the maintainer directly rather than opening a public issue.

## Code Review Process

1. Maintainers will review PRs within 5 business days
2. Reviews focus on:
   - Correctness and alignment with AWS best practices
   - Test coverage
   - Documentation clarity
   - Security implications
3. Address review feedback and update the PR
4. Once approved, a maintainer will merge

## Questions?

For questions about:
- **Using A2TW**: Open an [Issue](https://github.com/Crazyhenry123/a2tw/issues)
- **The AWS Blog series**: See the series page at `<link-TBD>`
- **AWS Bedrock or AgentCore**: Consult [AWS documentation](https://docs.aws.amazon.com/)

## License

By contributing, you agree that your contributions will be licensed under the MIT License (see [LICENSE](LICENSE)).
