"""
Pool configuration
^^^^^^^^^^^^^^^^^^

Simple utilities to manage multi-processing workflows. Uses :class:`cdxcore.jcpool.JCPool` under the hood.
Use the ``PoolConfig`` class to allow users to configure their pools. The ``pool()`` member function generates
a unique pool per process.

The main purpose is to support functions which may use pools as different levels::

    def f( ..., pool_config : PoolConfig = PoolConfig.off(), ...):
        ...        
        pool = pool_config.pool()
        ...

    def g( ..., pool_config : PoolConfig = PoolConfig.off(), ...):
        ...
        results = f( ..., pool_config=pool_config, ... )
        ...

        pool = pool_config.pool()
        ..

**Memory leak detection.** The aggressive memory leak enforcement of the worker pool (see
`joblib <https://joblib.readthedocs.io/en/latest/generated/joblib.Parallel.html>`__) is switched off: it restarts
workers too often for long fits.
"""

from __future__ import annotations

from cdxcore.jcpool import JCPool
from cdxcore.jcpool import JCPoolConfig as PoolConfig  # noqa: F401  (public re-export)

JCPool.DEFAULT_MEM_LEAK_ENFORCE = False
