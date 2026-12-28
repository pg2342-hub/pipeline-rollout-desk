# Pipeline rollout desk

Moves a set of real projects onto a new CI/CD platform in waves, and checks what each conversion lost before anything goes live.

The projects are my own public repositories, 105 of them with a CI workflow. The platform is Harness, using its open-source converter, `harness-migrate` 0.46.1.

## What the conversion check found

| Result | Projects |
|---|---|
| Converted, nothing detected missing | 45 |
| Converted, but something was lost | 57 |
| Converter stopped with an error | 3 |

The most common loss is a rule about when a step runs. In one project the "Roll back" step runs only when a release fails. The converted step carries no such rule. By the platform's documented default it would run after a good release and be skipped after a bad one. I found that by reading the converted file; it has not been run.

The check reads files only. A project counts as moved once its pipeline has run on the new platform, and none has yet.

## Waves

1. Ten small projects with clean conversions
2. The other 35 clean conversions
3. 55 projects that need a fix first

Five projects that use secrets are held back, including the ones that release to production.

## Run it

```
pip install -r requirements.txt
python -m rollout.plan
python -m pytest -q
```

`data/workflows` holds the original workflows, `data/converted` what the converter wrote (`harness-migrate github convert --downgrade`), and `data/plan.json` the wave and findings for every project.
