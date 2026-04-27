PREFIX ?= /usr
BINDIR ?= $(PREFIX)/bin
PYTHON ?= python3
# Automatically find site-packages directory
LIBDIR ?= $(shell $(PYTHON) -c "import site; print(site.getsitepackages()[0])")

install:
	@echo "Installing HPT to $(PREFIX)..."
	@mkdir -p $(BINDIR)
	@mkdir -p $(LIBDIR)/hpt
	@cp -rv hpt/* $(LIBDIR)/hpt/
	@echo "#!/usr/bin/env $(PYTHON)" > $(BINDIR)/hpt
	@echo "from hpt.cli import main" >> $(BINDIR)/hpt
	@echo "if __name__ == '__main__': main()" >> $(BINDIR)/hpt
	@chmod +x $(BINDIR)/hpt
	@mkdir -p /etc/hpt/sources.d
	@mkdir -p /var/lib/hpt
	@mkdir -p /var/cache/hpt/archives
	@if [ ! -f /etc/hpt/hpt.conf ]; then cp etc/hpt/hpt.conf /etc/hpt/hpt.conf; fi
	@if [ ! -f /etc/hpt/sources.list ]; then touch /etc/hpt/sources.list; fi
	@echo "Installation complete. Run 'hpt --help' to verify."

uninstall:
	@rm -f $(BINDIR)/hpt
	@rm -rf $(LIBDIR)/hpt
	@echo "HPT removed."
