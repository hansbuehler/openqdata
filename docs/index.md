# openqdata documentation

Data connectors and processing pipelines with simple, versioned caching, for academic research in quantitative finance. openqdata is not a trading system and provides no investment advice.

**Start here:** [getting started](getting-started.md) (installation, data locations, reading one day's fit) → [WIDB benchmark data](widb-benchmark/pipeline.md) → [field reference](widb-benchmark/fields.md). To change the code: [STYLE_GUIDE.md](https://github.com/hansbuehler/openqdata/blob/main/STYLE_GUIDE.md) and [development](development.md). AI agents: [AGENTS.md](https://github.com/hansbuehler/openqdata/blob/main/AGENTS.md).

```{toctree}
:maxdepth: 2
:caption: Using openqdata

getting-started
caching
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
