PY ?= python
export PYTHONPATH := src

.PHONY: install init doctor sources skills graph research watch runs test build clean

install:
	$(PY) -m pip install -e .

init:
	$(PY) -m artscope init

doctor:
	$(PY) -m artscope doctor

sources:
	$(PY) -m artscope sources status

skills:
	$(PY) -m artscope skills list

graph:
	$(PY) -m artscope graph stats

research:
	$(PY) -m artscope research artist --artist "$(ARTIST)" --offline

watch:
	$(PY) -m artscope watch --artist "$(ARTIST)" --offline

runs:
	$(PY) -m artscope runs list

test:
	$(PY) -m pytest -q

build:
	$(PY) -m build

clean:
	$(PY) -c "import pathlib, shutil; shutil.rmtree(pathlib.Path.home() / '.artscope', ignore_errors=True)"
