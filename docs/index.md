# openqdata documentation

Data connectors and processing pipelines with simple, versioned caching, for academic research in quantitative finance. openqdata is not a trading system and provides no investment advice.

**Start here:** [getting started](getting-started.md) lists the data providers, installs the package and sets up data locations. Terms such as forward, smoothness or half-spread are explained in the [glossary](widb/glossary.md). Then:

- **Benchmark data for SPX, RUT and NDX options,** cleaned quotes with an arbitrage-free interpolation by a linear or a SANOS surface (smooth, arbitrage-free, non-parametric option surface): [WIDB](widb/index.md) shows how to download and build the data, check your copy and use it.
- **Fitting arbitrage-free surfaces to your own quotes:** [MkArbFree and SANOS](arbfree.md), with a guided walk that runs offline.
- **A data provider:** [Massive](massive/index.md), [Yahoo Finance](yahoo/index.md), [FRED](fred/index.md), [Cboe VIX](cboe/index.md); [clients](connectors.md) describes what all clients share.

[Caching](caching.md) explains how results are stored and reused; [notebooks](notebooks.md) has examples by topic. To change the code: [STYLE_GUIDE.md](https://github.com/hansbuehler/openqdata/blob/main/STYLE_GUIDE.md) and [development](development.md). AI agents: [AGENTS.md](https://github.com/hansbuehler/openqdata/blob/main/AGENTS.md).

```{toctree}
:maxdepth: 2
:caption: General

getting-started
caching
connectors
arbfree
notebooks
```

```{toctree}
:maxdepth: 2
:caption: WIDB: SANOS benchmark data

widb/index
widb/pipeline
widb/fit-quality
widb/forwards
widb/fields
widb/thin-names
widb/glossary
widb/client
```

```{toctree}
:maxdepth: 1
:caption: Other data sources

massive/index
yahoo/index
fred/index
cboe/index
```

```{toctree}
:maxdepth: 1
:caption: Project

extensions
development
releasing
```
