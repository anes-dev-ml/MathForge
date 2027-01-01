"""Native thread policy for isolated, memory-bounded calculation processes."""

import os

# NumPy's Windows OpenBLAS builds can commit a large buffer per native thread
# during import. Our workers execute one bounded request at a time, so a
# single BLAS thread avoids excess startup memory and CPU oversubscription.
WORKER_THREAD_ENV = {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}


def configure_worker_environment() -> None:
    """Apply the policy in a worker entry point, before importing numerical modules."""
    os.environ.update(WORKER_THREAD_ENV)
