PYTHON  := python3
VENV    := .venv
PIP     := $(VENV)/bin/pip
PYMOD   := $(VENV)/bin/python

.PHONY: install run-create run-list run shell clean

# crea el venv e instala el paquete en modo editable
install:
	$(PYTHON) -m venv $(VENV)
	$(PIP) install -e .

# comandos del runtime (requieren root)
run-create:
	sudo $(PYMOD) -m ruckett create

run-list:
	sudo $(PYMOD) -m ruckett list

run ID="":
	sudo $(PYMOD) -m ruckett run $(ID)

clean:
	rm -rf $(VENV) /var/lib/ruckett
