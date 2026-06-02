# Contributing to Target Data Scraping

## Getting Started

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Install dependencies: `pip install -r requirements.txt`

## Code Standards

- Follow PEP 8
- 4 spaces for indentation, max 100 char lines
- Add docstrings to functions
- Include type hints where practical

## Before Submitting

```bash
# Format code
pip install black
black "TARGET 2.0/" --line-length=100

# Check style
pip install flake8
flake8 "TARGET 2.0/" --max-line-length=100
```

## Pull Request Checklist

- [ ] Code follows style guidelines
- [ ] All tests pass locally
- [ ] New functions have docstrings
- [ ] No breaking changes to existing data files
- [ ] Updated README if needed

## Commit Messages

Use clear, descriptive messages:
```
Fix DPCI normalization for scientific notation

- Handle exponential notation in codes
- Add unit tests for edge cases
- Improve error messages

Fixes #123
```

## Questions?

Open an issue or discussion on GitHub.

---

**Thank you for contributing!**
