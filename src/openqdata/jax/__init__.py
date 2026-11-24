"""Optional JAX numerical backend."""
# Importing here makes a missing optional JAX install fail at import time.
import jax  # noqa: F401
import jax.numpy as jnp  # noqa: F401
