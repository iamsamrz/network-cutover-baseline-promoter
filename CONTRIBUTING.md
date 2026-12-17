# Contributing

Use fictional reports. Check out Regression Comparator v1.0.0 next to this repository, or point `CUTOVER_COMPARATOR` at its released Python script.

```sh
python3 -m unittest discover -s tests -v
python3 -m pip install 'coverage==7.15.4'
python3 -m coverage erase
python3 -m coverage run -m unittest discover -s tests
python3 -m coverage combine
python3 -m coverage report --fail-under=95
```

CI tests Python 3.9 and 3.14, replays the promotion examples, and requires at least 95% combined line and branch coverage. Record user-facing changes under [Unreleased](CHANGELOG.md#unreleased).
