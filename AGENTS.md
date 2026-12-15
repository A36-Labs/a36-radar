# A36 Radar

- Target Python 3.12 on Linux. Keep discovery, editorial rules, storage and delivery independently testable.
- Run `python -m unittest -v`, `python -m py_compile *.py` and `git diff --check` offline. Mock every network and publication boundary. Running radar.py even in dry mode can contact publishers.
- Preserve seen_articles.json, legacy hashes and all destination holds. Never reset unreadable state or retry uncertain sends automatically.
- Treat feed data and model responses as hostile. Use transport.py, bounded inputs, escaped output and aggregate logs. Keep credentials in environment variables or Actions Secrets.
- Require explicit authorization for live sends, scheduling changes, workflow dispatches, commits and pushes.
