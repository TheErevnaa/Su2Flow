"""One thread inside each matrix product of numpy.

OpenBLAS 0.3.31 (numpy 2.4.3 on Windows) shares its own threads among all callers. Two large products at once, for example
points @ a 4x4 matrix in the window and in a mesh check, end the program with an access violation in its memset. With one
thread per product the callers do not share anything. It also makes the last digits of a long sum independent of the PC.

The library reads the setting once, while numpy loads. It is put back at once, so SU2 and other programs do not inherit it."""
import os

NAME = 'OPENBLAS_NUM_THREADS'


def limit():
    """Load numpy with one thread per product. Call this before anything else imports numpy."""
    before = os.environ.get(NAME)
    os.environ[NAME] = '1'
    try:
        import numpy  # noqa: F401
    finally:
        if before is None:
            del os.environ[NAME]
        else:
            os.environ[NAME] = before
