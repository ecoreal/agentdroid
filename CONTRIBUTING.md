# Contributing

Bug reports, documentation fixes, and focused improvements are welcome. For a larger change, open an issue first and describe the problem, expected behavior, and affected command or component.

Before submitting a pull request, run the relevant checks:

~~~sh
python -m pip install -e . && python -m unittest discover -s tests -v
~~~

Preserve explicit, constrained tools and the opt-in boundary for raw shell. Include tests for parameter validation and error paths. In the pull request, summarize the behavior change and include test output or manual reproduction steps. Do not commit credentials, private user data, or machine-specific output.
