#!/usr/bin/env python
# Create the stub pyarrow module structure
import os
import sys
import types

# Create pyarrow directory
pyarrow_dir = os.path.join(os.getcwd(), 'pyarrow_stub', 'pyarrow')
os.makedirs(pyarrow_dir, exist_ok=True)

# Create pyarrow/__init__.py
init_content = '''# PyArrow stub module
# This provides a minimal pyarrow installation for Streamlit compatibility on platforms
# where the full pyarrow wheel is unavailable (e.g., Python 3.15 on Windows ARM64).

__version__ = "1.0.0"

# Minimal pa namespace
pa = type(sys)('pa')
pa.Table = type('Table', (), {})
pa.Array = type('Array', (), {})
pa.ChunkedArray = type('ChunkedArray', (), {})
pa.Schema = type('Schema', (), {})

# Expose pa as pyarrow.pa
sys.modules['pyarrow.pa'] = pa

# Make pa accessible as pyarrow.pa
import types as _types
pyarrow_pa = _types.ModuleType('pyarrow.pa')
pyarrow_pa.pa = pa
sys.modules['pyarrow.pa'] = pyarrow_pa
'''

with open(os.path.join(pyarrow_dir, '__init__.py'), 'w') as f:
    f.write(init_content)

# Create pyarrow/pa/__init__.py
pa_dir = os.path.join(pyarrow_dir, 'pa')
os.makedirs(pa_dir, exist_ok=True)

pa_init_content = '''# PyArrow pa stub module
__version__ = "1.0.0"

Table = type('Table', (), {})
Array = type('Array', (), {})
ChunkedArray = type('ChunkedArray', (), {})
Schema = type('Schema', (), {})
'''

with open(os.path.join(pa_dir, '__init__.py'), 'w') as f:
    f.write(pa_init_content)

# Now add the stub path to sys.path so it's found first
sys.path.insert(0, os.path.join(os.getcwd(), 'pyarrow_stub'))

print("PyArrow stub created successfully")
print("Path:", sys.path[0])
