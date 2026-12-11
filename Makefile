# BaoPilot: AI-written BIO code, verified cycle-exact on the Baochip's open RTL.
PY      ?= .venv/bin/python
BIOSIM  ?= third_party/bio-sim
UNAME   := $(shell uname -s)
ifeq ($(UNAME),Darwin)
  BREW := $(shell brew --prefix 2>/dev/null)
  BIOSIM_FLAGS = CFLAGS_EXTRA="-std=c++17 -pthread -I$(CURDIR)/$(BIOSIM)/sim -I$(BREW)/include" \
                 LDFLAGS_EXTRA="-pthread -L$(BREW)/lib -llz4 -lz"
endif

.PHONY: setup venv biosim verify test mcp clean
setup: venv biosim            ## one-time: Python deps + Verilator build of the BIO RTL

venv:
	test -x $(PY) || python3 -m venv .venv
	$(PY) -m pip install -q -r requirements.txt

$(BIOSIM):
	git clone --depth 1 https://github.com/baochip/bio-sim $(BIOSIM)

biosim: $(BIOSIM)             ## needs verilator (brew/apt install verilator; macOS also lz4)
	$(MAKE) -C $(BIOSIM) build $(BIOSIM_FLAGS)

verify:                       ## build + simulate + contract-check every driver
	$(PY) -m baopilot verify-all

test:                         ## known-good drivers pass, injected bugs are caught
	$(PY) tests/test_mutations.py

mcp:                          ## run the MCP server on stdio
	$(PY) -m baopilot mcp

clean:
	rm -rf build drivers/_mut_*
