# Experiments

Use this directory for isolated, reproducible AI experiments. Keep large
datasets, credentials, downloaded models, and generated artifacts out of Git.

## Notebooks

Place Google Colab-compatible notebooks in `notebooks/`. Each notebook should
state its goal, expected inputs, dependencies, and limitations. Do not use
experiments as the production implementation; move validated logic into a
reviewed backend service with tests.
