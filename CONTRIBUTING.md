# Contributing

Issues and pull requests are welcome. Two rules keep the brief honest:

1. **A number in the brief comes from data, not from a template or a model.** New sources go in `src/mbrief/sources.py` as functions that take their client as an argument, so tests can replace it.
2. **A new forecast is logged before its outcome and scored after it.** If you add one (a probability, a range, anything that can turn out wrong), add its columns to `data/forecasts.csv` through `ledger.record`, its scoring to `ledger.scorecard`, and a line for it in the track record.

Run `pytest -q` before opening a pull request; the tests need no network.
