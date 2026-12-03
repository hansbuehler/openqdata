# openqdata documentation

Data connectors and processing pipelines with simple, versioned caching, for academic research in quantitative finance. openqdata is not a trading system and provides no investment advice.

**Start here:** [getting started](getting-started.md) (what you get, a first example without data, installation and data locations) → a [data connector](connectors/index.md) → [caching](caching.md) → [WIDB benchmark data](widb-benchmark/pipeline.md) → the reference pages. Terms are explained in the [glossary](glossary.md); examples by topic are in the [notebooks](notebooks.md). To change the code: [STYLE_GUIDE.md](https://github.com/hansbuehler/openqdata/blob/main/STYLE_GUIDE.md) and [development](development.md). AI agents: [AGENTS.md](https://github.com/hansbuehler/openqdata/blob/main/AGENTS.md).

```{toctree}
:maxdepth: 2
:caption: Using openqdata

getting-started
glossary
caching
notebooks
```

```{toctree}
:maxdepth: 2
:caption: Data connectors

connectors/index
connectors/widb
connectors/massive
connectors/yahoo
connectors/fred
connectors/vixdata
```

```{toctree}
:maxdepth: 2
:caption: WIDB benchmark data

widb-benchmark/pipeline
widb-benchmark/fit-quality
widb-benchmark/forwards
widb-benchmark/fields
```

```{toctree}
:maxdepth: 2
:caption: Numerical toolkit

arbfree
```

```{toctree}
:maxdepth: 1
:caption: Project

extensions
development
releasing
```
