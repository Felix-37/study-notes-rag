# Contributing

Issues and pull requests are welcome in English, Spanish or Portuguese.

1. For anything larger than a fix, open an issue first so we can agree on the approach.
2. Set up the project as the README explains, without Docker, and install `requirements-dev.txt`.
3. Before opening the pull request, run:

   ```bash
   ruff check .
   ruff format --check .
   pytest
   ```

Add a test for each behaviour you change. Tests never call a real provider. If you change chunking, prompts or models, run `python -m eval.run` with your own key and include the new `eval/results.json`.

Never commit real notes, keys or personal data. The files in `eval/notes` are made up, and new ones should be too.

The READMEs in other languages follow `README.md`. If you can only update the English one, say so in the pull request. Corrections from native speakers are especially useful.
