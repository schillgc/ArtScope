# PyArrow stub module
# Minimal installation for Streamlit compatibility on platforms
# where the full pyarrow wheel is unavailable (e.g., Python 3.15 on Windows ARM64).

__version__ = "1.0.0"

import sys
import pandas as pd

# ---------------------------------------------------------------------------
# Minimal pa namespace – just enough for streamlit's determine_data_format
# and convert_pandas_df_to_arrow_table to not crash.
# ---------------------------------------------------------------------------

class _Table:
    """Minimal pyarrow Table stand-in."""
    
    @classmethod
    def from_pandas(cls, df, preserve_index=True, nthreads=None):
        """Minimal from_pandas that returns a stand-in Table object."""
        # Return an object that has .to_pandas() for round-tripping
        return _TableInstance(df, preserve_index)


class _TableInstance:
    """Minimal pyarrow Table instance."""
    
    def __init__(self, df, preserve_index):
        self._df = df
        self._preserve_index = preserve_index
    
    @property
    def schema(self):
        """Minimal schema property that streamlit expects."""
        # Return a simple schema object with .names attribute
        return _TableSchema(
            names=list(self._df.columns),
        )


class _TableSchema:
    """Minimal pyarrow Schema stand-in."""
    # This needs to be iterable for streamlit's _has_large_list_type check:
    #     return any(_check_type(f.type) for f in schema)
    #     where f iterates over schema fields and f.type is each field's type.
    # Each field should have a .type attribute.
    
    def __init__(self, names):
        self.names = names
    
    def __iter__(self):
        """Iterate over schema field objects, each with a .type attribute."""
        for name in self.names:
            yield _SchemaField(name)


class _SchemaField:
    """Minimal pyarrow SchemaField stand-in."""
    def __init__(self, name):
        self.name = name
        # Default type - streamlit checks _check_type(f.type)
        self.type = "string"  # common default


# Minimal pyarrow Array stand-in
class _Array:
    """Minimal pyarrow Array stand-in."""
    pass


# Minimal pyarrow ChunkedArray stand-in
class _ChunkedArray:
    """Minimal pyarrow ChunkedArray stand-in."""
    pass


# Minimal pyarrow Schema stand-in
class _Schema:
    """Minimal pyarrow Schema stand-in."""
    pass


# ---------------------------------------------------------------------------
# Main pyarrow module object
# ---------------------------------------------------------------------------

class _PA:
    """Minimal pyarrow pa namespace stub."""
    
    Table = _Table
    Array = _Array
    ChunkedArray = _ChunkedArray
    Schema = _Schema
    
    # Additional attributes streamlit may access
    ArrowTypeError = TypeError
    ArrowInvalid = ValueError
    ArrowDivisionByZero = ZeroDivisionError
    ArrowOutOfBounds = type('ArrowOutOfBounds', (), {})
    ArrowNotImplementedError = type('ArrowNotImplementedError', (), {})
    ArrowKeyError = type('ArrowKeyError', (), {})
    ArrowError = type('ArrowError', (), {})
    ArrowCastTypeError = type('ArrowCastTypeError', (), {})
    ArrowRuntimeError = type('ArrowRuntimeError', (), {})
    ArrowKeeperError = type('ArrowKeeperError', (), {})
    ArrowKeeperTimeoutError = type('ArrowKeeperTimeoutError', (), {})
    ArrowSchemaError = type('ArrowSchemaError', (), {})
    ArrowSerializationError = type('ArrowSerializationError', (), {})
    ArrowWriteError = type('ArrowWriteError', (), {})
    # IOError is a builtin, just reference it directly
    IOError = IOError


# Attach from_pandas to pa.Table immediately so it's available on import
pa = _PA()
pa.Table.from_pandas = _Table.from_pandas

# Ensure the top-level pyarrow module has the updated Table
# This runs after _PA() is created
import types as _types

# Create the top-level pyarrow module
pyarrow_mod = _types.ModuleType('pyarrow')
pyarrow_mod.__version__ = '1.0.0'
pyarrow_mod.pa = pa

# Attach __getattr__ for dynamic attribute access (streamlit needs this)
def _pyarrow_getattr(name):
    """Dynamic attribute fallback for pyarrow top-level module."""
    # Handle common streamlit requests
    if name == 'Table':
        return pa.Table
    if name == 'Array':
        return pa.Array
    if name == 'from_pandas':
        return pa.Table.from_pandas
    # Create a simple stand-in
    return type(name, (), {})

pyarrow_mod.__getattr__ = _pyarrow_getattr
sys.modules['pyarrow'] = pyarrow_mod

# Also ensure pyarrow.pa is set up correctly
pa_mod = _types.ModuleType('pyarrow.pa')
pa_mod.pa = pa
def _pa_getattr(name, default=None):
    mappings = {
        'from_pandas': pa.Table.from_pandas,
        'Table': pa.Table,
        'Array': pa.Array,
    }
    if name in mappings:
        return mappings[name]
    return default if default is not None else type(name, (), {})

pa_mod.__getattr__ = _pa_getattr
sys.modules['pyarrow.pa'] = pa_mod

print("PyArrow stub fully initialized")
